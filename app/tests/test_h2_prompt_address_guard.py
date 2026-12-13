from pathlib import Path

import pytest

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.intent_agent import IntentAgent, explicit_web_address_inputs
from test_contracts import settings_data


BASE='notes.atrium.org/articles/reading-room-plans'
UNSAFE=[
    BASE+'?download=1',BASE+'#section','https://'+BASE,
    'notes.atrium.org:8443/articles/reading-room-plans',
    'notes.atrium.org.evil/articles/reading-room-plans',
    'notes.atrium.org/articles/../reading-room-plans',
    'notes.atrium.org/articles/%2e%2e/reading-room-plans',
    '//'+BASE,BASE+' ?download=1',BASE+'#',
]


@pytest.mark.parametrize('lead',['Use this exact address: ', 'with the browser address ', 'The browser address must be '])
@pytest.mark.parametrize('address',UNSAFE)
@pytest.mark.parametrize('extracted',[{},dict(site_host='notes.atrium.org',page_path='/articles/reading-room-plans')])
def test_complete_unsafe_explicit_address_rejected_even_with_missing_or_safe_model_fields(tmp_path,address,extracted,lead):
    backend=FakeBackend()
    backend.responses['IntentSlots'].extend([dict(category='webpage',platform='article',site_name='Atrium Notes',**extracted)]*2)
    prompt='Create a desktop article titled Reading Room Plans for Atrium Notes. '+lead+address
    with pytest.raises(ValueError):
        IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    assert backend.calls==[]


@pytest.mark.parametrize('instruction',[
    'Use this exact address: "'+BASE+'?download=1"',
    'Show the browser URL '+BASE+'#section',
    'Set host to notes.atrium.org.evil',
    'page_path=/articles/../outside',
    'Create a webpage at https://'+BASE,
    'Use the path "/articles/reading-room-plans\n#section"',
])
def test_explicit_instruction_forms_preserve_unsafe_components(instruction):
    with pytest.raises(ValueError):
        explicit_web_address_inputs(instruction,webpage_scope=True)


@pytest.mark.parametrize('lead',['Use this exact address: ', 'with the browser address ', 'The browser address must be '])
@pytest.mark.parametrize('extracted',[{},dict(site_host='notes.atrium.org'),dict(page_path='/articles/reading-room-plans')])
def test_safe_complete_address_cannot_be_partially_extracted_or_omitted(tmp_path,extracted,lead):
    backend=FakeBackend()
    backend.responses['IntentSlots'].extend([dict(category='webpage',platform='article',**extracted)]*2)
    with pytest.raises(ValueError,match='omitted or changed'):
        IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(lead+BASE)
    assert [call['schema'] for call in backend.calls]==['IntentSlots','IntentSlots']


@pytest.mark.parametrize('prompt',[
    'Create a webpage about a meeting at noon.',
    'Create a webpage explaining what is meant by URL',
    'Create a webpage about a reading circle at the community room.',
    'Create a webpage with a postal address: 14 Fern Lane.',
    'Create a webpage with an email address: curator@example.com.',
    'Write a document discussing the literal string https://outside.invalid/query?x=1.',
    'Write a document discussing the URL https://outside.invalid/query?x=1.',
    'Include a literal URL https://outside.invalid/query?x=1 in the body.',
])
def test_unrelated_location_postal_address_and_body_prose_are_not_browser_metadata(prompt):
    assert explicit_web_address_inputs(prompt)=={}


def test_valid_explicit_host_path_and_punctuation_preserve_exact_metadata(tmp_path):
    assert explicit_web_address_inputs('Use this exact address: '+BASE+'.',webpage_scope=True)==dict(site_host='notes.atrium.org',page_path='/articles/reading-room-plans')
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='webpage',platform='article',site_name='Atrium Notes',
                                                  site_host='notes.atrium.org',page_path='/articles/reading-room-plans'))
    prompt='Create a desktop article for Atrium Notes. Host: notes.atrium.org. Path: /articles/reading-room-plans.'
    planned=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    assert planned['request']['site_host']=='notes.atrium.org'
    assert planned['request']['page_path']=='/articles/reading-room-plans'


