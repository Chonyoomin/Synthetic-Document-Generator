import copy
import hashlib
import json
from pathlib import Path

import pytest

from helpers import FakeBackend
from html_eval_helpers import evaluation
from synthdoc.config import Settings
from synthdoc.html_evaluation import CRITERIA,HtmlEvaluation,HtmlEvaluator
from synthdoc.html_workflow import HtmlWorkflow
from test_contracts import settings_data
from test_html_builder import draft,request


def backend_with(drafts,reports):
    backend=FakeBackend()
    backend.responses['HtmlDraft'].extend(drafts);backend.responses['HtmlEvaluation'].extend(reports)
    return backend


def assert_bound(result):
    for summary in result['attempts']:
        record=json.loads(Path(summary['record_path']).read_text())
        source=record['source'];observations=record['observations']
        assert hashlib.sha256(Path(source['path']).read_bytes()).hexdigest()==summary['source_sha256']
        assert hashlib.sha256(Path(observations['path']).read_bytes()).hexdigest()==summary['observations_sha256']
        assert record['evaluation']['source_sha256']==source['sha256']
        for view in observations['views']:
            assert view['source_sha256']==source['sha256'] and view['network_requests']==0
            assert hashlib.sha256(Path(view['screenshot']['path']).read_bytes()).hexdigest()==view['screenshot']['sha256']


@pytest.mark.parametrize('profile',['broadcast','network','world','journal','neutral'])
def test_real_eval_reads_exact_source_chromium_and_all_criteria(tmp_path,profile):
    settings=Settings.model_validate(settings_data(tmp_path));backend=backend_with([draft(profile)],[evaluation()])
    result=HtmlWorkflow(settings,backend=backend).run(request(profile))
    assert result['status']=='pending_human_review',result.get('error')
    assert [call['schema'] for call in backend.calls]==['HtmlDraft','HtmlEvaluation']
    call=backend.calls[1];payload=call['payload'];source=result['source']
    assert call['model']==settings.models[settings.profiles['balanced'].reviewer.normal.model].model
    assert payload['html_brief']==result['brief'] and payload['draft']==result['draft']
    assert payload['final_html']==Path(source['path']).read_text()
    assert {view['name'] for view in payload['chromium']['views']}=={'requested','narrow'}
    assert payload['source_sha256']==source['sha256']
    assert {row['criterion'] for row in result['evaluation']['assessments']}==set(CRITERIA)
    assert_bound(result)
    assert not Path(settings.accepted_dir).exists()


@pytest.mark.parametrize('criterion',['request_compliance','density'])
def test_evidence_drives_bounded_repair_and_preserves_prior_sources(tmp_path,criterion):
    before=draft();after=copy.deepcopy(before)
    after['article']['paragraphs'][0]='The reading room will open each evening after the lending desk closes.'
    after['design']['rationale']='Put the requested evening timetable in the opening paragraph and keep the editorial composition.'
    failed=evaluation(False);failed['findings'][0]['criterion']=criterion
    if criterion=='density':
        for row in before['article']['related']:
            row.update(title='Explore what comes next',summary='Discover new possibilities and fresh perspectives in the community.')
        failed['findings'][0].update(evidence='All three related-story modules repeat Explore what comes next and an identical generic summary, creating an implausible repetitive card wall.',fix='Replace the repeated generic modules with three distinct relevant invented story titles and summaries.')
        after['design']['rationale']='Replace repeated generic related-story modules with distinct relevant invented stories.'
    backend=backend_with([before,after],[failed,evaluation()]);settings=Settings.model_validate(settings_data(tmp_path))
    result=HtmlWorkflow(settings,backend=backend).run(request(formats=['png','html']))
    assert result['status']=='pending_human_review',result.get('error')
    assert [row['status'] for row in result['attempts']]==['repair_required','pending_human_review']
    assert result['attempts'][0]['source_sha256']!=result['attempts'][1]['source_sha256']
    repair=backend.calls[2]['payload']['repair']
    assert repair['findings']==failed['findings'] and repair['prior_draft']['article']==before['article']
    assert repair['prior_source_sha256']==result['attempts'][0]['source_sha256']
    assert [item['format'] for item in result['artifacts']]==['png','html']
    assert not (Path(result['directory'])/'attempt-001'/'drafts').exists()
    assert_bound(result)


