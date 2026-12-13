from activity_helpers import fill_activity
import copy
import json
from pathlib import Path

import pytest

from helpers import FakeBackend,report
from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.personas import plan_turns
from synthdoc.routing import Result
from test_contracts import settings_data
from test_message_counts import people
from test_m1_message_counts import route_renderer


class AssistantBackend(FakeBackend):
    def __init__(self,mutation=None,repair=False):
        super().__init__()
        self.mutation=mutation
        self.repair=repair
        self.generations=[]
        self.systems=[]

    def invoke(self,spec,effort,schema,messages,output_tokens):
        payload=json.loads(messages[-1]['content'])
        self.systems.append((schema.__name__,messages[0]['content']))
        if schema.__name__=='Content':
            self.generations.append(payload)
            words='amber birch cedar fern iris juniper maple oak pine willow elm violet ash laurel rose olive sage flax clover spruce cypress hazel larch'.split()
            rows=[]
            for index,turn in enumerate(payload['turn_plan']['turns']):
                topic=words[(index//2)%len(words)]
                text=(f'How should I sort the {topic} folders on the reading room desk?' if index%2==0 else
                      f'Group the {topic} folders by topic first, then arrange each group alphabetically so later searches remain predictable.')
                rows.append(dict(sender=turn['identity_id'],text=text,timestamp=f'2026-11-25T18:{index:02d}:00'))
            content=fill_activity(dict(title='Folder organization',messages=rows),payload)
            if self.mutation and (not self.repair or len(self.generations)==1):
                self.mutation(content,payload)
            return Result(content,self.usage)
        return super().invoke(spec,effort,schema,messages,output_tokens)


def request_for(count=8,**updates):
    return Request(category='messaging',platform='ai_chatbot',prompt=f'Create an AI chatbot exchange with {count} messages.',
                   message_count={'minimum':count,'maximum':count},target_words=count*16,
                   assistant_persona={'display_name':'Orin','voice_guidance':'Patient explanations with a practical organizing step.'},
                   speaker_profiles={'speaker_1':{'punctuation_style':'polished','grammar_style':'standard','capitalization_style':'standard'}},**updates)


def workflow_at(tmp_path,backend,attempts=1):
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=attempts
    captured=[]
    def renderer(content,*args,**kwargs):
        captured.append(copy.deepcopy(content))
        return route_renderer(content,*args,**kwargs)
    return ArtifactWorkflow(settings,backend,renderer),captured


@pytest.mark.parametrize('count',[1,2,3,8,12,21])
def test_plan_is_user_first_alternating_exact_count_without_story_rotation(count):
    request=request_for(count,participants={'minimum':2,'maximum':2})
    identities=people()
    for story in (1,2,5):
        plan=plan_turns(request,identities,{identity['identity_id']:{'burst_tendency':'burst'} for identity in identities},story,selected_count=count)
        assert plan['bubble_count']==count and plan['required_bursts']==[]
        assert [turn['identity_id'] for turn in plan['turns']]==[identities[index%2]['identity_id'] for index in range(count)]
        assert [turn['role'] for turn in plan['turns']]==['user' if index%2==0 else 'assistant' for index in range(count)]
        assert all(turn['bubble_count']==1 for turn in plan['turns'])
        assert [role['display_name'] for role in plan['conversation_roles']]==['You','Orin']


@pytest.mark.parametrize('count',[1,3,8,12,21])
def test_actual_workflow_roles_persona_labels_and_confirmation(tmp_path,count):
    backend=AssistantBackend();workflow,captured=workflow_at(tmp_path,backend)
    result=workflow.run(request_for(count,participants={'minimum':2,'maximum':2}),require_human_review=True)
    if count>20:
        assert result['status']=='confirmation_required'
        assert not backend.calls and not backend.generations and not captured
        result=workflow.confirm_count(result['confirmation_id'],result['fingerprint'])
        if isinstance(result,list):result=result[0]
    assert result['status']=='pending_human_review',result.get('findings') or result.get('error')
    ids=[person['identity_id'] for person in result['identities']]
    assert len(ids)==2 and [m['sender'] for m in result['content']['messages']]==[ids[i%2] for i in range(count)]
    assert [m['sender'] for m in captured[0]['messages']]==['You' if i%2==0 else 'Orin' for i in range(count)]
    assert [p['name'] for p in captured[0]['identities']]==['You','Orin']
    assert result['personas'][ids[1]]['role']=='assistant'
    assert result['personas'][ids[1]]['guidance']==request_for(count).assistant_persona.voice_guidance
    assert result['personas'][ids[1]]['slang_frequency']=='none'
    reviewed=next(call['payload'] for call in backend.calls if call['schema']=='QualityReport')
    for payload in [backend.generations[0],reviewed]:
        assert payload['request']['assistant_persona']['display_name']=='Orin'
        assert payload['identities'][1]['name']=='Orin' and payload['identities'][1]['conversation_role']=='assistant'
        assert payload['turn_plan']['conversation_roles'][1]['identity_id']==ids[1]
        assert payload['turn_plan']['conversation_roles'][1]['role']=='assistant'
    for name in ('Content','QualityReport'):
        system=next(system for schema,system in backend.systems if schema==name)
        assert 'immediately preceding user message' in system and 'not the second Faker human name' in system
        assert 'voice_guidance' in system and 'actionable dosing' in system
    for index in range(1,count,2):
        user_topic=result['content']['messages'][index-1]['text'].split()[5]
        assert user_topic in result['content']['messages'][index]['text']
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))


