import copy
import json
from pathlib import Path

import pytest

from activity_helpers import fill_activity
from synthdoc.activity import plan_activity
from synthdoc.activity_content import activity_findings,selected_conversation_labels
from synthdoc.chat_presentation import chat_presentation
from synthdoc.contracts import Request
from synthdoc.fixtures import generate_identity
from test_ai_chatbot_roles import AssistantBackend,request_for,workflow_at
from test_message_counts import CountBackend


@pytest.mark.parametrize('persona',['Orin','Assistant'])
@pytest.mark.parametrize('name',['title','persona'])
@pytest.mark.parametrize('repair',[False,True])
def test_actual_ai_duplicate_labels_repair_or_quarantine_before_render(tmp_path,persona,name,repair):
    request=request_for(8,job_id='JOB_SELECTED').model_copy(update={'assistant_persona':Request(category='messaging',platform='ai_chatbot',prompt='A chat.',**({'assistant_persona':{'display_name':persona}} if persona=='Orin' else {})).assistant_persona})
    def mutate(content,payload):
        content['conversations'][0]['name']=content['title'] if name=='title' else persona
    backend=AssistantBackend(mutation=mutate,repair=repair);workflow,captured=workflow_at(tmp_path,backend,attempts=2)
    result=workflow.run(request,require_human_review=True)
    assert result['status']==('pending_human_review' if repair else 'quarantined'),result.get('error') or result['findings']
    assert len(captured)==int(repair) and len(backend.generations)==2
    assert len(result['content']['messages'])==8
    assert all(payload['activity_plan']==result['activity_plan'] for payload in backend.generations)
    assert any('duplicates the selected conversation' in f['evidence'] for f in result['corrections'][0]['findings'])
    reviews=[call for call in backend.calls if call['schema']=='QualityReport']
    assert len(reviews)==2 and all(call['payload']['activity_plan']==result['activity_plan'] for call in reviews)
    assert all(criterion['passed'] for criterion in result['evaluation']['criteria'])
    assert len(result['content']['conversations'])==result['activity_plan']['targets']['adjacent_conversations']
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))


@pytest.mark.parametrize('name',['Archive shelves','Folder organization notes'])
@pytest.mark.parametrize('persona',['Orin','Assistant'])
def test_actual_ai_distinct_neighbor_is_preserved(tmp_path,name,persona):
    request=request_for(8).model_copy(update={'assistant_persona':Request(category='messaging',platform='ai_chatbot',prompt='A chat.',**({'assistant_persona':{'display_name':persona}} if persona=='Orin' else {})).assistant_persona})
    backend=AssistantBackend(mutation=lambda content,payload:content['conversations'][0].update(name=name))
    workflow,captured=workflow_at(tmp_path,backend)
    result=workflow.run(request,require_human_review=True)
    assert result['status']=='pending_human_review' and len(captured)==1 and not result['findings']
    assert result['content']['conversations'][0]['name']==name
    assert len(backend.generations)==1 and len(result['content']['messages'])==8


@pytest.mark.parametrize('style',['dm','group','chat_title','channel','localized','channel_identity'])
def test_ordinary_selected_labels_agree_with_rendered_header(style):
    people=[generate_identity(i,seed=0,job_id='JOB_LABELS').model_dump() for i in range(1,4 if style=='group' else 3)]
    request=Request(category='messaging',platform='slack',prompt='A chat.',visual_parameters={'surface':'desktop_app'},chat_title='Reading circle' if style=='chat_title' else '')
    data=dict(title='Folder organization',messages=[dict(sender=people[0]['identity_id'],text='Bring a notebook.',timestamp='2026-11-25T18:00:00')],fields=[])
    display=copy.deepcopy(people)
    if style=='localized':
        data['display_names']=[dict(identity_id=people[0]['identity_id'],name='Luma Vey'),dict(identity_id=people[1]['identity_id'],name='Eren Solm')]
        for person,name in zip(display,['Luma Vey','Eren Solm']):person['name']=name
    if style in {'channel','channel_identity'}:data['fields']=[dict(label='Channel',value='reading-room' if style=='channel' else people[1]['identity_id'])]
    contacts=[person['name'] for person in display[1:]]
    payload=dict(data,identities=display,identity=display[0],chat_title=request.chat_title or ('Group chat' if len(contacts)>1 else contacts[0]))
    expected=chat_presentation(payload,'slack')['header']
    assert selected_conversation_labels(data,request,people)=={expected.casefold()}
    plan=plan_activity(request,'JOB_LABELS',1,0)
    data=fill_activity(data,{'activity_plan':plan})
    original=copy.deepcopy(data)
    data['conversations'][0]['name']=expected
    assert any('duplicates the selected conversation' in f['evidence'] for f in activity_findings(data,request,plan,people))
    original['conversations'][0]['name']=original['title']
    assert not activity_findings(original,request,plan,people)


class OrdinarySelectedBackend(CountBackend):
    def __init__(self,label,repair=False):
        super().__init__();self.label=label;self.repair=repair

    def invoke(self,spec,effort,schema,messages,output_tokens):
        result=super().invoke(spec,effort,schema,messages,output_tokens)
        if schema.__name__=='Content':
            payload=json.loads(messages[-1]['content'])
            if self.label=='channel':result.data['fields']=[dict(label='Channel',value='reading-room')]
            if not self.repair or len(self.generations)==1:
                name={'title':result.data['title'],'contact':payload['identities'][1]['name'],'channel':'#reading-room','chat_title':'Reading circle'}[self.label]
                result.data['conversations'][0]['name']=name
        return result


@pytest.mark.parametrize('label',['contact','channel','chat_title','title'])
@pytest.mark.parametrize('repair',[False,True])
def test_actual_ordinary_route_uses_header_not_topic(tmp_path,label,repair):
    backend=OrdinarySelectedBackend(label,repair);workflow,captured=workflow_at(tmp_path,backend,attempts=2)
    request=Request(category='messaging',platform='slack',prompt='Archive chat',target_words=24,chat_title='Reading circle' if label=='chat_title' else '',visual_parameters={'surface':'desktop_app'})
    result=workflow.run(request,require_human_review=True)
    expected=label=='title' or repair
    assert result['status']==('pending_human_review' if expected else 'quarantined'),result.get('error') or result['findings']
    assert len(captured)==int(expected) and len(result['content']['messages'])==8
    assert len(backend.generations)==(1 if label=='title' else 2)
    if label!='title':assert any('duplicates the selected conversation' in f['evidence'] for f in result['corrections'][0]['findings'])
    assert all(payload['activity_plan']==result['activity_plan'] for payload in backend.generations)


def test_legacy_without_activity_plan_is_not_revalidated():
    request=Request(category='messaging',platform='ai_chatbot',prompt='A chat.')
    assert not activity_findings(dict(title='Folder organization',messages=[]),request,None,[])
