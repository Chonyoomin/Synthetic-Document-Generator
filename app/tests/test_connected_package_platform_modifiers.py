from pathlib import Path

import pytest

from helpers import FakeBackend
from quora_helpers import quora_request
from test_forum_release import advancing_backend
from quora_helpers import QuoraBackend
from synthdoc.config import Settings
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.package_selection import connected_output_instruction
from test_contracts import settings_data


PLATFORMS=[
 ('Quora','forum','quora'),('Reddit','social_media','reddit'),
 ('Yahoo News','forum','yahoo_news_comments'),('Yahoo Answers','forum','yahoo_answers'),
 ('Slack','messaging','slack'),('Microsoft Teams','messaging','microsoft_teams'),
 ('email','email','gmail'),('Gmail','email','gmail'),('Instagram','social_media','instagram'),
 ('YouTube comments','video_platform','youtube_comments'),('generic webpage','webpage','article')]


@pytest.mark.parametrize('name,category,platform',PLATFORMS)
@pytest.mark.parametrize('noun',['screenshots','documents'])
def test_named_surface_modifier_keeps_explicit_connection(name,category,platform,noun):
    assert connected_output_instruction(f'Create two connected {name} {noun} about the reading room.')
    assert not connected_output_instruction(f'Create two {name} {noun}. Do not make them connected.')
    assert not connected_output_instruction(f'Create two {noun} about connected {name} pages.')
    assert not connected_output_instruction(f'Create two records with the literal sentence `Create two connected {name} {noun}` in their body.')
    assert not connected_output_instruction(f'Create two independent {name} {noun}.')
    assert not connected_output_instruction(f'Create two {name} {noun}.')


@pytest.mark.parametrize('name,category,platform',PLATFORMS)
def test_intent_named_modifier_selects_package_without_changing_route(tmp_path,name,category,platform):
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category=category,platform=platform,quantity=2,package_connected=True,
        visual_parameters={'surface':'desktop_app' if platform in {'slack','microsoft_teams'} else 'desktop_web'}))
    plan=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(f'Create two connected {name} screenshots about the reading room.')
    assert backend.calls[0]['schema']=='IntentSlots'
    assert plan['request']['package_connected'] is True
    assert (plan['request']['category'],plan['request']['platform'])==(category,platform)
    assert plan['request']['quantity']==2


def test_prompted_and_structured_quora_make_equivalent_exact_pending_packages(tmp_path):
    prompted_settings=Settings.model_validate(settings_data(tmp_path/'prompted'))
    prompted_settings.limits.word_tolerance=10
    prompted_backend=advancing_backend(QuoraBackend,'quora')
    values=quora_request(quantity=2,package_connected=True)
    prompt='Create two connected Quora screenshots about the reading room.'
    prompted_backend.responses['IntentSlots'].append(dict(category='forum',platform='quora',quantity=2,package_connected=True,
        participants=values['participants'],speaker_profiles=values['speaker_profiles'],target_words=values['target_words'],captured_at=values['captured_at']))
    plan=IntentAgent(prompted_settings,prompted_backend).plan(prompt)
    assert prompted_backend.calls[0]['schema']=='IntentSlots'
    request=dict(plan['request'],job_id='JOB_PACKAGE_QUORA')
    prompted=ArtifactWorkflow(prompted_settings,prompted_backend).run_batch(request)
    structured_settings=Settings.model_validate(settings_data(tmp_path/'structured'))
    structured_settings.limits.word_tolerance=10
    structured=ArtifactWorkflow(structured_settings,advancing_backend(QuoraBackend,'quora')).run_batch(dict(request,package_connected=True))
    for results,settings in [(prompted,prompted_settings),(structured,structured_settings)]:
        assert len(results)==2 and all(item['status']=='pending_human_review' for item in results),[(r['status'],r.get('error'),r.get('findings')) for r in results]
        package=results[0]['package']
        assert package['status']=='pending_human_review' and package==results[1]['package']
        assert [member['artifact_id'] for member in package['members']]==['ART_000001','ART_000002']
        assert [member['index'] for member in package['members']]==[1,2]
        assert all(item['request']['category']=='forum' and item['request']['platform']=='quora' for item in results)
        assert not list(Path(settings.accepted_dir).rglob('*.png'))
    assert prompted[0]['identities']==structured[0]['identities']
    assert [m['files'][0]['sha256'] for m in prompted[0]['package']['members']]==[m['files'][0]['sha256'] for m in structured[0]['package']['members']]
