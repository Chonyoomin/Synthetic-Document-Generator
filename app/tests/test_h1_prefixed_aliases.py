from pathlib import Path

import pytest

from helpers import FakeBackend
from synthdoc.avatar_stage import avatar_plan
from synthdoc.chat_presentation import chat_presentation
from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.fixtures import generate_identity
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.online_handles import assign_online_handles, identity_aliases
from synthdoc.social_presentation import social_presentation
from test_contracts import settings_data


def identities(platform):
    request=Request(category='social_media',platform='reddit',prompt='Archive plans',identity_handles={'author':'quietmoss7','speaker_2':'paperfern'})
    return assign_online_handles([generate_identity(index,job_id='JOB_ALIAS').model_dump() for index in (1,2)],request,5,'JOB_ALIAS')


@pytest.mark.parametrize('platform,prefix',[('reddit','@'),('reddit','u/'),('discord','@')])
def test_shared_prefixed_aliases_preserve_names_outgoing_parent_and_avatar(platform,prefix):
    people=identities(platform)
    first,second=people
    source=dict(identity=first,identities=people,title='Archive plans',social={'author':prefix+first['handle']},messages=[
        dict(message_id='first',sender=prefix+first['handle'],text='Please bring the notes.',timestamp='2026-11-25T12:00:00'),
        dict(message_id='second',parent_id='first',sender=first['identity_id'],text='The door opens soon.',timestamp='2026-11-25T12:01:00'),
        dict(message_id='third',parent_id='first',sender=prefix+second['handle'],text='I have the paper.',timestamp='2026-11-25T12:02:00')])
    chat=chat_presentation(source,platform)
    assert [message['sender'] for message in chat['messages']]==[first['name'],first['name'],second['name']]
    assert [message['outgoing'] for message in chat['messages']]==[True,True,False]
    assert len(chat['participants'])==2 and chat['header']==second['name']
    social=social_presentation(source,platform)
    assert social['identity_id']==first['identity_id']
    assert social['messages'][2]['parent_handle']=='@'+first['handle']
    category='messaging' if platform=='discord' else 'social_media'
    plan=avatar_plan(source,category,platform)
    first_placement='message:first' if platform=='discord' else 'post'
    assert plan['assets'][plan['placements'][first_placement]]['identity_id']==first['identity_id']
    if platform=='discord':
        assert 'message:second' not in plan['placements']
    else:
        assert plan['placements']['post']==plan['placements']['message:first']==plan['placements']['message:second']
    assert plan['assets'][plan['placements']['message:third']]['identity_id']==second['identity_id']


@pytest.mark.parametrize('platform,prefix',[('reddit','@'),('reddit','u/'),('discord','@')])
def test_real_avatar_phone_workflow_normalizes_prefixed_people_before_participant_review(tmp_path,platform,prefix):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    social=platform=='reddit'
    messages=[dict(message_id='first',sender=prefix+'quietmoss7',text='Please bring the notes.',timestamp='2026-11-25T12:00:00'),
              dict(message_id='second',parent_id='first',sender='quietmoss7',text='The door opens soon.',timestamp='2026-11-25T12:01:00'),
              dict(message_id='third',parent_id='first',sender=prefix+'paperfern',text='I have the paper.',timestamp='2026-11-25T12:02:00')]
    backend.responses['Content'].append(dict(title='Archive plans',paragraphs=[],messages=messages,
                                           **({'social':{'author':prefix+'quietmoss7'}} if social else {})))
    request=Request(request_version=2,category='social_media' if social else 'messaging',platform=platform,
                    prompt='Archive plans',target_words=12,output_formats=['png'],participants={'minimum':2,'maximum':2},
                    message_count={'minimum':3,'maximum':3},identity_handles={'author':'quietmoss7','speaker_2':'paperfern'},
                    visual_parameters={'profile_pictures':True})
    result=ArtifactWorkflow(settings,backend).run(request,require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
    first,second=result['identities']
    assert [message['sender'] for message in result['content']['messages']]==[first['identity_id'],first['identity_id'],second['identity_id']]
    if social:
        assert result['content']['social']['author']==first['identity_id']
    manifest=result['capture_manifest']['manifest']
    assert manifest['avatars']['enabled']
    by_place={place:asset['identity_id'] for asset in manifest['avatars']['assets'] for place in asset['placements']}
    assert by_place['message:first']==first['identity_id'] and by_place['message:third']==second['identity_id']
    assert result['generation_audit']['avatar_cleanup']=='complete'
    assert not list((Path(settings.data_dir)/'.avatar-work').glob('av_*'))
    assert all(Path(item['path']).is_file() for item in result['artifacts'])


def test_reddit_prefix_is_platform_scoped_and_unknown_accounts_fail():
    people=identities('reddit')
    assert identity_aliases(people,'reddit')['u/quietmoss7']['identity_id']==people[0]['identity_id']
    assert 'u/quietmoss7' not in identity_aliases(people,'discord')
    for platform,value in [('discord','u/quietmoss7'),('reddit','@missingperson'),('reddit','u/missingperson')]:
        with pytest.raises(ValueError,match='supplied identity'):
            chat_presentation(dict(identities=people,messages=[dict(sender=value,text='A note',timestamp='2026-11-25T12:00:00')]),platform)
    legacy=[dict(identity_id='PERSON_000001',name='Luma Vey',username='luma.000001')]
    assert '@luma.000001' not in identity_aliases(legacy,'reddit')
