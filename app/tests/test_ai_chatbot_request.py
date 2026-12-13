import json
from pathlib import Path

import pytest

from helpers import FakeBackend
from synthdoc.ai_chatbot import ai_chatbot_intent
from synthdoc.config import Settings,load_request
from synthdoc.contracts import AssistantPersona,Request,parse_category_request
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.phone_profiles import materialize_request_version
from synthdoc.rendering import TemplateRegistry
from test_contracts import settings_data


def ai_request(**updates):
    return dict(category='messaging',platform='ai_chatbot',prompt='Create an AI chatbot conversation.',**updates)


def test_structured_route_defaults_roundtrip_and_typed_persona(tmp_path):
    value=ai_request()
    path=tmp_path/'request.json';path.write_text(json.dumps(value))
    request=load_request(path)
    assert isinstance(request.assistant_persona,AssistantPersona)
    assert request.assistant_persona.model_dump()=={'display_name':'Assistant','voice_guidance':'Clear, helpful responses.'}
    assert request.platform==request.artifact_type=='ai_chatbot'
    assert request.visual_parameters.surface=='desktop_app'
    assert (request.visual_parameters.width,request.visual_parameters.height)==(1440,900)
    assert request.output_formats==['png'] and request.request_version==1
    assert request.message_count.model_dump()=={'minimum':8,'maximum':8}
    assert parse_category_request(request.model_dump())==request
    assert Request.model_validate(value).model_dump()==request.model_dump()
    assert materialize_request_version(value)['request_version']==1
    spec=TemplateRegistry().resolve('messaging','ai_chatbot','desktop_app')
    assert spec.template_id=='desktop_app__messaging__ai_chatbot' and spec.supported_formats==('png','html')


@pytest.mark.parametrize('count',[1,8,12,21,100])
def test_exact_counts_and_optional_persona_are_preserved(count):
    request=parse_category_request(ai_request(message_count={'minimum':count,'maximum':count},assistant_persona={'display_name':'Orin','voice_guidance':'Patient explanations with concise examples.'}))
    assert request.message_count.minimum==request.message_count.maximum==count
    assert request.assistant_persona.display_name=='Orin'
    assert request.assistant_persona.voice_guidance=='Patient explanations with concise examples.'


@pytest.mark.parametrize('update',[
    {'visual_parameters':{'surface':'mobile'}},{'visual_parameters':{'surface':'desktop_web'}},
    {'output_formats':['pdf']},{'output_formats':['png','pdf']},
    {'participants':{'minimum':1,'maximum':1}},{'participants':{'minimum':2,'maximum':3}},
    {'participants':{'minimum':3,'maximum':3}},
    {'assistant_persona':{'display_name':' '}},{'assistant_persona':{'voice_guidance':' '}},
    {'assistant_persona':{'display_name':'Orin','unknown':'extra'}},
    {'speaker_styles':{'speaker_2':'Abrupt responses.'}},
    {'speaker_profiles':{'responder_1':{'vocabulary_register':'precise'}}},
    {'artifact_type':'discord'},{'request_version':2},
])
def test_invalid_route_or_persona_fails_before_workflow_calls(tmp_path,update):
    backend=FakeBackend();rendered=[]
    workflow=ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)),backend,lambda *a,**k:rendered.append(a))
    with pytest.raises(ValueError):
        workflow.run(ai_request(**update))
    assert not backend.calls and not rendered
    assert not list(Path(workflow.settings.data_dir).rglob('ART_*.json'))


@pytest.mark.parametrize('phrase',['Create an AI chatbot conversation.','Create a conversation with an AI assistant.','Create an AI assistant exchange.','Create an AI chatbot conversation about a reading room.'])
def test_intent_first_default_route_corrects_generic_extraction(tmp_path,phrase):
    backend=FakeBackend();backend.responses['IntentSlots'].append({'category':'messaging'})
    plan=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(phrase)
    assert [call['schema'] for call in backend.calls]==['IntentSlots']
    assert plan['route']=='artifact'
    request=plan['request']
    assert request['platform']=='ai_chatbot' and request['visual_parameters']['surface']=='desktop_app'
    assert request['output_formats']==['png'] and request['message_count']=={'minimum':8,'maximum':8}
    assert request['assistant_persona']==AssistantPersona().model_dump()


