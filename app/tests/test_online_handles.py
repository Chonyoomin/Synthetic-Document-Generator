import copy

import pytest

from synthdoc.contracts import Request, SyntheticIdentity
from synthdoc.fixtures import generate_identity
from synthdoc.online_handles import assign_online_handles, model_handle_content, online_handles_enabled


def pool(count=4):
    return [generate_identity(index,seed=17,job_id='JOB_HANDLES').model_dump() for index in range(1,count+1)]


def request(**updates):
    return Request(topic='Archive plans',category='social_media',platform='reddit',output_formats=['png'],**updates)


def test_canonical_assignment_preserves_email_username_and_replays_group():
    people=pool()
    original=copy.deepcopy(people)
    first=assign_online_handles(people,request(),17,'JOB_FIRST')
    assert people==original
    assert first==assign_online_handles(people,request(),17,'JOB_FIRST')
    assert [person['handle'] for person in first]!=[person['handle'] for person in assign_online_handles(people,request(),17,'JOB_OTHER')]
    for saved,prior in zip(first,people,strict=True):
        assert saved['email']==prior['email'] and saved['username']==prior['username']
        assert SyntheticIdentity.model_validate(saved).model_dump()==saved
    grouped=request(identity_group='shared-readers',reuse_identities=True)
    assert assign_online_handles(people,grouped,1,'JOB_FIRST')==assign_online_handles(people,grouped,2,'JOB_OTHER')


def test_explicit_handle_precedes_saved_and_generated_without_changing_formal_fields():
    people=assign_online_handles(pool(),request(),17,'JOB_FIRST')
    changed=assign_online_handles(people,request(identity_handles={'author':'u/QuietMoss7','speaker_2':'@paperfern'}),17,'JOB_FIRST')
    assert changed[0]['handle']=='quietmoss7' and changed[1]['handle']=='paperfern'
    assert changed[2:]==people[2:]
    assert changed[0]['email']==people[0]['email']
    assert assign_online_handles(changed,request(),8,'OTHER',preserve_legacy=True)==changed


@pytest.mark.parametrize('overrides',[
    {'author':'mosslight','speaker_1':'paperfern'},
    {'author':'mosslight','speaker_2':'MOSSLIGHT'},
    {'missing_identity':'mosslight'},
])
def test_conflicting_duplicate_or_unknown_explicit_targets_fail(overrides):
    with pytest.raises(ValueError,match='Conflicting|Duplicate|identify|handle key'):
        assign_online_handles(pool(),request(identity_handles=overrides),17,'JOB_FIRST')


def test_legacy_identity_and_request_serialization_preserve_absent_fields():
    people=pool()
    assert all('handle' not in person for person in people)
    assert 'identity_handles' not in request().model_dump()
    assert assign_online_handles(people,request(),17,'JOB_FIRST',preserve_legacy=True)==people
    assert not online_handles_enabled(Request(topic='Archive plans',category='messaging',platform='imessage',output_formats=['png']))
    assert not online_handles_enabled(Request(topic='Archive plans',category='email',platform='gmail'))


def test_model_handles_resolve_to_identity_and_reject_unknown_new_webpage_author():
    people=assign_online_handles(pool(),request(),17,'JOB_FIRST')
    content={'messages':[dict(sender=people[0]['identity_id'],handle='made_up_model_account')],
             'social':dict(author=people[0]['identity_id'],handle='different_model_account')}
    resolved=model_handle_content(content,people)
    assert resolved['messages'][0]['handle']==resolved['social']['handle']==people[0]['handle']
    assert content['social']['handle']=='different_model_account'
    with pytest.raises(ValueError,match='supplied identity'):
        model_handle_content({'webpage':{'author':'PERSON_999999'}},people)
    legacy=pool()
    assert model_handle_content(content,legacy)==content


def test_model_handles_resolve_invented_display_names():
    people=assign_online_handles(pool(3),request(),17,'JOB_FIRST')
    names=['Neris Vallen','Aven Merrow','Dara Quenn']
    content={'display_names':[{'identity_id':person['identity_id'],'name':name}
                              for person,name in zip(people,names,strict=True)],
             'forum':{'author':names[0]},
             'messages':[{'sender':names[1]},{'sender':names[2]}]}
    resolved=model_handle_content(content,people,'quora')
    assert resolved['forum']['author']==people[0]['identity_id']
    assert [item['sender'] for item in resolved['messages']]==[people[1]['identity_id'],people[2]['identity_id']]


