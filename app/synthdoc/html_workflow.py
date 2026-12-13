import copy
import json
import os
import tempfile
import uuid
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END,START,StateGraph

from .html_lifecycle import HtmlLifecycle
from .contracts import parse_category_request
from .html_brief import html_brief
from .html_builder import HtmlBuilder,HtmlDraftError,validate_draft
from .html_rendering import prepare_html_draft,export_html_draft
from .html_evaluation import HtmlEvaluator,observe_html,source_unchanged,observations_unchanged,validate_evaluation
from .config import sanitize
from .phone_profiles import materialize_request_version
from .presentation_policy import realism_findings


class HtmlState(TypedDict,total=False):
    route: str
    job_id: str
    status: str
    brief: dict
    member_index: int
    member_count: int
    trace: list[str]
    draft: dict
    builder_audit: dict
    evaluation: dict
    evaluator_audit: dict
    observations: dict
    source_binding: str
    export_plan: list[dict]
    artifacts: list[dict]
    error: str
    directory: str
    source: dict
    avatar_cleanup: dict
    attempt: int
    attempt_directory: str
    attempts: list[dict]
    repair_feedback: list[dict]
    context: dict


class HtmlWorkflow(HtmlLifecycle):
    def __init__(self,settings,builder=None,evaluator=None,backend=None):
        self.settings=settings
        self.builder=builder if builder is not None else HtmlBuilder(settings,backend)
        self.evaluator=evaluator if evaluator is not None else HtmlEvaluator(settings,backend)
        graph=StateGraph(HtmlState)
        graph.add_node('html_brief',self._brief)
        graph.add_node('html_builder',self._build)
        graph.add_node('html_render',self._render)
        graph.add_node('html_eval',self._evaluate)
        graph.add_node('html_export_plan',self._export_plan)
        graph.add_conditional_edges(START,lambda s:{'draft_built':'html_render','draft_rendered':'html_eval','draft_reviewed':'html_export_plan','repair_required':'html_builder','pending_human_review':END,'quarantined':END}.get(s['status'],'html_brief'));graph.add_edge('html_brief','html_builder')
        graph.add_conditional_edges('html_builder',lambda s:'html_render' if s['status']=='draft_built' else 'html_builder' if s['status']=='repair_required' else END)
        graph.add_conditional_edges('html_render',lambda s:'html_eval' if s['status']=='draft_rendered' else 'html_builder' if s['status']=='repair_required' else END)
        graph.add_conditional_edges('html_eval',lambda s:'html_export_plan' if s['status']=='draft_reviewed' else 'html_builder' if s['status']=='repair_required' else END)
        graph.add_edge('html_export_plan',END)
        self.graph=graph.compile()

    def _checkpoint(self,state,update,finish=False):
        merged=dict(state,**update)
        if finish:
            record={key:copy.deepcopy(merged.get(key)) for key in ('attempt','status','draft','builder_audit','source_binding','source','observations','evaluation','evaluator_audit','repair_feedback','error','artifacts')}
            record['applied_fix']=(merged.get('draft') or {}).get('design',{}).get('rationale','')
            path=Path(merged['attempt_directory'])/'attempt.json';self._save(path,record)
            summary=dict(attempt=merged['attempt'],status=merged['status'],record_path=str(path),source_binding=merged['source_binding'],
                         source_sha256=(merged.get('source') or {}).get('sha256'),render_sha256=(merged.get('source') or {}).get('render_sha256'),
                         observations_sha256=(merged.get('observations') or {}).get('sha256'),findings=(merged.get('evaluation') or {}).get('findings',[]))
            update=dict(update,attempts=[*state.get('attempts',[]),summary]);merged.update(update)
        self._save(Path(merged['directory'])/'job.json',merged)
        return update

    def _brief(self,state):
        return self._checkpoint(state,dict(trace=[*state['trace'],'html_brief']))

    def _build(self,state):
        if state['attempt']>=self.settings.limits.attempts:return dict(status='quarantined',error='HTML attempt limit reached after interruption',artifacts=[])
        number=state['attempt']+1;directory=Path(state['directory'])/f'attempt-{number:03d}';directory.mkdir(mode=0o700)
        update=dict(trace=[*state['trace'],'html_builder'],attempt=number,attempt_directory=str(directory),source_binding=state['job_id']+f':source:{number}',source={},observations={},evaluation={},evaluator_audit={},builder_audit={},draft={},artifacts=[],error='')
        merged=dict(state,**update);self._checkpoint(state,update)
        brief=copy.deepcopy(state['brief'])
        if state.get('context'):brief['_html_context']=copy.deepcopy(state['context'])
        if state.get('repair_feedback'):
            brief['_html_repair']=dict(attempt=number,findings=copy.deepcopy(state['repair_feedback']),prior_draft=copy.deepcopy(state.get('draft')),prior_source_binding=state['source_binding'],prior_source_sha256=(state.get('source') or {}).get('sha256'))
        try:
            candidate=self.builder(brief)
        except HtmlDraftError as error:
            return dict(update,**self._failure(merged,error,merged['trace'],retry=True))
        except Exception as error:
            return self._checkpoint(state,dict(update,status='quarantined',error=sanitize(error)),finish=True)
        try:
            draft=validate_draft(candidate,state['brief']).model_dump()
            self._validate_context(draft,state.get('context') or {})
            return self._checkpoint(state,dict(update,draft=draft,builder_audit=copy.deepcopy(getattr(self.builder,'audit',{})),status='draft_built'))
        except Exception as error:
            return dict(update,**self._failure(merged,error,merged['trace'],retry=True))

    def _failure(self,state,error,trace,retry=False):
        finding=dict(criterion='safety',view='requested',target='body',evidence=sanitize(error),fix='Return complete invented content in the trusted layout. Remove fabrication cues, formulaic AI phrasing and em dashes from visible text while preserving the request.')
        status='repair_required' if retry and state['attempt']<self.settings.limits.attempts else 'quarantined'
        return self._checkpoint(state,dict(trace=trace,status=status,error=sanitize(error),evaluation={'passed':False,'findings':[finding],'source_sha256':(state.get('source') or {}).get('sha256')},repair_feedback=[finding],observations=state.get('observations',{}),artifacts=[]),finish=True)

    def _render(self,state):
        trace=[*state['trace'],'html_render']
        try:
            source=prepare_html_draft(state['brief'],state['draft'],state['attempt_directory'])
            return self._checkpoint(state,dict(trace=trace,source=source,status='draft_rendered'))
        except Exception as error:
            from .avatar_stage import AvatarCleanupPending
            if isinstance(error,AvatarCleanupPending):return self._checkpoint(state,dict(trace=trace,status='cleanup_pending',error=sanitize(error),avatar_cleanup={'lease_id':error.lease_id,'status':'pending'}),finish=True)
            return self._failure(state,error,trace,retry=True)

    def _evaluate(self,state):
        trace=[*state['trace'],'html_eval']
        try:
            try:observations=observe_html(state['brief'],state['source'],state['attempt_directory'])
            except Exception as error:return self._failure(state,error,trace,retry=True)
            observations_unchanged(observations,state['source'],state['attempt_directory'])
            self._checkpoint(state,dict(trace=trace,observations=observations))
            if isinstance(self.evaluator,HtmlEvaluator):
                result=self.evaluator(copy.deepcopy(state['brief']),copy.deepcopy(state['draft']),copy.deepcopy(state['source']),copy.deepcopy(observations))
            else:result=self.evaluator(copy.deepcopy(state['brief']),copy.deepcopy(state['draft']))
            report=validate_evaluation(result,observations)
            visible=state['draft'].get('article') or state['draft'].get('content') or {}
            for finding in realism_findings(visible,state['brief']['language'],state['brief']['prompt']):
                report['findings'].append(dict(criterion='content',view='requested',target='body',evidence=finding['evidence'],fix=finding['fix']))
            if report['findings']:report['passed']=False
            source_unchanged(state['source'],state['attempt_directory'])
            observations_unchanged(observations,state['source'],state['attempt_directory'])
            report.update(source_sha256=state['source']['sha256'],render_sha256=state['source']['render_sha256'],observations_sha256=observations['sha256'])
            update=dict(trace=trace,evaluation=report,observations=observations,evaluator_audit=copy.deepcopy(getattr(self.evaluator,'audit',{})),repair_feedback=report['findings'],error='')
            if report['passed']:return self._checkpoint(state,dict(update,status='draft_reviewed'))
            status='repair_required' if state['attempt']<self.settings.limits.attempts else 'quarantined'
            return self._checkpoint(state,dict(update,status=status,error='HTML Eval retained unresolved findings'),finish=True)
        except Exception as error:
            latest=json.loads((Path(state['directory'])/'job.json').read_text())
            return self._failure(latest,error,trace)

    def _export_plan(self,state):
        trace=[*state['trace'],'html_export_plan']
        try:
            source_unchanged(state['source'],state['attempt_directory'])
            observations_unchanged(state['observations'],state['source'],state['attempt_directory'])
            artifacts=export_html_draft(state['brief'],state['source'],state['attempt_directory'],state['source_binding'],self.settings.limits.max_captures)
            update=self._checkpoint(state,dict(trace=trace,artifacts=artifacts,status='pending_human_review',export_plan=[dict(format=item['format'],source_binding=state['source_binding'],status='pending_human_review',sha256=item['sha256']) for item in artifacts]),finish=True)
            self._seal(Path(state['directory'])/'job.json')
            return update
        except Exception as error:return self._failure(state,error,trace)

    def _run_graph(self,request,member_index=1,context=None,graph_id=None):
        request=parse_category_request(materialize_request_version(request) if isinstance(request,dict) else request)
        self.settings.check_request(request);brief=html_brief(request).model_dump()
        if type(member_index) is not int or not 1<=member_index<=request.quantity:raise ValueError('Invalid HTML batch member index')
        root=Path(self.settings.data_dir).absolute()/'html_jobs'
        if any(p.is_symlink() for p in (root,*root.parents)):raise ValueError('HTML job paths cannot be symlinks')
        root.mkdir(parents=True,exist_ok=True)
        job_id=graph_id or 'HTML_'+uuid.uuid4().hex[:16].upper();directory=root/job_id;directory.mkdir(mode=0o700,exist_ok=True)
        state=dict(route='html',directory=str(directory),job_id=job_id,status='brief_saved',brief=brief,member_index=member_index,member_count=request.quantity,
                   trace=[],source_binding=job_id+':source:1',export_plan=[dict(format=f,source_binding=job_id+':source:1',status='not_exported') for f in request.output_formats],artifacts=[],attempt=0,attempts=[],repair_feedback=[],context=context or {})
        path=directory/'job.json'
        if path.exists():
            saved=json.loads(path.read_text())
            if saved['brief']!=brief or saved.get('context')!=(context or {}):raise ValueError('Interrupted HTML source belongs to another request')
            state=saved
            if state['status']=='pending_human_review':
                self._check_seal(path);return dict(state,record_path=str(path))
            if state['status']=='cleanup_pending':
                from .avatar_stage import cleanup_lease
                cleanup_lease(Path(state['attempt_directory'])/'.avatar-work',state['avatar_cleanup']['lease_id'])
                state=dict(state,status='repair_required',avatar_cleanup={'status':'complete'})
        self._save(path,state)
        try:result=dict(self.graph.invoke(state,config={'recursion_limit':self.settings.limits.attempts*5+10}))
        except Exception as error:result=dict(json.loads(path.read_text()),status='quarantined',error=sanitize(error),artifacts=[])
        self._save(path,result)
        return dict(result,record_path=str(path))

    def _save(self,path,value):
        raw=json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False).encode();temporary=None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.record-',delete=False) as stream:
                temporary=Path(stream.name);stream.write(raw);stream.flush();os.fsync(stream.fileno())
            os.replace(temporary,path)
        finally:
            if temporary is not None:temporary.unlink(missing_ok=True)