def test_persistent_failure_stops_at_limit_with_all_findings(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=2
    backend=backend_with([draft(),draft()],[evaluation(False),evaluation(False)])
    result=HtmlWorkflow(settings,backend=backend).run(request())
    assert result['status']=='quarantined' and result['artifacts']==[] and result['attempt']==2
    assert len(backend.calls)==4 and len(result['attempts'])==2
    assert all(row['findings']==evaluation(False)['findings'] for row in result['attempts'])
    assert not list(Path(result['directory']).rglob('drafts')) and not Path(settings.accepted_dir).exists()
    assert_bound(result)


@pytest.mark.parametrize('report',[
    dict(passed=True,findings=[]),
    dict(evaluation(),passed=True,findings=evaluation(False)['findings']),
    dict(evaluation(False),findings=[dict(evaluation(False)['findings'][0],target='#nonexistent')]),
])
def test_malformed_or_ungrounded_eval_quarantines(tmp_path,report):
    backend=backend_with([draft()],[report]);result=HtmlWorkflow(Settings.model_validate(settings_data(tmp_path)),backend=backend).run(request())
    expected=3 if report.get('findings') and report['findings'][0].get('target')=='#nonexistent' else 2
    assert result['status']=='quarantined' and result['artifacts']==[] and len(backend.calls)==expected
    assert not list(Path(result['directory']).rglob('drafts'))


def test_ungrounded_finding_gets_one_evaluator_retry(tmp_path):
    invalid=dict(evaluation(False),findings=[dict(evaluation(False)['findings'][0],target='#nonexistent')])
    backend=backend_with([draft()],[invalid,evaluation()])
    result=HtmlWorkflow(Settings.model_validate(settings_data(tmp_path)),backend=backend).run(request())
    assert result['status']=='pending_human_review',result.get('error')
    calls=[call for call in backend.calls if call['schema']=='HtmlEvaluation']
    assert len(calls)==2 and calls[0]['payload']['allowed_finding_targets']['requested']


@pytest.mark.parametrize('css',["body{color:transparent!important;-webkit-text-fill-color:transparent!important}","body{width:3000px!important}","body{display:none!important}"])
def test_browser_failure_cannot_be_overridden_by_model_pass(tmp_path,monkeypatch,css):
    import synthdoc.html_workflow as module
    prepare=module.prepare_html_draft
    def corrupt(*args):
        source=prepare(*args);path=Path(source['path']);raw=path.read_text().replace('</style>',css+'</style>')
        path.write_text(raw);source['sha256']=hashlib.sha256(path.read_bytes()).hexdigest();return source
    monkeypatch.setattr(module,'prepare_html_draft',corrupt)
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=1
    backend=backend_with([draft()],[evaluation()]);result=HtmlWorkflow(settings,backend=backend).run(request())
    assert result['status']=='quarantined' and result['artifacts']==[]
    assert [call['schema'] for call in backend.calls]==['HtmlDraft']
    assert result['evaluation']['findings'] and not list(Path(result['directory']).rglob('drafts'))


@pytest.mark.parametrize('mutation',['external','origin','screenshot'])
def test_final_source_and_observation_integrity_precedes_export(tmp_path,monkeypatch,mutation):
    import synthdoc.html_workflow as module
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=1
    prepare=module.prepare_html_draft
    if mutation!='screenshot':
        def corrupt(*args):
            source=prepare(*args);path=Path(source['path'])
            raw=path.read_text().replace('</body>',('<script src="https://outside.invalid/a"></script>' if mutation=='external' else '<p>This article is synthetic.</p>')+'</body>')
            path.write_text(raw);source['sha256']=hashlib.sha256(path.read_bytes()).hexdigest();return source
        monkeypatch.setattr(module,'prepare_html_draft',corrupt)
    def verdict(brief,value):
        if mutation=='screenshot':next(Path(settings.data_dir).rglob('observations/requested.png')).write_bytes(b'changed')
        return evaluation()
    result=HtmlWorkflow(settings,builder=lambda brief:draft(),evaluator=verdict).run(request())
    assert result['status']=='quarantined' and result['artifacts']==[]
    assert not list(Path(result['directory']).rglob('drafts'))


def test_default_evaluator_uses_langchain_codex_runnable(tmp_path,monkeypatch):
    from synthdoc.codex_backend import CodexBackend
    from synthdoc.routing import Result
    data=settings_data(tmp_path)
    for model in data['models'].values():model['model']='codex:configured-local'
    calls=[]
    def invoke(self,call):calls.append(call);return Result(evaluation(),dict(total_tokens=50))
    monkeypatch.setattr(CodexBackend,'_invoke',invoke)
    result=HtmlWorkflow(Settings.model_validate(data),builder=lambda brief:draft()).run(request())
    assert result['status']=='pending_human_review',result.get('error')
    assert len(calls)==1 and calls[0]['schema'] is HtmlEvaluation
    assert 'final_html' in json.loads(calls[0]['messages'][-1]['content'])


def test_deterministic_visibility_failure_repairs_before_eval(tmp_path,monkeypatch):
    import synthdoc.html_workflow as module
    prepare=module.prepare_html_draft;calls=[]
    def first_failure(*args):
        source=prepare(*args);calls.append(source['sha256'])
        if len(calls)==1:
            path=Path(source['path']);path.write_text(path.read_text().replace('</style>','body{display:none!important}</style>'))
            source['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
        return source
    monkeypatch.setattr(module,'prepare_html_draft',first_failure)
    backend=backend_with([draft(),draft()],[evaluation()]);settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=2
    result=HtmlWorkflow(settings,backend=backend).run(request())
    assert result['status']=='pending_human_review',result.get('error')
    assert [call['schema'] for call in backend.calls]==['HtmlDraft','HtmlDraft','HtmlEvaluation']
    assert result['attempts'][0]['findings'][0]['criterion']=='safety'
    assert backend.calls[1]['payload']['repair']['prior_source_sha256']==result['attempts'][0]['source_sha256']
    assert len(result['attempts'])==2 and not (Path(result['directory'])/'attempt-001'/'drafts').exists()
