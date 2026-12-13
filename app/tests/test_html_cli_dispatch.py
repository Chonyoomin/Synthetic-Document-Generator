import json
from types import SimpleNamespace

import synthdoc.__main__ as cli
import synthdoc.html_workflow as html_module
import synthdoc.intent_agent as intent_module
import synthdoc.new_workflow as artifact_module
from synthdoc.contracts import Request


def request():
    return Request.model_validate(dict(category='webpage',platform='article',prompt='An invented reading-room report',output_formats=['html']))


def settings():
    return SimpleNamespace(check_request=lambda value:None,require_codex_only=lambda:None)


def result(capsys):
    captured=capsys.readouterr()
    return json.loads(captured.out or captured.err)


def test_prompt_html_invokes_intent_before_dedicated_workflow_and_surfaces_confirmation(capsys,monkeypatch):
    events=[]
    selected=request()

    class Intent:
        def __init__(self,configured):
            pass

        def plan(self,prompt):
            events.append('intent')
            return dict(route='html',request_fields=selected.model_dump())

    class Html:
        def __init__(self,configured):
            pass

        def run_batch(self,chosen,**options):
            events.append('html')
            assert chosen.output_formats==['html']
            return dict(status='confirmation_required',confirmation_id='COUNT_HTML',fingerprint='b'*64)

    monkeypatch.setattr(cli,'load_settings',lambda path:settings())
    monkeypatch.setattr(intent_module,'IntentAgent',Intent)
    monkeypatch.setattr(html_module,'HtmlWorkflow',Html)
    monkeypatch.setattr(artifact_module,'ArtifactWorkflow',lambda *args:(_ for _ in ()).throw(AssertionError('conversation graph called')))
    assert cli.main(['generate','--prompt','Create an invented HTML article with 21 chat messages'])==0
    output=result(capsys)
    assert events==['intent','html']
    assert output['status']=='confirmation_required' and output['route']=='html'
    assert output['actions']['confirm']=='synthdoc confirm-count COUNT_HTML --fingerprint '+('b'*64)
    assert 'generation' not in output and output['intent']['route']=='html'


def test_structured_html_and_generate_v2_preserve_explicit_route_and_seed(capsys,monkeypatch):
    calls=[]
    selected=request()

    class Html:
        def __init__(self,configured):
            pass

        def run_batch(self,chosen,**options):
            calls.append((chosen,options))
            return [dict(route='html',job_id='HTML_JOB',artifact_id='ART_000001',status='pending_human_review')]

    monkeypatch.setattr(cli,'load_settings',lambda path:settings())
    monkeypatch.setattr(cli,'load_request',lambda path,**options:selected)
    monkeypatch.setattr(html_module,'HtmlWorkflow',Html)
    monkeypatch.setattr(artifact_module,'ArtifactWorkflow',lambda *args:(_ for _ in ()).throw(AssertionError('conversation graph called')))
    assert cli.main(['generate','--request','invented.yaml'])==0
    first=result(capsys)
    assert first['route']=='html' and first['status']=='pending_human_review'
    assert first['documents'][0]['job_id']=='HTML_JOB'
    assert cli.main(['generate-v2','--request','invented.yaml','--seed','17'])==0
    second=result(capsys)
    assert second['route']=='html' and second['status']=='pending_human_review'
    assert calls==[(selected,{}),(selected,dict(seed=17))]


def test_structured_html_confirmation_is_top_level(capsys,monkeypatch):
    selected=request()

    class Html:
        def __init__(self,configured):
            pass

        def run_batch(self,chosen,**options):
            assert chosen is selected
            return [dict(status='confirmation_required',confirmation_id='COUNT_STRUCTURED',fingerprint='d'*64)]

    monkeypatch.setattr(cli,'load_settings',lambda path:settings())
    monkeypatch.setattr(cli,'load_request',lambda path,**options:selected)
    monkeypatch.setattr(html_module,'HtmlWorkflow',Html)
    assert cli.main(['generate','--request','invented.yaml'])==0
    output=result(capsys)
    assert output['status']=='confirmation_required' and output['route']=='html'
    assert output['actions']['confirm']=='synthdoc confirm-count COUNT_STRUCTURED --fingerprint '+('d'*64)
    assert 'documents' not in output


def test_html_plan_only_stops_after_intent(capsys,monkeypatch):
    seen=[]

    class Intent:
        def __init__(self,configured):
            pass

        def plan(self,prompt):
            seen.append('intent')
            return dict(route='html',request_fields=request().model_dump(),html_brief=dict(design_reference='neutral'))

    monkeypatch.setattr(cli,'load_settings',lambda path:settings())
    monkeypatch.setattr(intent_module,'IntentAgent',Intent)
    monkeypatch.setattr(html_module,'HtmlWorkflow',lambda *args:(_ for _ in ()).throw(AssertionError('HTML generation called')))
    assert cli.main(['orchestrate','--plan-only','--prompt','Create HTML'])==0
    assert result(capsys)['status']=='planned'
    assert seen==['intent']


