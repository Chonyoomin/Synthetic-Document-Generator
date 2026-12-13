import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from synthdoc.codex_backend import CodexBackend, reported_usage, restore_maps, strict_schema
from synthdoc.config import ModelSpec
from synthdoc.contracts import Content, Plan
from synthdoc.routing import ModelBackend


@pytest.fixture
def spec():
    return ModelSpec(model='codex:gpt-6-sol',efforts=['low','medium','high'],output_tokens=4096)


def completed():
    return json.dumps({'type':'turn.completed','usage':{'input_tokens':40,'output_tokens':20,'cached_input_tokens':10}})


def test_schema_preserves_field_names_and_makes_nested_objects_strict():
    schema=strict_schema(Content.model_json_schema())
    assert 'title' in schema['properties']
    assert 'minLength' not in schema['properties']['title']
    assert 'minProperties' not in schema['$defs']['ForumQuestionAnswers']['properties']['answer_credentials']
    assert 'maxProperties' not in schema['$defs']['ForumQuestionAnswers']['properties']['answer_credentials']
    assert schema['$defs']['ForumQuestionAnswers']['properties']['answer_credentials']['type']=='array'
    assert restore_maps({'forum':{'qa':{'answer_credentials':[{'key':'answer_1','value':'Archivist'}]}}})['forum']['qa']['answer_credentials']=={'answer_1':'Archivist'}
    assert sorted(schema['required'])==sorted(schema['properties'])
    plan=strict_schema(Plan.model_json_schema())
    for value in plan['$defs'].values():
        if value.get('type')=='object':
            assert value['additionalProperties'] is False
            assert value['required']==list(value['properties'])


def test_cli_uses_isolated_stdin_json_schema_model_effort_and_usage(spec,monkeypatch):
    monkeypatch.setattr('shutil.which',lambda name:'/installed/codex')
    captured={}
    def run(command,**kwargs):
        captured.update(command=command,**kwargs)
        output=Path(command[command.index('--output-last-message')+1])
        output.write_text(json.dumps(dict(title='A model-written story',paragraphs=['Complete narrative.'],refusal='')))
        schema=Path(command[command.index('--output-schema')+1])
        assert 'title' in json.loads(schema.read_text())['properties']
        return SimpleNamespace(returncode=0,stdout=completed(),stderr='')
    monkeypatch.setattr(subprocess,'run',run)
    result=CodexBackend().invoke(spec,'medium',Content,[{'role':'user','content':'Fictional request $(do not execute)'}],2048)
    assert result.data['title']=='A model-written story'
    assert result.usage['total_tokens']==60
    assert result.usage['cached_input_tokens']==10
    assert 'model_reasoning_effort="medium"' in captured['command']
    assert captured['command'][captured['command'].index('--model')+1]=='gpt-6-sol'
    assert captured['command'][captured['command'].index('--sandbox')+1]=='read-only'
    assert '--ignore-user-config' in captured['command']
    assert captured['command'][-1]=='-'
    assert '$(do not execute)' in captured['input']
    assert 'shell' not in captured
    assert captured['timeout']==180
    assert result.metadata['output_limit_enforced'] is False
    assert not Path(captured['cwd']).exists()


def test_missing_cli_never_becomes_a_fixture(spec,monkeypatch):
    monkeypatch.setattr('shutil.which',lambda name:None)
    with pytest.raises(ValueError,match='was not found'):
        CodexBackend().invoke(spec,None,Content,[],100)


def test_failed_login_retains_reported_usage_and_redacts_keys(spec,monkeypatch):
    monkeypatch.setattr('shutil.which',lambda name:'/codex')
    monkeypatch.setattr(subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=1,stdout=completed(),stderr='Authentication failed sk-hidden-secret-value'))
    result=CodexBackend().invoke(spec,None,Content,[],100)
    assert result.data is None
    assert 'Authentication failed' in result.error
    assert 'sk-hidden-secret-value' not in result.error
    assert result.usage['total_tokens']==60


def test_timeout_is_bounded_and_usage_is_unknown(spec,monkeypatch):
    monkeypatch.setattr('shutil.which',lambda name:'/codex')
    def run(command,**kwargs):
        raise subprocess.TimeoutExpired(command,5,output='partial output')
    monkeypatch.setattr(subprocess,'run',run)
    result=CodexBackend(timeout=5).invoke(spec,None,Content,[],100)
    assert 'timed out' in result.error
    assert result.usage is None


@pytest.mark.parametrize('body,error',[(None,'no final'),('not json','invalid JSON'),('x'*2000,'byte guard')])
def test_invalid_or_missing_output_is_not_accepted(spec,monkeypatch,body,error):
    monkeypatch.setattr('shutil.which',lambda name:'/codex')
    def run(command,**kwargs):
        if body is not None:
            Path(command[command.index('--output-last-message')+1]).write_text(body)
        return SimpleNamespace(returncode=0,stdout=completed(),stderr='')
    monkeypatch.setattr(subprocess,'run',run)
    result=CodexBackend().invoke(spec,None,Content,[],100)
    assert error in result.error
    assert result.data is None


def test_unknown_usage_stays_unknown():
    assert reported_usage([]) is None
    assert reported_usage([{'type':'turn.completed','usage':{'input_tokens':4}}]) is None
    assert reported_usage([{'type':'turn.completed','usage':{'input_tokens':4,'output_tokens':2,'cached_input_tokens':None}}]) is None


def test_dispatcher_routes_codex_and_preserves_explicit_api_backends(spec,monkeypatch):
    calls=[]
    monkeypatch.setattr(CodexBackend,'invoke',lambda *args:calls.append('codex'))
    monkeypatch.setattr('synthdoc.routing.LangChainBackend.invoke',lambda *args:calls.append('api'))
    backend=ModelBackend()
    backend.invoke(spec,'low',Content,[],100)
    api=spec.model_copy(update={'model':'openai:configured-model'})
    backend.invoke(api,'low',Content,[],100)
    assert calls==['codex','api']
    assert backend.backend_name(spec)=='codex-cli'