@pytest.mark.parametrize('lead',['Use this exact address: ', 'with the browser address ', 'The browser address must be '])
def test_generate_prompt_query_rejected_before_workflow_construction_or_render(tmp_path,monkeypatch,capsys,lead):
    import synthdoc.__main__ as cli
    import synthdoc.intent_agent as intent
    import synthdoc.new_workflow as workflow
    import synthdoc.rendering as rendering
    settings=Settings.model_validate(settings_data(tmp_path))
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='webpage',platform='article',site_name='Atrium Notes',
                                                  site_host='notes.atrium.org',page_path='/articles/reading-room-plans'))
    agent=IntentAgent(settings,backend)
    called=[]
    def forbidden(*args,**kwargs):
        called.append(True)
        raise AssertionError('Unsafe explicit address reached generation or rendering')
    monkeypatch.setattr(cli,'load_settings',lambda path:settings)
    monkeypatch.setattr(intent,'IntentAgent',lambda settings:agent)
    monkeypatch.setattr(workflow,'ArtifactWorkflow',forbidden)
    monkeypatch.setattr(rendering,'_browser_render',forbidden)
    prompt='Create a desktop article titled Reading Room Plans for Atrium Notes. '+lead+BASE+'?download=1'
    assert cli.main(['generate','--prompt',prompt])==2
    assert not called and not backend.calls
    assert not list(Path(settings.data_dir).rglob('*.png'))
    assert not list(Path(settings.accepted_dir).rglob('*.png'))
    assert 'error' in capsys.readouterr().err


@pytest.mark.parametrize('lead',['with the browser address ', 'The browser address must be ', 'URL is ', 'The website URL should be '])
def test_modifier_and_declarative_addresses_preserve_valid_structured_parity(tmp_path,lead):
    from synthdoc.contracts import Request
    backend=FakeBackend()
    fields=dict(category='webpage',platform='article',site_name='Atrium Notes',site_host='notes.atrium.org',page_path='/articles/reading-room-plans')
    backend.responses['IntentSlots'].append(fields)
    prompt='Create a desktop article for Atrium Notes. '+lead+BASE
    planned=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)['request']
    structured=Request(prompt=prompt,**fields)
    assert {key:planned[key] for key in fields}=={key:getattr(structured,key) for key in fields}


DOCUMENT_PROSE=[
    'Create a PDF letter. Recipient address: 14 Fern Lane.',
    'Create a PDF letter. Use this exact address: 14 Fern Lane.',
    'Write a PDF document discussing the literal URL: https://outside.invalid/query?x=1.',
    'Create a PDF guide about garden paths. Explain the path: turn left at the fern.',
]


@pytest.mark.parametrize('prompt',DOCUMENT_PROSE)
def test_document_prose_reaches_intent_and_pdf_generation(tmp_path,monkeypatch,capsys,prompt):
    import json
    import synthdoc.__main__ as cli
    import synthdoc.intent_agent as intent
    import synthdoc.new_workflow as workflow
    settings=Settings.model_validate(settings_data(tmp_path))
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='document',output_formats=['pdf']))
    agent=IntentAgent(settings,backend)
    calls=[]
    class PDFEngine:
        def __init__(self,settings):
            from types import SimpleNamespace
            self.store=SimpleNamespace(close=lambda:None)
            calls.append('engine')
        def submit(self,request):
            assert request.category=='document' and request.prompt==prompt
            assert request.site_host is None and request.page_path is None
            calls.append('submit')
            return 'RUN_PROSE'
        def execute(self,run_id):
            assert run_id=='RUN_PROSE'
            calls.append('execute')
            return dict(run=dict(status='generation_complete'))
    def forbidden(*args,**kwargs):
        raise AssertionError('Document prose selected the screenshot workflow')
    monkeypatch.setattr(cli,'load_settings',lambda path:settings)
    monkeypatch.setattr(intent,'IntentAgent',lambda settings:agent)
    monkeypatch.setattr(cli,'Engine',PDFEngine)
    monkeypatch.setattr(workflow,'ArtifactWorkflow',forbidden)
    assert explicit_web_address_inputs(prompt)=={}
    if 'exact address' not in prompt:
        assert explicit_web_address_inputs(prompt,webpage_scope=True)=={}
    assert cli.main(['generate','--prompt',prompt])==0
    result=json.loads(capsys.readouterr().out)
    assert result['intent']['route']=='pdf'
    assert result['status']=='pending_human_review'
    assert [call['schema'] for call in backend.calls]==['IntentSlots']
    assert calls==['engine','submit','execute']


@pytest.mark.parametrize('extracted',[{},dict(site_host='notes.atrium.org',page_path='/articles/reading-room-plans')])
def test_unqualified_address_label_is_validated_after_webpage_intent(tmp_path,extracted):
    backend=FakeBackend()
    backend.responses['IntentSlots'].extend([dict(category='webpage',platform='article',**extracted)]*2)
    prompt='Create a desktop article. URL: '+BASE+'?download=1'
    assert explicit_web_address_inputs(prompt)=={}
    with pytest.raises(ValueError,match='unsafe'):
        IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    assert [call['schema'] for call in backend.calls]==['IntentSlots','IntentSlots']