def test_prompted_explicit_persona_and_count_match_structured(tmp_path):
    backend=FakeBackend();persona={'display_name':'Orin','voice_guidance':'Patient, concise explanations.'}
    backend.responses['IntentSlots'].append(dict(category='messaging',platform='ai_chatbot',assistant_persona=persona))
    prompt='Create an AI chatbot exchange with 12 messages. Name the assistant Orin with patient, concise explanations.'
    planned=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    structured=parse_category_request(ai_request(assistant_persona=persona,message_count={'minimum':12,'maximum':12},participants={'minimum':2,'maximum':2}))
    assert planned['request']['assistant_persona']==structured.assistant_persona.model_dump()
    assert planned['request']['message_count']==structured.message_count.model_dump()
    assert planned['request']['platform']==structured.platform


@pytest.mark.parametrize('prompt',[
    'Create an iMessage conversation about an AI chatbot.',
    'Write a story containing "create an AI chatbot conversation".',
    "Do not create an AI chatbot exchange; create a Discord conversation.",
])
def test_ai_topic_quoted_or_negated_prose_does_not_select_route(prompt):
    assert not ai_chatbot_intent(prompt)


@pytest.mark.parametrize('entry',['structured','prompt','batch'])
def test_existing_durable_above_twenty_gate_runs_before_generation(tmp_path,entry):
    settings=Settings.model_validate(settings_data(tmp_path));backend=FakeBackend();rendered=[]
    workflow=ArtifactWorkflow(settings,backend,lambda *a,**k:rendered.append(a))
    request=ai_request(message_count={'minimum':21,'maximum':21})
    if entry=='prompt':
        backend.responses['IntentSlots'].append({'category':'messaging','platform':'ai_chatbot'})
        request=IntentAgent(settings,backend).plan('Create an AI chatbot exchange with 21 messages.')['request']
        assert [call['schema'] for call in backend.calls]==['IntentSlots']
        backend.calls.clear()
    result=workflow.run_batch(request)[0] if entry=='batch' else workflow.run(request)
    assert result['status']=='confirmation_required' and result['selected_counts']==[21]
    assert not backend.calls and not rendered
    assert result['artifacts']==[] and not list(Path(settings.accepted_dir).rglob('*.png'))
    restarted=ArtifactWorkflow(settings,FakeBackend(),lambda *a,**k:None)
    assert restarted.count_status(result['confirmation_id'])['fingerprint']==result['fingerprint']
    assert restarted.cancel_count(result['confirmation_id'])['status']=='canceled'


@pytest.mark.parametrize('platform',['imessage','discord','telegram','whatsapp','messenger'])
def test_ordinary_messaging_keeps_mobile_and_no_assistant_field(platform):
    request=parse_category_request(dict(category='messaging',platform=platform,prompt='Reading room conversation'))
    assert request.visual_parameters.surface=='mobile'
    assert request.assistant_persona is None and 'assistant_persona' not in request.model_dump()
    assert request.message_count.model_dump()=={'minimum':8,'maximum':8}
    with pytest.raises(ValueError,match='assistant_persona'):
        parse_category_request(dict(category='messaging',platform=platform,prompt='Conversation',assistant_persona={'display_name':'Orin'}))


@pytest.mark.parametrize('updates',[
    {'visual_parameters':{'surface':'mobile'}},
    {'visual_parameters':{'surface':'desktop_web'}},
    {'output_formats':['pdf']},
    {'participants':{'minimum':3,'maximum':3}},
    {'assistant_persona':{'display_name':'Orin'},'speaker_styles':{'speaker_2':'Different voice'}},
])
def test_intent_rejects_unsupported_or_conflicting_extraction_before_planning(tmp_path,updates):
    backend=FakeBackend()
    backend.responses['IntentSlots'].extend([dict(category='messaging',platform='ai_chatbot',**updates)]*2)
    with pytest.raises(ValueError,match='validated'):
        IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan('Create an AI chatbot conversation.')
    assert all(call['schema']=='IntentSlots' for call in backend.calls)


def test_assistant_conflict_and_user_style_are_separate():
    with pytest.raises(ValueError,match='Conflicting assistant'):
        parse_category_request(ai_request(speaker_profiles={'speaker_2':{'vocabulary_register':'precise'}}))
    request=parse_category_request(ai_request(speaker_styles={'speaker_1':'Concise questions'},participants={'minimum':2,'maximum':2}))
    assert request.speaker_styles['speaker_1']=='Concise questions'
