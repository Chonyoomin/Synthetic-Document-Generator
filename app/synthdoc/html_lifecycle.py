import copy
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import uuid
from pathlib import Path

from .contracts import Request,parse_category_request
from .messaging_confirmation import ConfirmationLedger,select_message_count
from .phone_profiles import materialize_request_version
from .phone_review import durable_json,version_lock,validate_capture_set
from .storage import Store


def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def safe(path):
    path=Path(path).absolute()
    if any(item.is_symlink() for item in (path,*path.parents)):raise ValueError('Unsafe HTML lifecycle path')
    return path


def graph_binding(result):
    return dict(record_path=result['record_path'],record_sha256=digest(result['record_path']),source_binding=result['source_binding'],
                source_sha256=result['source']['sha256'],render_sha256=result['source']['render_sha256'],observations_sha256=result['observations']['sha256'])


def validate_graph_binding(result,run):
    binding=run.get('html_graph_review')
    if binding is None:
        if result.get('html_graph_review'):raise ValueError('HTML graph review has no durable binding')
        return
    if result.get('html_graph_review')!=binding:raise ValueError('HTML graph review binding changed')
    path=safe(binding['record_path']);root=safe(run['config']['data_dir'])/'html_jobs'
    if not path.is_relative_to(root) or digest(path)!=binding['record_sha256']:raise ValueError('Reviewed HTML graph record changed')
    state=json.loads(path.read_text())
    if state['status']!='pending_human_review' or not state['evaluation']['passed'] or graph_binding(dict(state,record_path=str(path)))!=binding:
        raise ValueError('HTML graph did not approve these exact source bytes')
    from .html_evaluation import source_unchanged,observations_unchanged
    source_unchanged(state['source'],state['attempt_directory']);observations_unchanged(state['observations'],state['source'],state['attempt_directory'])
    pending=safe(Path(run['config']['data_dir'])/'generated'/result['job_id']/(result['artifact_id']+'.json'))
    if run['status']=='pending_human_review' and pending.exists():
        current=json.loads(pending.read_text())
        if current.get('status')!='pending_human_review' or current.get('decision'):raise ValueError('HTML decision record changed before human approval')
    expected=run.get('html_projection') or {}
    for key in ('request','content','html_graph_review','revision_of','revision_feedback','batch_quantity','story_index','package_id'):
        if result.get(key)!=expected.get(key):raise ValueError('HTML projection changed after review: '+key)
    for file in state['artifacts']:
        if digest(safe(file['path']))!=file['sha256']:raise ValueError('Reviewed HTML export changed')
        for page in file.get('artifacts',[]):
            if digest(safe(page['path']))!=page['sha256']:raise ValueError('Reviewed phone page changed')


