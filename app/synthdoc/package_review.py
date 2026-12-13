import copy
import fcntl
import hashlib
import json
import os
import re
from contextlib import contextmanager
from pathlib import Path

from .packages import source_file
from .pdf import validate_pdf
from .phone_review import durable_json, validate_capture_set
from .storage import Store, now


def fingerprint(package):
    members=[]
    for member in package['members']:
        item={key:member[key] for key in ('index','document_id','version','artifact_id') if key in member}
        item['files']=[dict(name=Path(file['path']).name,format=file['format'],sha256=file['sha256'],role=file['role']) for file in member['files']]
        item['capture_manifest_sha256']=(member.get('capture_manifest') or {}).get('sha256')
        members.append(item)
    payload=dict(package_id=package['package_id'],package_version=package.get('package_version',1),members=members)
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def package_preview(package):
    result=copy.deepcopy(package)
    result['package_version']=package.get('package_version',1)
    result['fingerprint']=fingerprint(package)
    result['preview_paths']=[file['path'] for member in package['members'] for file in member['files']]
    result['output_path']=package.get('output_path')
    result['publication_pending']=package['status']=='accepted' and (package.get('publication') or {}).get('state')!='published'
    return result


class PackageReview:
    def __init__(self,settings):
        self.settings=settings
        self.root=Path(settings.data_dir).absolute()
        if any(path.is_symlink() for path in (self.root,*self.root.parents,self.root/'system.sqlite')):
            raise ValueError('Package storage path is unsafe')
        self.store=Store(self.root/'system.sqlite')

    def close(self):
        self.store.close()

    def __enter__(self):
        return self

    def __exit__(self,*exc):
        self.close()

    @contextmanager
    def lock(self,identifier):
        if not re.fullmatch(r'PKG_[a-f0-9]{32}',identifier):
            raise ValueError('Invalid package ID')
        path=self.root/(identifier+'.review.lock')
        descriptor=os.open(path,os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
        try:
            fcntl.flock(descriptor,fcntl.LOCK_EX)
            yield
        finally:
            os.close(descriptor)

    def _save(self,package):
        self.store.db.execute('UPDATE packages SET data=? WHERE id=?',(json.dumps(package),package['package_id']))

    def _read_member(self,package,slot):
        if 'document_id' in slot:
            value=self.store.version(slot['document_id'],slot['version'])
            expected_run=slot.get('run_id',package['owner_id'])
            if value['run_id']!=expected_run or value.get('package_id')!=package['package_id']:
                raise ValueError('Package PDF ownership changed')
            return value,None
        path=Path(package['source_root'])/(slot['artifact_id']+'.json')
        source_file(str(path),None,package['source_root'],'json','internal')
        value=json.loads(path.read_text())
        if value.get('job_id')!=package['owner_id'] or value.get('artifact_id')!=slot['artifact_id'] or value.get('package_id')!=package['package_id'] or value.get('story_index')!=slot['index']:
            raise ValueError('Package artifact ownership changed')
        if value.get('run_id'):
            run=self.store.run(value['run_id'])
            if run.get('job_id')!=package['owner_id'] or run.get('artifact_id')!=slot['artifact_id']:
                raise ValueError('Package artifact run changed')
            if run.get('decision',{}).get('package_id')==package['package_id']:
                value=dict(value,status=run['status'],decision=run['decision'])
        return value,path

    def _previously_approved(self,package,member):
        for snapshot in package.get('history',[]):
            if snapshot.get('status') not in {'accepted','published'}:
                continue
            for old in snapshot['members']:
                keys=('document_id','version') if 'document_id' in member else ('artifact_id',)
                if all(old.get(key)==member.get(key) for key in keys) and old['files']==member['files']:
                    return True
        return False

    def _validate(self,package,require_pending=True):
        if len(package['slots'])<2 or len(package['members'])!=len(package['slots']):
            raise ValueError('Package membership is incomplete')
        seen=set()
        paths=set()
        values=[]
        for index,(slot,member) in enumerate(zip(package['slots'],package['members']),1):
            if slot['index']!=index or any(member.get(key)!=slot[key] for key in slot if key!='run_id'):
                raise ValueError('Package exact order or membership changed')
            key=(member.get('document_id'),member.get('version'),member.get('artifact_id'))
            if key in seen or not member['files']:
                raise ValueError('Package member is duplicate or incomplete')
            seen.add(key)
            value,path=self._read_member(package,slot)
            if value.get('run_id') and self.store.run(value['run_id']).get('html_graph_review'):
                from .html_lifecycle import validate_graph_binding
                validate_graph_binding(value,self.store.run(value['run_id']))
            allowed={'pending_human_review'}
            if package.get('decision') or self._previously_approved(package,member):
                allowed.add('accepted')
            if value['status']=='accepted' and path is not None:
                changes=[change for snapshot in [package,*package.get('history',[])] for change in snapshot.get('record_updates',[]) if change['path']==str(path)]
                raw=path.read_bytes()
                saved=json.loads(raw)
                if not any(saved==change['record'] or hashlib.sha256(raw).hexdigest()==change['before_sha256'] for change in changes):
                    raise ValueError('Accepted package source record changed')
            if require_pending and value['status'] not in allowed:
                raise ValueError('Package member is rejected, incomplete or not pending review')
            if 'document_id' in slot:
                root=self.root/'drafts'/slot['document_id']/str(slot['version'])
                if len(member['files'])!=1 or member['files'][0]['path']!=value.get('pdf_path') or member['files'][0]['sha256']!=value.get('pdf_hash'):
                    raise ValueError('Package PDF source changed')
                source_file(value['pdf_path'],value['pdf_hash'],root,'pdf')
                validate_pdf(Path(value['pdf_path']),value)
            else:
                if not isinstance(value.get('artifacts'),list) or not all(isinstance(file,dict) for file in value['artifacts']):
                    raise ValueError('Invalid package artifact file list')
                original_files=[dict(path=file['path'],sha256=file['sha256'],format=file.get('format','png'),role=file.get('role','deliverable')) for file in value['artifacts']]
                if original_files!=member['files']:
                    raise ValueError('Package artifact files changed')
                if value.get('capture_manifest'):
                    manifest=member.get('capture_manifest') or {}
                    if manifest.get('sha256')!=value['capture_manifest']['sha256'] or manifest.get('path')!=value['capture_manifest']['path']:
                        raise ValueError('Package phone manifest changed')
                    validate_capture_set(value,Path(package['source_root'])/(slot['artifact_id']+'.capture-set'))
                elif member.get('capture_manifest'):
                    raise ValueError('Package phone manifest is missing')
                for file in member['files']:
                    source_file(file['path'],file['sha256'],package['source_root'],file['format'],file['role'])
                if value['status']=='pending_human_review' and source_file(str(path),None,package['source_root'],'json','internal')['sha256']!=member['source_record']['sha256']:
                    raise ValueError('Package source record changed after review')
            for file in member['files']:
                if file['path'] in paths:
                    raise ValueError('Package contains duplicate deliverables')
                paths.add(file['path'])
            values.append((value,path))
        return values

    def status(self,identifier):
        package=self.store.package(identifier)
        result=package_preview(package)
        try:
            values=self._validate(package)
            from .package_publication import validate_saved
            validate_saved(self,package)
            result['current_review_states']=[value['status'] for value,path in values]
            result['validation_errors']=[]
        except (ValueError,OSError,KeyError) as error:
            result['validation_errors']=[str(error)]
            if package['status'] not in {'accepted','published'}:
                result['status']='blocked'
        return result

    def _recover_records(self,package):
        for change in package.get('record_updates',[]):
            path=Path(change['path'])
            source_file(str(path),None,package['source_root'],'json','internal')
            current=json.loads(path.read_text())
            if current.get('decision')==change['record']['decision'] and current.get('status')=='accepted':
                if current!=change['record']:
                    raise ValueError('Accepted package record changed after approval')
                continue
            if hashlib.sha256(path.read_bytes()).hexdigest()!=change['before_sha256']:
                raise ValueError('Package decision record changed during recovery')
            durable_json(path,change['record'])

    def accept(self,identifier,reviewed_fingerprint,human_approved=False):
        if human_approved is not True:
            raise ValueError('Explicit human approval is required for accept-package')
        with self.lock(identifier):
            package=self.store.package(identifier)
            if reviewed_fingerprint!=fingerprint(package):
                raise ValueError('Package fingerprint is stale or mismatched')
            if package.get('decision'):
                if package['decision']['fingerprint']!=reviewed_fingerprint:
                    raise ValueError('Package approval belongs to an earlier selection')
                self._validate(package)
                self._recover_records(package)
                from .package_publication import publish
                publish(self,package)
                return self.status(identifier)
            values=self._validate(package)
            if package['status'] not in {'pending_human_review','incomplete'}:
                raise ValueError('Only a complete pending package can be approved')
            from .package_publication import plan
            publication=plan(self,package)
            decision=dict(action='accept',package_id=identifier,package_version=package.get('package_version',1),fingerprint=reviewed_fingerprint,human_approved=True,decided_at=now())
            updates=[]
            approvals=[]
            with self.store.transaction():
                if self.store.package(identifier)!=package:
                    raise ValueError('Package changed during approval')
                self._validate(package)
                for member,(value,path) in zip(package['members'],values):
                    detail=dict(decision)
                    if value['status']=='accepted':
                        detail.update(reused_decision=value['decision'],index=member['index'])
                        approvals.append(detail)
                        event=dict(detail,kind='decision',run_id=value['run_id'],id=identifier+':'+str(decision['package_version'])+':'+str(member['index']))
                        self.store.db.execute('INSERT INTO events VALUES (?,?,?,?)',(event['id'],'decision',value['run_id'],json.dumps(event)))
                        member.update(generation_status='accepted',review_state='accept')
                        continue
                    if path is None:
                        detail.update(document_id=value['document_id'],version=value['version'],pdf_hash=value['pdf_hash'])
                        value.update(status='accepted',decision=detail)
                        self.store.db.execute('UPDATE versions SET data=? WHERE document_id=? AND version=?',(json.dumps(value),value['document_id'],value['version']))
                    else:
                        detail['hashes']={item.get('file',Path(item['path']).name):item['sha256'] for item in value['artifacts']}
                        if value.get('capture_manifest'):
                            detail['manifest_sha256']=value['capture_manifest']['sha256']
                        before=hashlib.sha256(path.read_bytes()).hexdigest()
                        value.update(status='accepted',decision=detail)
                        updates.append(dict(path=str(path),before_sha256=before,record=value))
                        run=self.store.run(value['run_id'])
                        run.update(status='accepted',decision=detail)
                        for table in ('runs','jobs'):
                            self.store.db.execute(f'UPDATE {table} SET data=? WHERE id=?',(json.dumps(run),value['run_id']))
                    approvals.append(dict(detail,index=member['index']))
                    member.update(generation_status='accepted',review_state='accept')
                    event=dict(detail,kind='decision',run_id=value['run_id'],id=identifier+':'+str(decision['package_version'])+':'+str(member['index']))
                    self.store.db.execute('INSERT INTO events VALUES (?,?,?,?)',(event['id'],'decision',value['run_id'],json.dumps(event)))
                package.update(status='accepted',decision=decision,publication=publication,approval_records=approvals,record_updates=updates,publication_pending=True,package_version=decision['package_version'])
                self._save(package)
                event=dict(decision,kind='package_decision',id=identifier+':'+str(decision['package_version']))
                self.store.db.execute('INSERT INTO events VALUES (?,?,?,?)',(event['id'],'package_decision',package['owner_id'],json.dumps(event)))
            self._recover_records(package)
            from .package_publication import publish
            publish(self,package)
            return self.status(identifier)

    def _recover_rejections(self,package):
        for change in package.get('rejection_updates',[]):
            path=Path(change['path'])
            source_file(str(path),None,package['source_root'],'json','internal')
            raw=path.read_bytes()
            if json.loads(raw)==change['record']:
                continue
            if hashlib.sha256(raw).hexdigest()!=change['before_sha256']:
                raise ValueError('Rejected package record changed during recovery')
            durable_json(path,change['record'])

    def reject_member(self,identifier,document_id=None,version=None,artifact_id=None,feedback=''):
        with self.lock(identifier):
            package=self.store.package(identifier)
            self._recover_rejections(package)
            if package.get('decision'):
                raise ValueError('An approved package selection is immutable; request a revision')
            for slot in package['slots']:
                if document_id and slot.get('document_id')==document_id and slot.get('version')==version or artifact_id and slot.get('artifact_id')==artifact_id:
                    break
            else:
                raise ValueError('Member is not selected in this package')
            value,path=self._read_member(package,slot)
            if value['status']=='rejected':
                return value
            if value['status']!='pending_human_review':
                raise ValueError('Only a pending member can be rejected')
            decision=dict(action='reject',package_id=identifier,feedback=feedback,decided_at=now())
            if path is None:
                decision.update(document_id=document_id,version=version,pdf_hash=value['pdf_hash'])
            else:
                decision['hashes']={item.get('file',Path(item['path']).name):item['sha256'] for item in value['artifacts']}
                if value.get('capture_manifest'):
                    decision['manifest_sha256']=value['capture_manifest']['sha256']
            value.update(status='rejected',decision=decision)
            with self.store.transaction():
                if path is None:
                    self.store.db.execute('UPDATE versions SET data=? WHERE document_id=? AND version=?',(json.dumps(value),document_id,version))
                else:
                    run=self.store.run(value['run_id'])
                    run.update(status='rejected',decision=decision)
                    for table in ('runs','jobs'):
                        self.store.db.execute(f'UPDATE {table} SET data=? WHERE id=?',(json.dumps(run),value['run_id']))
                    package.setdefault('rejection_updates',[]).append(dict(path=str(path),before_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),record=value))
                package['status']='blocked'
                package['members'][slot['index']-1].update(generation_status='rejected',review_state='reject')
                self._save(package)
                event=dict(decision,id=identifier+':reject:'+str(package.get('package_version',1))+':'+str(slot['index']))
                self.store.db.execute('INSERT INTO events VALUES (?,?,?,?)',(event['id'],'decision',value['run_id'],json.dumps(event)))
            self._recover_rejections(package)
            return value

    def revision_binding(self,identifier,document_id=None,version=None,artifact_id=None):
        with self.lock(identifier):
            package=self.store.package(identifier)
            self._recover_rejections(package)
            if package.get('decision'):
                self._recover_records(package)
            for slot in package['slots']:
                if document_id and slot.get('document_id')==document_id and slot.get('version')==version or artifact_id and slot.get('artifact_id')==artifact_id:
                    value,path=self._read_member(package,slot)
                    if value['status'] not in {'pending_human_review','accepted','rejected'}:
                        raise ValueError('Read a complete package member before revising')
                    return dict(package_id=identifier,fingerprint=fingerprint(package),slot=slot)
            raise ValueError('Revision source is no longer selected in the package')

    def replace_member(self,binding,replacement):
        identifier=binding['package_id']
        with self.lock(identifier):
            package=self.store.package(identifier)
            index=binding['slot']['index']-1
            if package['slots'][index].get('document_id')==replacement.get('document_id') and package['slots'][index].get('version')==replacement.get('version') and package['slots'][index].get('artifact_id')==replacement.get('artifact_id'):
                return self.status(identifier)
            if binding['fingerprint']!=fingerprint(package) or binding['slot']!=package['slots'][index]:
                raise ValueError('Package selection changed while the revision was generated')
            if replacement['status']!='pending_human_review' or replacement.get('package_id')!=identifier:
                raise ValueError('Replacement must be a completed pending member of this package')
            previous=copy.deepcopy({key:value for key,value in package.items() if key!='history'})
            candidate=copy.deepcopy(package)
            candidate.setdefault('history',[]).append(previous)
            candidate['package_version']=package.get('package_version',1)+1
            candidate['status']='pending_human_review'
            for key in ('decision','approval_records','record_updates','rejection_updates','output_path','publication_pending','publication'):
                candidate.pop(key,None)
            if 'document_id' in binding['slot']:
                if replacement.get('document_id')!=binding['slot']['document_id'] or replacement.get('parent_version')!=binding['slot']['version']:
                    raise ValueError('Replacement PDF does not revise the selected version')
                slot=dict(document_id=replacement['document_id'],version=replacement['version'],index=index+1,run_id=replacement['run_id'])
                file=source_file(replacement['pdf_path'],replacement['pdf_hash'],self.root/'drafts'/slot['document_id']/str(slot['version']),'pdf')
                member=dict(document_id=slot['document_id'],version=slot['version'],index=index+1,generation_status='pending_human_review',review_state='pending',files=[file])
            else:
                if replacement.get('job_id')!=package['owner_id'] or replacement.get('revision_of')!=binding['slot']['artifact_id']:
                    raise ValueError('Replacement artifact does not revise the selected member')
                from .packages import artifact_member
                slot=dict(artifact_id=replacement['artifact_id'],index=index+1)
                member=artifact_member(replacement,package['owner_id'],package['source_root'],identifier,allow_revision=True)
            candidate['slots'][index]=slot
            candidate['members'][index]=member
            self._validate(candidate,require_pending=False)
            if any(value['status'] not in {'pending_human_review','accepted'} for value,path in self._validate(candidate,require_pending=False)):
                candidate['status']='blocked'
            with self.store.transaction():
                if self.store.package(identifier)!=package:
                    raise ValueError('Package changed while replacing a member')
                self._save(candidate)
            return self.status(identifier)
