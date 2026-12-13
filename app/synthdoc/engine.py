from .packages import pdf_members
import fcntl
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict

from faker import Faker
from langgraph.graph import END, START, StateGraph

from .config import public_data, sanitize
from .contracts import Content, Plan, QualityReport, Request
from .data_visuals import content_words,layout_issues,manuscript_prose
from .personas import assign_personas, contains_emoji, contains_profanity
from .pdf import raw_visible_time_values
from .presentation_policy import realism_findings, validate_requested_presentation, validate_visible_content
from .presentation_versions import record_policy_conflict
from .routing import BudgetError, ModelBackend, Router
from .storage import Store
from .template_selection import select_template
from .temporal_context import validate_prompt_time
from .time_presentation import make_time_context
from .web_addresses import invented_email_v2
from .output_language import display_name_map, translation_map, required_ui_strings, language_code, language_findings, time_locale, validate_prompt_language


class GraphState(TypedDict):
    document_id: str
    version: int


class Engine:
    def __init__(self, settings, backend=None, renderer=None):
        settings.prepare()
        self.settings = settings
        self.store = Store(Path(settings.data_dir)/'system.sqlite')
        self.router = Router(settings,self.store,backend or ModelBackend())
        if renderer is None:
            from .pdf import render_pdf

            renderer=render_pdf
        self.renderer = None if renderer is False else renderer

    @staticmethod
    def reject_ungated_messaging(request):
        if request.category=='messaging':
            raise ValueError('Messaging generation requires ArtifactWorkflow and its confirmation gate')

    def submit(self, request):
        self.reject_ungated_messaging(request)
        if request.presentation_policy_version not in (None, 2):
            error=ValueError('New document runs require the current presentation policy')
            record_policy_conflict(self.settings.data_dir,request,error,'normal_pdf_preflight')
            raise error
        request = request.model_copy(update={'presentation_policy_version': 2})
        try:
            validate_requested_presentation(request)
            self.settings.check_request(request)
            validate_prompt_time(request)
            validate_prompt_language(request)
            time_context=self.time_context(request)
        except ValueError as error:
            record_policy_conflict(self.settings.data_dir,request,error,'normal_pdf_preflight')
            raise
        run = self.store.create_run(public_data(request.model_dump()),public_data(self.settings.model_dump()),parent=None)
        run=self.store.update_run(run['id'],original_request=public_data(request.model_dump()),
                                  explicit_fields=sorted(request.model_fields_set),time_presentation=time_context)
        self.prepare_versions(run)
        if request.package_connected:
            slots=[dict(document_id=value['document_id'],version=value['version'],index=index+1) for index,value in enumerate(self.store.versions(run['id']))]
            package=self.store.create_package('pdf_run',run['id'],public_data(request.model_dump()),slots,Path(self.settings.data_dir)/'drafts')
            self.store.update_run(run['id'],package_id=package['package_id'])
            for value in self.store.versions(run['id']):
                self.store.update_version(value['document_id'],value['version'],package_id=package['package_id'])
        return run['id']

    def time_context(self,request,prior=None):
        if prior and prior.get('version')==1 and request.captured_at is None and (
            request.time_zone is None or request.time_zone==prior.get('time_zone')):
            candidate=make_time_context(time_locale(request.language,request.faker.locale),prior['time_zone'],prior['captured_at'])
            if candidate['locale']==prior.get('locale'):
                return prior
        locale=time_locale(request.language,request.faker.locale)
        return make_time_context(locale,request.time_zone or (prior or {}).get('time_zone','UTC'),
                                 request.captured_at or datetime.now(timezone.utc).isoformat())

    def prepare_versions(self,run):
        request=Request.model_validate(run['request'])
        versions=self.store.versions(run['id'])
        if len(versions)>request.quantity:
            raise ValueError('Run contains more versions than its requested quantity')
        for index in range(len(versions),request.quantity):
            parent=run.get('parent') or {}
            version=self.store.create_version(run['id'],parent.get('document_id'),parent.get('version'),parent.get('feedback',''))
            versions.append(version)
        for index,version in enumerate(versions):
            if version.get('identity'):
                continue
            if run.get('parent'):
                parent=run['parent']
                original=self.store.version(parent['document_id'],parent['version'])
                self.store.update_version(version['document_id'],version['version'],phase='planned',plan=original['plan'],
                                          content=original['content'],identity=original['identity'],index=original.get('index',0),
                                          **({'personas':original['personas'],'persona_selection':original['persona_selection']}
                                             if original.get('personas') else {}),
                                          **({'template_selection':original['template_selection']} if original.get('template_selection') else {}))
                continue
            self.store.update_version(version['document_id'],version['version'],index=index)

    def execute(self, run_id):
        run = self.store.run(run_id)
        request = Request.model_validate(run['request'])
        if request.category=='messaging':
            versions=self.store.versions(run_id)
            terminal={'pending_human_review','accepted','rejected'}
            complete=bool(versions) and (all(version['status'] in terminal for version in versions) or
                    run.get('status')=='generation_complete' and all(version['status'] in terminal|{'review_passed'} for version in versions))
            if complete:
                return self.status(run_id)
            self.reject_ungated_messaging(request)
        if public_data(self.settings.model_dump()) != run['config']:
            raise ValueError('Resume requires the original configuration snapshot')
        lock_path = Path(self.settings.data_dir)/(run_id+'.lock')
        with lock_path.open('a') as lock:
            try:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('This run is already executing') from None
            self.prepare_versions(run)
            visited=set()
            while True:
                remaining=[v for v in self.store.versions(run_id) if (v['document_id'],v['version']) not in visited]
                if not remaining:
                    break
                version=remaining[0]
                visited.add((version['document_id'],version['version']))
                if version['status'] in ('pending_human_review','accepted','rejected'):
                    continue
                self.process(request,version)
                run=self.store.run(run_id)
                if run.get('package_id'):
                    self.store.update_package_members(run['package_id'],pdf_members(self.store,run,self.settings))
                    if self.store.version(version['document_id'],version['version'])['status']!='pending_human_review':
                        break
                request=Request.model_validate(run['request'])
                self.prepare_versions(run)
            versions = self.store.versions(run_id)
            counts = dict(Counter(v['status'] for v in versions))
            success = all(v['status'] in ('pending_human_review','accepted','rejected','review_passed') for v in versions)
            self.store.update_run(run_id,status='generation_complete' if success else 'incomplete',counts=counts)
        if run.get('package_revision'):
            from .package_review import PackageReview
            versions=self.store.versions(run_id)
            if len(versions)==1 and versions[0]['status']=='pending_human_review':
                with PackageReview(self.settings) as review:
                    review.replace_member(run['package_revision'],versions[0])
        return self.status(run_id)

    def status(self,run_id):
        run = self.store.run(run_id)
        versions = self.store.versions(run_id)
        run['counts'] = dict(Counter(v['status'] for v in versions))
        usage=self.store.events(run_id,'call_usage')
        routes=self.store.events(run_id,'call_started')
        known=[u for u in usage if u['usage'] is not None]
        run['usage_summary']=dict(charged_tokens=run['spent'],reported_tokens=sum(u['usage']['total_tokens'] for u in known),
                                  unknown_usage_calls=len(routes)-len(known),
                                  model_effort_counts=dict(Counter(f"{e['model']} / {e['effort'] or 'not applicable'}" for e in routes)),
                                  cost_estimate=sum(u['cost_estimate'] for u in usage) if usage and all(u['cost_estimate'] is not None for u in usage) else None)
        result=dict(run=run,documents=versions)
        if run.get('package_id') or run.get('package_revision'):
            identifier=run.get('package_id') or run['package_revision']['package_id']
            from .package_review import package_preview
            result['package']=package_preview(self.store.package(identifier))
        return result

    def process(self,request,initial):
        self.reject_ungated_messaging(request)
        doc_id,number,run_id = initial['document_id'],initial['version'],initial['run_id']
        def current():
            return self.store.version(doc_id,number)
        def save(**values):
            return self.store.update_version(doc_id,number,**public_data(values))
        def key(stage,attempt=0):
            return f'{doc_id}:{number}:{stage}:{attempt}'
        def plan(state):
            nonlocal request
            run = self.store.run(run_id)
            result = Plan.model_validate(run['plan']) if run.get('plan') else self.router.call(run_id,f'{run_id}:planner','planner',Plan,request,{'request':request.model_dump(),'explicit_fields':run.get('explicit_fields',list(request.model_fields_set)), 'allowed_layouts':list(self.settings.layouts),'limits':self.settings.limits.model_dump()})
            if result.clarification:
                raise ValueError('Clarification needed: '+result.clarification)
            updates=result.request_updates.model_dump(exclude_none=True)
            original=run.get('original_request',run['request'])
            if run.get('package_id') and any(key in updates and updates[key]!=original.get(key) for key in ('quantity','package_connected')):
                raise ValueError('Planner changed reserved package membership')
            for field in run.get('explicit_fields',list(original)):
                if field=='layout' and original[field]=='auto':
                    continue
                if field in updates and updates[field]!=original[field]:
                    raise ValueError('Planner changed explicit request field: '+field)
            selection=run.get('template_selection') or select_template(Request.model_validate(original),result,self.settings.layouts,run.get('explicit_fields',list(original)))
            updates['layout']=selection['selected_layout']
            result=result.model_copy(update={'request_updates':result.request_updates.model_copy(update={'layout':updates['layout']})})
            request=self.settings.check_request(Request.model_validate(dict(request.model_dump(),**updates)))
            context=run.get('time_presentation')
            if context:
                context=make_time_context(time_locale(request.language,request.faker.locale),context['time_zone'],context['captured_at'])
            self.store.update_run(run_id,plan=result.model_dump(),request=request.model_dump(),template_selection=selection,
                                  time_presentation=context)
            if not self.store.events(run_id,'template_selected'):
                self.store.event('template_selected',run_id,**selection)
            save(phase='planned',status='in_progress',plan=result.model_dump(),template_selection=selection)
            return state
        def generate(state):
            version = current()
            run=self.store.run(run_id)
            time_context=run.get('time_presentation')
            if request.presentation_policy_version==2 and time_context is None:
                time_context=self.time_context(request,(version.get('content') or {}).get('time_presentation'))
                self.store.update_run(run_id,time_presentation=time_context)
            attempt = version['attempt'] if version['phase']=='generating' else version['attempt']+1
            if attempt>self.settings.limits.attempts:
                raise ValueError('Document revision attempt limit reached')
            if not version.get('identity') and run.get('package_id') and version.get('index',0)>0:
                first=self.store.versions(run_id)[0]
                if first['status']!='pending_human_review' or not first.get('identity'):
                    raise ValueError('Connected package preceding member is incomplete')
                version=save(identity=first['identity'],**({key:first[key] for key in ('personas','persona_selection') if key in first}))
            if not version.get('identity'):
                fake=Faker(request.faker.locale)
                if request.faker.seed is not None:
                    fake.seed_instance(request.faker.seed+version.get('index',0))
                version=save(identity={'name':fake.name(),'city':fake.city(),'organization':fake.company()})
            if request.presentation_policy_version==2:
                identity=dict(version['identity'])
                identity_id=identity.get('identity_id') or 'PERSON_' + str(
                    int.from_bytes(hashlib.sha256(doc_id.encode()).digest()[:10], 'big'))
                if identity.get('address_policy_version')!=2 or not identity.get('email'):
                    identity['email']=invented_email_v2(identity_id,doc_id,display_name=identity.get('name',''))
                    identity['address_policy_version']=2
                identity['identity_id']=identity_id
                if identity!=version['identity']:
                    version=save(identity=identity)
            if (request.voice_guidance or request.speaker_styles or request.speaker_profiles) and not version.get('personas'):
                identity_id = version['identity'].get('identity_id') or 'PERSON_' + str(
                    int.from_bytes(hashlib.sha256(doc_id.encode()).digest()[:10], 'big'))
                identity = dict(version['identity'], identity_id=identity_id)
                profiles, selection = assign_personas([identity], request, request.faker.seed or 0, doc_id)
                version = save(identity=identity, personas=profiles, persona_selection=selection)
            save(attempt=attempt,phase='generating',status='in_progress')
            payload = dict(request=request.model_dump(),plan=version['plan'],identity=version.get('identity',{}),
                           personas=version.get('personas',{}),persona_selection=version.get('persona_selection',{}),
                           time_presentation=time_context,
                           required_ui_strings=required_ui_strings('document',request.layout,'pdf',self.settings.layouts[request.layout],self.settings.templates_dir),
                           document_index=version.get('index',0),feedback=version.get('feedback',''),issues=version['issues'])
            if run.get('package_id'):
                payload['series_history']=[item['content'] for item in self.store.versions(run_id) if item.get('index',0)<version.get('index',0) and item.get('content')]
                payload['continuity_rule']='Continue the shared scenario and saved identity in order. Package and membership metadata remain internal; do not mention them in visible content.'
            if time_context:
                payload['visible_time_rule']='Use the saved time zone to display canonical instants as natural local prose; keep raw ISO timestamps internal.'
            if version.get('content'):
                payload['previous_content'] = version['content']
            result = self.router.call(run_id,key('generator',attempt),'generator',Content,request,payload,attempt,
                                      complex_hint=version['plan']['complexity']=='complex' or len(version.get('feedback',''))>400)
            if result.refusal:
                raise ValueError('Generation refused: '+result.refusal)
            content = Content.model_validate(result.model_dump(),context={'layout':request.layout}).model_dump()
            if request.presentation_policy_version == 2:
                content = Content.model_validate(dict(content, presentation_policy_version=2,time_presentation=time_context)).model_dump()
            save(content=content,phase='generated')
            return state
        def review(state):
            version=current()
            payload=dict(request=request.model_dump(),plan=version['plan'],content=version['content'],
                         personas=version.get('personas',{}),persona_selection=version.get('persona_selection',{}),
                         required_ui_strings=required_ui_strings('document',request.layout,'pdf',self.settings.layouts[request.layout],self.settings.templates_dir),
                         time_presentation=version['content'].get('time_presentation'))
            report=self.router.call(run_id,key('reviewer',version['attempt']),'reviewer',QualityReport,request,payload,version['attempt'],version['plan']['complexity']=='complex')
            issues=[dict(criterion=c.name,evidence=c.evidence,fix=c.issue) for c in report.criteria if not c.passed]
            content=Content.model_validate(version['content'])
            issues.extend(realism_findings(content.model_dump(),request.language,request.prompt))
            issues.extend(language_findings(content.model_dump(),request.language,request.prompt))
            if language_code(request.language) != 'en':
                names=display_name_map(content.model_dump())
                phrases=translation_map(content.model_dump())
                identity_id=version['identity'].get('identity_id')
                if identity_id not in names or len(names)!=len(content.display_names):
                    issues.append(dict(criterion='output_language',evidence='Missing or duplicate document display name',fix='Supply one invented display name for the saved identity in the requested language'))
                missing=set(required_ui_strings('document',request.layout,'pdf',self.settings.layouts[request.layout],self.settings.templates_dir))-set(phrases)
                if missing or len(phrases)!=len(content.ui_translations):
                    issues.append(dict(criterion='output_language',evidence='Missing or duplicate document interface translations: '+', '.join(sorted(missing)),fix='Translate each required visible template phrase once'))
            if request.presentation_policy_version == 2:
                try:validate_visible_content(content.model_dump())
                except ValueError as error:
                    if not any(item['criterion']=='realism' for item in issues):
                        issues.append(dict(criterion='realism',evidence=str(error),fix='Remove the origin cue from visible text while preserving facts and required fields'))
                raw_times=raw_visible_time_values(content.model_dump())
                if raw_times:
                    issues.append(dict(criterion='time_presentation',evidence='Raw ISO date and time in visible content: '+raw_times[0][:120],
                                       fix='Keep the exact event instant and express it as natural local date and time using the saved time presentation context'))
            if version.get('personas') and any(
                profile['emoji_preference']=='none' for profile in version['personas'].values()
            ) and any(contains_emoji(value) for value in [*content.paragraphs,*manuscript_prose(content),
                                                           *(message.text for message in content.messages)]):
                issues.append(dict(criterion='persona_voice',evidence='Character voice used an emoji despite a none preference',
                                   fix='Remove emojis from the character voice'))
            if version.get('personas') and any(
                profile.get('swearing_level')=='none' for profile in version['personas'].values()
            ) and any(contains_profanity(value) for value in [*content.paragraphs,*manuscript_prose(content),
                                                               *(message.text for message in content.messages)]):
                issues.append(dict(criterion='persona_voice',evidence='Character voice used profanity despite a none preference',
                                   fix='Remove profanity from the character voice'))
            issues.extend(layout_issues(content,request.layout))
            words=content_words(content,request.layout,request.language)
            if abs(words-request.target_words)>request.target_words*self.settings.limits.word_tolerance:
                issues.append(dict(criterion='request_compliance',evidence=f'Content has {words} words',fix=f'Meet target of {request.target_words} words within configured tolerance'))
            prose=manuscript_prose(content) if request.layout=='research_paper' else content.paragraphs
            normalized=[' '.join(p.lower().split()) for p in prose]
            if len(set(normalized))!=len(normalized) or any(re.search(r'\[(TODO|INSERT|PLACEHOLDER)\]',p) for p in prose):
                issues.append(dict(criterion='completeness',evidence='Duplicate paragraph or unfinished placeholder',fix='Complete original prose without duplicate paragraphs or placeholders'))
            self.store.event('review',run_id,document_id=doc_id,version=number,attempt=version['attempt'],report=report.model_dump(),issues=issues)
            save(review=report.model_dump(),issues=issues,phase='planned' if issues else 'reviewed',
                 status='revision_needed' if issues else 'review_passed')
            return state
        def render(state):
            if self.renderer is not None:
                self.renderer(self.store,self.settings,current())
            return state
        def entry(state):
            phase=current()['phase']
            return 'planner' if phase=='new' else 'generator' if phase in ('planned','generating') else 'reviewer' if phase=='generated' else 'render'
        def after_review(state):
            return 'generator' if current()['issues'] else 'render'
        graph=StateGraph(GraphState)
        graph.add_node('planner',plan)
        graph.add_node('generator',generate)
        graph.add_node('reviewer',review)
        graph.add_node('render',render)
        graph.add_conditional_edges(START,entry)
        graph.add_edge('planner','generator')
        graph.add_edge('generator','reviewer')
        graph.add_conditional_edges('reviewer',after_review)
        graph.add_edge('render',END)
        try:
            graph.compile().invoke({'document_id':doc_id,'version':number},{'recursion_limit':max(25,self.settings.limits.attempts*3+5)})
        except Exception as error:
            version=current()
            issue=dict(criterion='execution',evidence=version['phase'],fix=sanitize(str(error)))
            status='budget_exhausted' if isinstance(error,BudgetError) else 'failed'
            save(status=status,issues=version['issues']+[issue])
            self.store.event('failure',run_id,document_id=doc_id,version=number,issue=issue)