class HtmlLifecycle:
    def _database_path(self):return safe(Path(self.settings.data_dir)/'system.sqlite')

    def _output_root(self,job_id):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',job_id):raise ValueError('Invalid HTML job ID')
        return safe(Path(self.settings.data_dir)/'generated'/job_id)

    def _ledger(self,method,*args,**kwargs):
        ledger=ConfirmationLedger(safe(Path(self.settings.data_dir)/'messaging-confirmations.sqlite'))
        try:return getattr(ledger,method)(*args,**kwargs)
        finally:ledger.close()

    def owns(self,job_id,artifact_id):
        self._output_root(job_id)
        if not re.fullmatch(r'ART_[0-9]{6}',artifact_id):raise ValueError('Invalid artifact ID')
        if not self._database_path().exists():return False
        db=sqlite3.connect(self._database_path().as_uri()+'?mode=ro',uri=True)
        try:
            db.execute('PRAGMA query_only=ON')
            return any(value.get('html_graph_review') for row in db.execute('SELECT data FROM runs') if (value:=json.loads(row[0])).get('job_id')==job_id and value.get('artifact_id')==artifact_id)
        finally:db.close()

    def _normalize(self,request):
        values=request.model_dump() if isinstance(request,Request) else request
        request=parse_category_request(materialize_request_version(values))
        self.settings.check_request(request)
        from .html_brief import html_brief
        html_brief(request)
        return request

    def _gate(self,request,job_id,seed,confirmation_id,revision):
        from .personas import is_one_sided
        counts=[select_message_count(request,index,seed,job_id,one_sided=is_one_sided(request)) for index in range(1,request.quantity+1)] if request.category=='messaging' else []
        execution=dict(mode='html',revision=revision)
        record=self._ledger('get',confirmation_id) if confirmation_id else None
        if record:
            if record['status']!='confirmed' or record['request']!=request.model_dump() or record['job_id']!=job_id or record['seed']!=seed or record['execution']!=execution or record['selected_counts']!=counts:
                raise ValueError('HTML count confirmation is stale or unrelated')
        elif counts and max(counts)>20:
            binding=hashlib.sha256(json.dumps(execution,sort_keys=True).encode()).hexdigest()
            record=self._ledger('create_pending',request.model_dump(),counts,seed,job_id,execution,revision_identity=binding)
        if record and record['status']!='confirmed':
            return counts,dict(record,route='html',artifacts=[],artifact_id=None,ground_truth_path=None,actions=dict(confirm=f"confirm-count {record['confirmation_id']} --fingerprint {record['fingerprint']}",cancel=f"cancel-count {record['confirmation_id']}",status=f"count-status {record['confirmation_id']}")),record
        return counts,None,record

    def resume_count(self,confirmation_id):
        record=self._ledger('get',confirmation_id)
        if record['execution'].get('mode')!='html' or record['status']!='confirmed':raise ValueError('HTML count requires separate confirmation')
        revision=record['execution'].get('revision')
        return self._batch(record['request'],record['seed'],confirmation_id,revision)

    def run(self,request,member_index=1,seed=0,confirmation_id=None):
        request=self._normalize(request)
        if request.quantity!=1 or member_index!=1:raise ValueError('Use run_batch for ordered HTML quantities')
        return self.run_batch(request,seed=seed,confirmation_id=confirmation_id)[0]

    def run_batch(self,request,seed=0,confirmation_id=None,**options):
        if options:raise ValueError('Unsupported HTML execution options')
        return self._batch(request,seed,confirmation_id,None)

    def _batch(self,request,seed,confirmation_id,revision):
        request=self._normalize(request)
        count_record=self._ledger('get',confirmation_id) if confirmation_id else None
        job_id=request.job_id or (count_record['job_id'] if count_record else 'HTML_'+uuid.uuid4().hex[:16].upper())
        request=request.model_copy(update={'job_id':job_id})
        counts,gate,authorization=self._gate(request,job_id,seed,confirmation_id,revision)
        if gate:return [gate]
        if authorization:confirmation_id=authorization['confirmation_id']
        root=self._output_root(job_id);root.mkdir(parents=True,exist_ok=True)
        with version_lock(root,'HTML_BATCH'):
            plan_path=root/('html-batch.json' if not revision else 'html-revision-'+revision['target_id']+'.json')
            plan=dict(request=request.model_dump(),seed=seed,selected_counts=counts,revision=revision,confirmation_id=confirmation_id)
            if plan_path.exists():
                saved=json.loads(safe(plan_path).read_text())
                if saved['plan']!=plan:raise ValueError('HTML job is bound to another exact request')
            else:
                saved=dict(plan=plan,members=[]);durable_json(plan_path,saved)
            if revision:self._check_revision(revision)
            package=None
            if request.package_connected:
                store=Store(self._database_path())
                try:package=store.create_package('artifact_job',job_id,request.model_dump(),[dict(artifact_id=f'ART_{i:06d}',index=i) for i in range(1,request.quantity+1)],root)
                finally:store.close()
            if package and not revision and (package.get('decision') or package.get('history') or package['status']=='blocked'):
                with self._package_review() as review:
                    current=review.status(package['package_id'])
                    if current['validation_errors'] and current['status']!='blocked':raise ValueError('; '.join(current['validation_errors']))
                    return [dict(self.inspect(job_id,slot['artifact_id']),package=current) for slot in package['slots']]
            if revision and revision.get('package_binding'):
                with self._package_review() as review:package=review.store.package(revision['package_binding']['package_id'])
            results=[]
            for index in range(1,request.quantity+1):
                artifact_id=revision['target_id'] if revision else f'ART_{index:06d}'
                path=root/(artifact_id+'.json')
                individual=request.model_copy(update={'quantity':1,'package_connected':None,'message_count':request.message_count.model_copy(update={'minimum':counts[index-1],'maximum':counts[index-1]}) if counts else request.message_count})
                if path.exists():
                    result=self.inspect(job_id,artifact_id)
                    if result['request']!=individual.model_dump():raise ValueError('HTML cached member belongs to another normalized request')
                else:
                    member=next((item for item in saved['members'] if item['artifact_id']==artifact_id),None)
                    if member is None:
                        graph_id='HTML_'+uuid.uuid4().hex[:16].upper()
                        member=dict(artifact_id=artifact_id,graph_id=graph_id,record_path=str(safe(Path(self.settings.data_dir)/'html_jobs'/graph_id/'job.json')))
                        saved['members'].append(member);durable_json(plan_path,saved)
                    individual=request.model_copy(update={'quantity':1,'package_connected':None,'message_count':request.message_count.model_copy(update={'minimum':counts[index-1],'maximum':counts[index-1]}) if counts else request.message_count})
                    context=dict(owner=dict(job_id=job_id,artifact_id=artifact_id),revision=revision,prior=[item.get('draft') for item in results] if package else [])
                    result=self._run_graph(individual,context=context,graph_id=member['graph_id'])
                    if result['status']=='pending_human_review':
                        result=self._project(result,job_id,artifact_id,request.quantity,revision['story_index'] if revision else index,package['package_id'] if package else None,revision)
                if not result.get('artifact_id'):result=dict(result,job_id=job_id,artifact_id=artifact_id,request=request.model_dump(),ground_truth_path=result['record_path'])
                results.append(result)
                if result['status'] not in {'pending_human_review','accepted','rejected'}:break
            if package and not revision:
                from .packages import artifact_member
                store=Store(self._database_path())
                try:
                    if not package.get('decision') and not package.get('history'):
                        package=store.update_package_members(package['package_id'],[artifact_member(item,job_id,root,package['package_id']) for item in results if item.get('ground_truth_path')])
                finally:store.close()
            elif package and revision and results[0]['status']=='pending_human_review':
                with self._package_review() as review:package=review.replace_member(revision['package_binding'],results[0])
            if package:
                from .package_review import package_preview
                for item in results:item['package']=package_preview(package)
            return results

    def _package_review(self):
        from .package_review import PackageReview
        return PackageReview(self.settings)

    def resume(self,job_id):
        path=self._output_root(job_id)/'html-batch.json';saved=json.loads(safe(path).read_text())['plan']
        return self._batch(saved['request'],saved['seed'],saved['confirmation_id'],saved['revision'])

    def _check_revision(self,revision):
        source=safe(revision['source_path'])
        if digest(source)!=revision['source_sha256']:raise ValueError('HTML revision source changed')
        prior=json.loads(source.read_text())
        from .html_artifacts import validate_review_binding
        validate_review_binding(self,prior)
        if revision.get('package_binding'):
            with self._package_review() as review:
                binding=revision['package_binding'];current=review.store.package(binding['package_id'])
                if current['slots'][binding['slot']['index']-1].get('artifact_id')!=revision['target_id'] and review.revision_binding(binding['package_id'],artifact_id=revision['artifact_id'])!=binding:
                    raise ValueError('HTML package revision selection changed')

    def revise_artifact(self,job_id,artifact_id,feedback,title=None):
        prior=self.inspect(job_id,artifact_id)
        if not feedback.strip():raise ValueError('HTML revision feedback is required')
        if title is not None:
            from .html_builder import validate_html_content
            validate_html_content({'title':title})
        root=self._output_root(job_id)
        with version_lock(root,'HTML_REVISION'):
            plans=[json.loads(safe(path).read_text())['plan'] for path in root.glob('html-revision-*.json')]
            previous=next((plan for plan in plans if plan['revision']['artifact_id']==artifact_id and plan['revision']['feedback']==feedback and plan['revision']['title']==title),None)
            if previous:return self._batch(previous['request'],previous['seed'],previous['confirmation_id'],previous['revision'])[0]
            index=max([int(path.stem[4:]) for path in root.glob('ART_*.json')]+[int(plan['revision']['target_id'][4:]) for plan in plans]+[0])+1
            request=self._normalize(prior['request']).model_copy(update={'quantity':1,'package_connected':None,'prompt':feedback})
            if request.category=='messaging':
                from .message_count_intent import explicit_message_count
                from .personas import is_one_sided
                count=explicit_message_count(feedback,participants=request.participants,one_sided=is_one_sided(request),revision=True)
                if count:request=request.model_copy(update={'message_count':request.message_count.model_copy(update=count)})
            source=root/(artifact_id+'.json')
            revision=dict(artifact_id=artifact_id,target_id=f'ART_{index:06d}',source_path=str(source),source_sha256=digest(source),feedback=feedback,title=title,story_index=prior['story_index'],prior_draft=prior['draft'])
            store=Store(self._database_path())
            try:package=store.member_package(job_id=job_id,artifact_id=artifact_id)
            finally:store.close()
            if package:
                with self._package_review() as review:revision['package_binding']=review.revision_binding(package,artifact_id=artifact_id)
        return self._batch(request,0,None,revision)[0]

    def _project(self,state,job_id,artifact_id,quantity,index,package_id,revision):
        root=self._output_root(job_id);path=root/(artifact_id+'.json')
        self._check_seal(state['record_path'])
        from .html_evaluation import source_unchanged,observations_unchanged
        source_unchanged(state['source'],state['attempt_directory']);observations_unchanged(state['observations'],state['source'],state['attempt_directory'])
        binding=graph_binding(state);request=dict(state['brief']['request_snapshot'],job_id=job_id)
        stage=Path(tempfile.mkdtemp(prefix='.html-project-',dir=root));artifacts=[];capture=None
        try:
            phone=next((item for item in state['artifacts'] if item.get('capture_manifest')),None)
            if phone:
                old=phone['capture_manifest']['manifest'];old_id=old['artifact_id'];manifest=copy.deepcopy(old)
                manifest.update(artifact_id=artifact_id,companion_version=1,output_formats=request['output_formats'])
                pages=[]
                for file in phone['artifacts']:
                    name=file['file'].replace(old_id,artifact_id,1);target=stage/name;shutil.copyfile(safe(file['path']),target)
                    if digest(target)!=file['sha256']:raise ValueError('HTML phone projection changed reviewed PNG bytes')
                    item=dict(file,file=name,path=str(root/(artifact_id+'.capture-set')/name));pages.append(item)
                html=next(item for item in state['artifacts'] if item['format']=='html');name=artifact_id+'.html'
                shutil.copyfile(safe(html['path']),stage/name)
                companion={key:manifest[key] for key in ('template_id','template_version','device','device_profile','os_family','raster_scale','request_version','viewport','platform','surface','requested_alias','captured_at')}
                companion.update(file=name,path=str(root/(artifact_id+'.capture-set')/name),format='html',role='companion',sha256=html['sha256'])
                for item in [companion,*pages]:item.update(source_binding=state['source_binding'],source_sha256=state['source']['render_sha256'],standalone_sha256=state['source']['sha256'])
                artifacts=[companion,*pages] if request['output_formats'][0]=='html' else [*pages,companion]
                manifest['artifacts']=[{key:value for key,value in item.items() if key!='path'} for item in artifacts]
                durable_json(stage/'manifest.json',manifest)
                target=root/(artifact_id+'.capture-set')
                if target.exists():
                    if {p.name:digest(safe(p)) for p in target.iterdir()}!={p.name:digest(p) for p in stage.iterdir()}:raise ValueError('Phone projection conflicts with existing bytes')
                else:
                    from .package_publication import rename_exclusive
                    rename_exclusive(stage,target)
                capture=dict(path=str(target/'manifest.json'),sha256=digest(target/'manifest.json'),manifest=manifest)
            else:
                for file in state['artifacts']:
                    name=artifact_id+'.'+file['format'];target=root/name
                    if target.exists() and digest(safe(target))!=file['sha256']:raise ValueError('HTML projection conflicts with existing bytes')
                    temporary=stage/name;shutil.copyfile(safe(file['path']),temporary)
                    if digest(temporary)!=file['sha256']:raise ValueError('HTML projection changed reviewed bytes')
                    if not target.exists():
                        from .package_publication import rename_exclusive
                        rename_exclusive(temporary,target)
                    artifacts.append(dict(file,path=str(target),synthetic=True,requested_alias=request.get('requested_alias','')))
            result=dict(state,job_id=job_id,artifact_id=artifact_id,request=request,html_graph_review=binding,artifacts=artifacts,
                        ground_truth_path=str(path),record_path=str(path),content=state['source']['content'],batch_quantity=quantity,story_index=index,
                        revision_of=revision['artifact_id'] if revision else None,revision_feedback=revision['feedback'] if revision else None,
                        html_set_version=1,synthetic=True)
            if package_id:result['package_id']=package_id
            if capture:
                result['capture_manifest']=capture;result['generation_audit']=phone.get('generation_audit',{});validate_capture_set(result)
            store=Store(self._database_path())
            try:
                prior=[json.loads(row['data']) for row in store.db.execute('SELECT data FROM runs') if (lambda r:r.get('job_id')==job_id and r.get('artifact_id')==artifact_id)(json.loads(row['data']))]
                if prior:
                    if len(prior)!=1 or prior[0].get('html_graph_review')!=binding:raise ValueError('HTML version is already owned by another source')
                    result=prior[0]['html_projection']
                    validate_graph_binding(result,prior[0])
                else:
                    from .storage import now
                    result['run_id']=uuid.uuid4().hex
                    run=dict(id=result['run_id'],request=request,config=self.settings.model_dump(),status='pending_human_review',job_id=job_id,artifact_id=artifact_id,html_graph_review=binding,html_projection=result,html_review_manifest=(capture or {}).get('sha256'),created_at=now(),spent=0,issues=[])
                    with store.transaction():
                        for table in ('runs','jobs'):store.db.execute(f'INSERT INTO {table} VALUES (?,?)',(run['id'],json.dumps(run)))
                        for file in artifacts:store.db.execute('INSERT INTO artifacts VALUES (?,?,?)',(uuid.uuid4().hex,run['id'],json.dumps(file)))
            finally:store.close()
            durable_json(path,result)
            return result
        finally:
            if stage.exists():shutil.rmtree(stage)

    def _validate_render(self,artifact,expected,output_format,category,platform=None,surface='mobile',requested_alias='',viewport=None,device=None,legacy=False):
        from .packages import source_file
        if safe(artifact['path'])!=safe(expected):raise ValueError('HTML review file path changed')
        source_file(artifact['path'],artifact['sha256'],expected.parent,output_format)
        if artifact['format']!=output_format:raise ValueError('HTML review format changed')
        if output_format=='png':
            from PIL import Image
            with Image.open(artifact['path']) as image:
                pixels=artifact.get('pixel_dimensions')
                if not pixels or image.size!=(pixels['width'],pixels['height']):raise ValueError('HTML PNG dimensions changed')

    def inspect(self,job_id,artifact_id):
        if not self.owns(job_id,artifact_id):raise ValueError('Unknown dedicated HTML artifact')
        root=self._output_root(job_id);path=safe(root/(artifact_id+'.json'))
        with version_lock(root,artifact_id):
            from .html_review import recover,validate_set
            from .phone_review import recover_decision
            recover(self,root,artifact_id);recover_decision(self,root,artifact_id)
            result=json.loads(path.read_text())
            from .html_artifacts import validate_review_binding
            validate_review_binding(self,result)
            if result.get('capture_manifest'):validate_capture_set(result)
            else:validate_set(self,result,Path(result['artifacts'][0]['path']).parent)
            if result.get('output_path'):self._publish_single(result)
            return result

    def decide_artifact(self,job_id,artifact_id,decision,feedback=''):
        result=self.inspect(job_id,artifact_id)
        store=Store(self._database_path())
        try:package=store.member_package(job_id=job_id,artifact_id=artifact_id)
        finally:store.close()
        if package:
            if decision=='accept':raise ValueError('Connected HTML requires accept-package with its exact fingerprint')
            with self._package_review() as review:return review.reject_member(package,artifact_id=artifact_id,feedback=feedback)
        if result.get('capture_manifest'):
            from .phone_review import decide_phone
            result=decide_phone(self,job_id,artifact_id,decision,feedback)
        else:
            from .html_review import decide_html
            result=decide_html(self,job_id,artifact_id,decision,feedback)
        if decision=='accept':result=self._publish_single(result)
        return result

    def _publish_single(self,result):
        if self.settings.output_dir is None:return result
        if result.get('package_id'):raise ValueError('Connected HTML publishes through accept-package only')
        with version_lock(self._output_root(result['job_id']),result['artifact_id']+'_OUTPUT'):
            return self._publish_single_locked(result)

    def _publish_single_locked(self,result):
        from .package_publication import safe_directory,rename_exclusive
        from .packages import source_file
        store=Store(self._database_path())
        try:
            run=store.run(result['run_id']);validate_graph_binding(result,run)
            if run['status']!='accepted' or run.get('decision')!=result.get('decision'):raise ValueError('Only exact human-accepted HTML may publish')
            output=safe_directory(self.settings.output_dir)
            if output!=safe_directory(run['config']['output_dir']):raise ValueError('HTML publication output root changed')
            accepted=safe_directory(self.settings.accepted_dir);generated=self._output_root(result['job_id'])
            if any(output==item or output.is_relative_to(item) or item.is_relative_to(output) for item in (accepted,generated)):raise ValueError('HTML publication roots must be separate')
            output.mkdir(parents=True,exist_ok=True);target=output/(result['job_id']+'_'+result['artifact_id'])
            files=[source_file(file['path'],file['sha256'],accepted,file['format']) for file in result['artifacts']]
            names=[f'{index:02d}-page.{file["format"]}' for index,file in enumerate(files,1)]
            journal=safe(generated/('.'+result['artifact_id']+'.html-output.json'))
            binding=dict(target=str(target),decision=result['decision'],files=dict(zip(names,[file['sha256'] for file in files])))
            if journal.exists():
                previous=json.loads(journal.read_text())
                if previous['binding']!=binding:raise ValueError('HTML publication journal changed')
                abandoned=safe(previous['stage'])
                if abandoned.parent!=output or not abandoned.name.startswith('.html-output-'):raise ValueError('Unsafe HTML publication staging')
                if abandoned.exists():shutil.rmtree(abandoned)
            if target.exists():
                if target.is_symlink() or {p.name:digest(safe(p)) for p in target.iterdir()}!=dict(zip(names,[file['sha256'] for file in files])):raise ValueError('Published HTML set changed')
            else:
                stage=Path(tempfile.mkdtemp(prefix='.html-output-',dir=output))
                durable_json(journal,dict(binding=binding,stage=str(stage)))
                try:
                    for name,file in zip(names,files):
                        destination=stage/name;shutil.copyfile(file['path'],destination)
                        with destination.open('rb') as stream:os.fsync(stream.fileno())
                    if {p.name:digest(p) for p in stage.iterdir()}!=dict(zip(names,[file['sha256'] for file in files])):raise ValueError('HTML publication bytes changed')
                    from .phone_review import sync_directory
                    sync_directory(stage);rename_exclusive(stage,target);sync_directory(output)
                finally:
                    if stage.exists():shutil.rmtree(stage)
            result=dict(result,output_path=str(target),output_files=[dict(path=str(target/name),sha256=file['sha256'],format=file['format']) for name,file in zip(names,files)])
            store.update_run(result['run_id'],output_path=str(target),output_files=result['output_files'])
            durable_json(self._output_root(result['job_id'])/(result['artifact_id']+'.json'),result)
            journal.unlink(missing_ok=True)
            return result
        finally:store.close()

    def _validate_context(self,draft,context):
        revision=context.get('revision')
        prior=(revision or {}).get('prior_draft') or next(iter(context.get('prior') or []),None)
        if not prior:return
        if draft.get('article'):
            if not prior.get('article'):raise ValueError('HTML revision changed page category')
            for key in ('publisher','author'):
                if draft['article'][key]!=prior['article'][key]:raise ValueError('Connected HTML changed invented '+key)
            if revision and revision.get('title') is not None and draft['article']['title']!=revision['title']:raise ValueError('HTML revision changed the explicit title')
        else:
            if draft.get('identities')!=prior.get('identities'):raise ValueError('Connected HTML changed its saved identity pool')
            if revision and revision.get('title') is not None and draft['content']['title']!=revision['title']:raise ValueError('HTML revision changed the explicit title')

    def preflight_batch(self,request,seed=0):
        request=self._normalize(request)
        job_id=request.job_id or 'HTML_'+uuid.uuid4().hex[:16].upper()
        request=request.model_copy(update={'job_id':job_id})
        counts,gate,authorization=self._gate(request,job_id,seed,None,None)
        if gate:return gate
        if counts and max(counts)>20:
            record=self._ledger('create_pending',request.model_dump(),counts,seed,job_id,dict(mode='html',revision=None),revision_identity=hashlib.sha256(json.dumps(dict(mode='html',revision=None),sort_keys=True).encode()).hexdigest())
            return record
        return None

    def _seal(self,path):
        path=safe(path);store=Store(self._database_path())
        try:
            value=dict(path=str(path),sha256=digest(path))
            with store.transaction():
                row=store.db.execute('SELECT data FROM html_graph_seals WHERE id=?',(path.parent.name,)).fetchone()
                if row and json.loads(row['data'])!=value:raise ValueError('HTML graph seal conflicts with prior reviewed bytes')
                store.db.execute('INSERT OR IGNORE INTO html_graph_seals VALUES (?,?)',(path.parent.name,json.dumps(value)))
        finally:store.close()

    def _check_seal(self,path):
        path=safe(path);store=Store(self._database_path())
        try:
            row=store.db.execute('SELECT data FROM html_graph_seals WHERE id=?',(path.parent.name,)).fetchone()
            if row is None or json.loads(row['data'])!=dict(path=str(path),sha256=digest(path)):raise ValueError('HTML graph is not sealed to exact reviewed bytes')
        finally:store.close()
