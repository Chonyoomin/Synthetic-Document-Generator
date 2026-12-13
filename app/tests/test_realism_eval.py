from helpers import FakeBackend
from html_eval_helpers import evaluation
from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.engine import Engine
from synthdoc.html_workflow import HtmlWorkflow
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.presentation_policy import realism_findings
from test_contracts import settings_data
from test_html_builder import draft,request
from test_new_workflow import fixture_renderer


def test_realism_findings_target_visible_cues_and_leave_in_world_language():
    content={'title':'Town notes','paragraphs':['This report is synthetic. It is worth noting—neighbors gathered.']}
    findings=realism_findings(content)
    assert {part for item in findings for part in ('origin cue','formulaic AI phrasing','em dash') if part in item['fix'] or part in item['evidence']}=={'origin cue','formulaic AI phrasing','em dash'}
    assert all(item['criterion']=='realism' and item['evidence'] and item['fix'] for item in findings)
    assert realism_findings({'paragraphs':['This is a sample of blood collected at noon.']})==[]
    assert any('invented district' in item['evidence'] for item in realism_findings({'paragraphs':['The room opened in an invented district.']}))
    assert realism_findings({'paragraphs':['The sign read “Open—later”.']},request_text='Quote “Open—later” exactly.')==[]


def test_realism_findings_reject_555_contact_numbers():
    findings=realism_findings({'fields':[{'label':'Phone','value':'(212) 555-0147'}]})
    assert any('555 phone exchange' in item['evidence'] for item in findings)
    assert realism_findings({'fields':[{'label':'Phone','value':'(212) 555-0147'}]},request_text='Use “(212) 555-0147”')[0]['criterion']=='realism'
    assert realism_findings({'fields':[{'label':'Phone','value':'(212) 930-0837'}]})==[]
    assert realism_findings({'paragraphs':['The lab code was 555-0147.']})==[]


def test_pdf_reviewer_repairs_555_contact_number(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path));backend=FakeBackend()
    backend.responses['Content'].append(dict(title='Contact sheet',paragraphs=['Call (212) 555-0147 for details.']))
    engine=Engine(settings,backend,renderer=False)
    try:
        result=engine.execute(engine.submit(Request(topic='Contact sheet',target_words=8)))
        assert result['documents'][0]['status']=='review_passed'
        generations=[call for call in backend.calls if call['schema']=='Content']
        assert len(generations)==2
        assert any('555 phone exchange' in item['evidence'] for item in generations[1]['payload']['issues'])
    finally:engine.store.close()


def test_pdf_reviewer_sends_realism_finding_back_to_generator(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path));backend=FakeBackend()
    backend.responses['Content'].append(dict(title='Town notes',paragraphs=['It is worth noting—neighbors gathered.']))
    engine=Engine(settings,backend,renderer=False)
    try:
        result=engine.execute(engine.submit(Request(topic='Town notes',target_words=5)))
        assert result['documents'][0]['status']=='review_passed'
        generations=[call for call in backend.calls if call['schema']=='Content']
        assert len(generations)==2
        assert any(item['criterion']=='realism' for item in generations[1]['payload']['issues'])
    finally:engine.store.close()


def test_artifact_reviewer_runs_for_every_request_and_repairs_style(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path));settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    backend.responses['Content'].append(dict(title='Town notes',paragraphs=['It is worth noting—neighbors gathered.']))
    result=ArtifactWorkflow(settings,backend,fixture_renderer).run(Request(topic='Town notes',target_words=5))
    assert result['status']=='approved' and result['attempts']==2
    generations=[call for call in backend.calls if call['schema']=='Content']
    assert any(item['criterion']=='realism' for item in generations[1]['payload']['findings'])
    assert [call['schema'] for call in backend.calls].count('QualityReport')==2


def test_attempt_limit_retains_unresolved_realism_finding(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=1
    backend=FakeBackend();backend.responses['Content'].append(dict(title='Town notes',paragraphs=['It is worth noting—neighbors gathered.']))
    result=ArtifactWorkflow(settings,backend,fixture_renderer).run(Request(topic='Town notes',target_words=5))
    assert result['status']=='quarantined' and result['artifacts']==[]
    assert any(item['criterion']=='realism' and 'em dash' in item['evidence'] for item in result['findings'])


def test_html_eval_rewrites_formulaic_prose_before_export(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path));first=draft();second=draft()
    first['article']['paragraphs'][0]='It is worth noting—neighbors gathered at the reading room.'
    backend=FakeBackend();backend.responses['HtmlDraft'].extend([first,second]);backend.responses['HtmlEvaluation'].extend([evaluation(),evaluation()])
    result=HtmlWorkflow(settings,backend=backend).run(request(formats=['html']))
    assert result['status']=='pending_human_review',result.get('error')
    assert [row['status'] for row in result['attempts']]==['repair_required','pending_human_review']
    repair=[call for call in backend.calls if call['schema']=='HtmlDraft'][1]['payload']['repair']
    assert any(item['criterion']=='content' and 'em dash' in item['evidence'] for item in repair['findings'])


def test_html_origin_cue_is_repaired_before_render(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path));first=draft();second=draft()
    first['article']['paragraphs'][0]='This article is synthetic.'
    backend=FakeBackend();backend.responses['HtmlDraft'].extend([first,second]);backend.responses['HtmlEvaluation'].append(evaluation())
    result=HtmlWorkflow(settings,backend=backend).run(request(formats=['html']))
    assert result['status']=='pending_human_review',result.get('error')
    assert [row['status'] for row in result['attempts']]==['repair_required','pending_human_review']
    repair=[call for call in backend.calls if call['schema']=='HtmlDraft'][1]['payload']['repair']
    assert 'origin cue' in repair['findings'][0]['evidence']