def test_html_inspect_resume_and_revision_route_to_saved_job(capsys,monkeypatch):
    calls=[]

    class Html:
        def __init__(self,configured):
            pass

        def inspect(self,job_id,artifact_id):
            calls.append(('inspect',job_id,artifact_id))
            return dict(route='html',status='pending_human_review',job_id=job_id,artifact_id=artifact_id)

        def resume(self,job_id):
            calls.append(('resume',job_id))
            return dict(status='confirmation_required',confirmation_id='COUNT_HTML',fingerprint='c'*64)

        def owns(self,job_id,artifact_id):
            calls.append(('owns',job_id,artifact_id))
            return job_id=='HTML_JOB'

        def revise_artifact(self,job_id,artifact_id,feedback,title=None):
            calls.append(('revise',job_id,artifact_id,feedback,title))
            return dict(route='html',status='pending_human_review',job_id=job_id,artifact_id='ART_000002')

    monkeypatch.setattr(cli,'load_settings',lambda path:settings())
    monkeypatch.setattr(html_module,'HtmlWorkflow',Html)
    monkeypatch.setattr(artifact_module,'ArtifactWorkflow',lambda *args:(_ for _ in ()).throw(AssertionError('conversation graph called')))
    assert cli.main(['inspect-html','HTML_JOB','ART_000001'])==0
    assert result(capsys)['status']=='pending_human_review'
    assert cli.main(['resume-html','HTML_JOB'])==0
    resumed=result(capsys)
    assert resumed['route']=='html' and resumed['actions']['status']=='synthdoc count-status COUNT_HTML'
    assert cli.main(['revise-artifact','HTML_JOB','ART_000001','--feedback','Clarify the ending','--title','New heading'])==0
    assert result(capsys)['artifact_id']=='ART_000002'
    assert cli.main(['revise-artifact','HTML_JOB','ART_000001','--feedback','Clarify','--speaker-style','sender=casual'])==2
    assert 'speaker overrides' in result(capsys)['error']
    assert calls==[('inspect','HTML_JOB','ART_000001'),('resume','HTML_JOB'),
                   ('owns','HTML_JOB','ART_000001'),('revise','HTML_JOB','ART_000001','Clarify the ending','New heading'),
                   ('owns','HTML_JOB','ART_000001')]


def test_non_html_artifact_revision_keeps_existing_workflow(capsys,monkeypatch):
    calls=[]

    class Html:
        def __init__(self,configured):
            pass

        def owns(self,job_id,artifact_id):
            calls.append('html_lookup')
            return False

    class Artifact:
        def __init__(self,configured):
            pass

        def revise_artifact(self,job_id,artifact_id,feedback,**options):
            calls.append(('artifact',job_id,artifact_id,feedback,options['voice_guidance']))
            return dict(status='pending_human_review',artifact_id='ART_000002')

    monkeypatch.setattr(cli,'load_settings',lambda path:settings())
    monkeypatch.setattr(html_module,'HtmlWorkflow',Html)
    monkeypatch.setattr(artifact_module,'ArtifactWorkflow',Artifact)
    assert cli.main(['revise-artifact','JOB_OTHER','ART_000001','--feedback','Reword','--voice-guidance','plain'])==0
    assert result(capsys)['artifact_id']=='ART_000002'
    assert calls==['html_lookup',('artifact','JOB_OTHER','ART_000001','Reword','plain')]


def test_dataset_cli_reports_pending_html_after_confirmation_priority(capsys,monkeypatch):
    import synthdoc.dataset as dataset_module

    values=[dict(pending_artifacts=2,quarantined_artifacts=0,pending_confirmations=[],canceled_confirmations=[]),
            dict(pending_artifacts=2,quarantined_artifacts=1,pending_confirmations=[],canceled_confirmations=[]),
            dict(pending_artifacts=2,quarantined_artifacts=0,pending_confirmations=[dict(status='confirmation_required')],canceled_confirmations=[]),
            dict(pending_artifacts=2,quarantined_artifacts=0,pending_confirmations=[],canceled_confirmations=[dict(status='canceled')])]
    monkeypatch.setattr(cli,'load_settings',lambda path:settings())
    monkeypatch.setattr(cli,'read_yaml',lambda path:dict(requests=[]))
    monkeypatch.setattr(dataset_module,'run_dataset',lambda plan,configured:values.pop(0))
    for expected,exit_code in [('pending_human_review',0),('quarantined',1),('confirmation_required',0),('canceled',0)]:
        assert cli.main(['dataset-v2','--plan','invented.yaml'])==exit_code
        assert result(capsys)['status']==expected