def test_presenters_preserve_canonical_reply_mapping_and_imessage_names():
    from synthdoc.chat_presentation import chat_presentation
    from synthdoc.social_presentation import social_presentation
    people=assign_online_handles(pool(),request(),17,'JOB_FIRST')
    source=dict(identity=people[0],identities=people,title='Reading plans',social=dict(author=people[0]['identity_id']),
                messages=[dict(message_id='first',sender=people[0]['identity_id'],text='The room is ready.',timestamp='2026-11-25T12:00:00'),
                          dict(message_id='second',parent_id='first',sender=people[1]['identity_id'],text='I will bring notes.',timestamp='2026-11-25T12:01:00')])
    shown=social_presentation(source,'reddit')
    assert shown['handle']==shown['messages'][0]['handle']==shown['messages'][1]['parent_handle']=='@'+people[0]['handle']
    assert shown['messages'][1]['identity_id']==people[1]['identity_id']
    chat=chat_presentation(source,'imessage')
    assert all(not item['handle'] for item in chat['messages'])
    assert chat['messages'][0]['sender']==people[0]['name']
    assert people[0]['handle'] not in chat['header']
    discord=chat_presentation(source,'discord')
    assert discord['messages'][0]['handle']=='@'+people[0]['handle']
    source['messages'][0]['handle']='wrongaccount'
    with pytest.raises(ValueError,match='Conflicting explicit'):
        social_presentation(source,'reddit')


def test_connected_workflow_and_revision_keep_handles_and_ignore_model_accounts(tmp_path):
    from pathlib import Path
    from synthdoc.config import Settings
    from synthdoc.new_workflow import ArtifactWorkflow
    from helpers import FakeBackend
    from test_contracts import settings_data
    from test_new_workflow import fixture_renderer
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    job='JOB_HANDLE_SERIES'
    ids=[generate_identity(index,job_id=job).identity_id for index in (1,2)]
    for index in range(4):
        backend.responses['Content'].append(dict(title='Reading plans',paragraphs=[],messages=[
            dict(sender=ids[0],handle='model_wrong_first',timestamp=f'2026-11-25T12:{index*2:02d}:00+00:00',text=f'Please bring notes {index}'),
            dict(sender=ids[1],handle='model_wrong_second',timestamp=f'2026-11-25T12:{index*2+1:02d}:00+00:00',text=f'I have paper {index}')]))
    workflow=ArtifactWorkflow(settings,backend,fixture_renderer)
    requested=Request(job_id=job,category='messaging',platform='discord',prompt='Three connected images of the same conversation',quantity=3,
                      target_words=8,participants={'minimum':2,'maximum':2},message_count={'minimum':2,'maximum':2},
                      identity_handles={'author':'@quietmoss7'},output_formats=['png'])
    results=workflow.run_batch(requested,require_human_review=True)
    assert len(results)==3 and all(item['status']=='pending_human_review' for item in results)
    for result in results:
        assert result['identities']==results[0]['identities']
        mapping={person['identity_id']:person['handle'] for person in result['identities']}
        assert mapping[ids[0]]=='quietmoss7'
        assert all(message['handle']==mapping[message['sender']] for message in result['content']['messages'])
    original=results[0]
    ground_truth=Path(original['ground_truth_path']).read_bytes()
    original_pixels=Path(original['artifacts'][0]['path']).read_bytes()
    revised=workflow.revise_artifact(job,original['artifact_id'],'Keep the participants and change the tone')
    assert revised['status']=='pending_human_review',revised.get('error')
    assert revised['identities']==original['identities']
    assert Path(original['ground_truth_path']).read_bytes()==ground_truth
    assert Path(original['artifacts'][0]['path']).read_bytes()==original_pixels
    payloads=[call['payload'] for call in backend.calls if call['schema']=='Content']
    assert all(payload['identities'][0]['handle']=='quietmoss7' for payload in payloads)


def test_webpage_discussion_handles_and_unknown_author_legacy_boundary():
    from synthdoc.webpage_presentation import webpage_presentation
    from webpage_helpers import webpage_content
    legacy=webpage_content()
    old=webpage_presentation(legacy)
    assert old['author_handle']=='' and all(message['handle']=='' for message in old['messages'])
    source=copy.deepcopy(legacy)
    source['identities']=assign_online_handles(source['identities'],request(identity_handles={'author':'@quietmoss7'}),17,'JOB_WEB')
    shown=webpage_presentation(source)
    assert shown['author_handle']==shown['messages'][0]['handle']==shown['messages'][1]['parent_handle']=='@quietmoss7'
    assert shown['author']==source['identities'][0]['name']
    source['messages'][0]['handle']='@quietmoss7'
    assert webpage_presentation(source)['messages'][0]['handle']=='@quietmoss7'
    source['messages'][1]['handle']='@quietmoss7'
    with pytest.raises(ValueError,match='Conflicting explicit'):
        webpage_presentation(source)
    source['messages'][1]['handle']=''
    source['webpage']['author']='PERSON_999999'
    with pytest.raises(ValueError,match='supplied identity'):
        webpage_presentation(source)
    legacy['webpage']['author']='PERSON_999999'
    assert webpage_presentation(legacy)['author'].startswith('Contributor ')