def wrong_labels(content,payload):
    content['display_names']=[dict(identity_id=role['identity_id'],name='Changed') for role in payload['turn_plan']['conversation_roles']]


@pytest.mark.parametrize('mutation',[
    lambda content,payload:content['messages'][0].update(sender=payload['identities'][1]['identity_id']),
    lambda content,payload:content['messages'][1].update(sender=payload['identities'][0]['identity_id']),
    lambda content,payload:content['messages'][1].update(sender='PERSON_999999'),
    lambda content,payload:content['messages'][1].update(sender='Orin'),
    lambda content,payload:content['messages'][1].update(sender=payload['identities'][1]['name']),
    lambda content,payload:content['messages'].pop(),
    lambda content,payload:content['messages'].append(copy.deepcopy(content['messages'][-1])),
    wrong_labels,
])
def test_local_role_validation_cannot_be_overridden_by_passing_model_review(tmp_path,mutation):
    backend=AssistantBackend(mutation);workflow,captured=workflow_at(tmp_path,backend)
    result=workflow.run(request_for(),require_human_review=True)
    assert result['status']=='quarantined',result
    assert any(f['criterion'] in {'conversation_roles','message_count','conversation_labels'} for f in result['findings'])
    assert not captured
    reviewed=next(call['payload'] for call in backend.calls if call['schema']=='QualityReport')
    assert reviewed['deterministic_findings']


def test_repair_receives_role_findings_and_preserves_selected_plan(tmp_path):
    backend=AssistantBackend(lambda content,payload:content['messages'][0].update(sender=payload['identities'][1]['identity_id']),repair=True)
    workflow,captured=workflow_at(tmp_path,backend,attempts=2)
    result=workflow.run(request_for(3),require_human_review=True)
    assert result['status']=='pending_human_review',result.get('findings')
    assert len(backend.generations)==2 and len(captured)==1
    assert backend.generations[1]['turn_plan']==backend.generations[0]['turn_plan']
    assert any(f['criterion']=='conversation_roles' for f in backend.generations[1]['findings'])


def test_semantic_review_blocks_unresponsive_assistant(tmp_path):
    backend=AssistantBackend(lambda content,payload:content['messages'][1].update(text='The rain arrived yesterday and the empty street remained quiet outside.'))
    failed=report();failed['criteria'][1].update(passed=False,evidence='Reply ignores the folder-sorting question',issue='Answer the immediately preceding user question using the saved assistant voice')
    backend.responses['QualityReport'].append(failed)
    workflow,captured=workflow_at(tmp_path,backend)
    result=workflow.run(request_for(),require_human_review=True)
    assert result['status']=='quarantined' and not captured
    assert any(f['criterion']=='consistency' for f in result['findings'])


def test_assistant_cannot_share_user_display_label():
    with pytest.raises(ValueError,match='user role label'):
        Request(category='messaging',platform='ai_chatbot',prompt='AI exchange',assistant_persona={'display_name':'You'})


def test_omitted_count_and_persona_generate_eight_with_assistant_label(tmp_path):
    backend=AssistantBackend();workflow,captured=workflow_at(tmp_path,backend)
    request=Request(category='messaging',platform='ai_chatbot',prompt='Create an AI chatbot conversation.',target_words=128,
                    speaker_profiles={'speaker_1':{'punctuation_style':'polished','grammar_style':'standard','capitalization_style':'standard'}})
    result=workflow.run(request,require_human_review=True)
    assert result['status']=='pending_human_review',result.get('findings')
    assert len(result['content']['messages'])==result['turn_plan']['bubble_count']==8
    assert {message['sender'] for message in captured[0]['messages']}=={'You','Assistant'}
    assert result['turn_plan']['conversation_roles'][1]['voice_guidance']=='Clear, helpful responses.'


def test_correct_explicit_role_labels_reach_existing_presenter(tmp_path):
    from synthdoc.chat_presentation import chat_presentation
    def labels(content,payload):
        content['display_names']=[dict(identity_id=role['identity_id'],name=role['display_name']) for role in payload['turn_plan']['conversation_roles']]
    backend=AssistantBackend(labels);workflow,captured=workflow_at(tmp_path,backend)
    result=workflow.run(request_for(3),require_human_review=True)
    assert result['status']=='pending_human_review',result.get('findings')
    chat=chat_presentation(captured[0],'ai_chatbot')
    assert [message['sender'] for message in chat['messages']]==['You','Orin','You']
    assert chat['header']=='Orin'


def test_semantic_review_blocks_persona_drift(tmp_path):
    backend=AssistantBackend()
    failed=report();failed['criteria'][0].update(passed=False,evidence='Assistant does not use the requested practical explanation',issue='Use the saved assistant persona guidance and answer directly')
    backend.responses['QualityReport'].append(failed)
    workflow,captured=workflow_at(tmp_path,backend)
    result=workflow.run(request_for(),require_human_review=True)
    assert result['status']=='quarantined' and not captured
    assert any(f['criterion']=='request_compliance' and 'persona guidance' in f['fix'] for f in result['findings'])


@pytest.mark.parametrize('identities',[[],people()[:1],people()+[people()[0]]])
def test_role_plan_rejects_invalid_identity_pool(identities):
    from synthdoc.ai_chatbot import ai_roles
    with pytest.raises(ValueError,match='exactly two'):
        ai_roles(request_for(),identities)
    with pytest.raises(ValueError,match='exactly two'):
        plan_turns(request_for(),identities,{})
