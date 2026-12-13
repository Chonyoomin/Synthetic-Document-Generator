import hashlib
from pathlib import Path

import pytest

from synthdoc.config import Settings
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.personas import plan_turns
from synthdoc.contracts import parse_category_request
from test_contracts import settings_data
from test_message_counts import CountBackend
from test_m1_message_counts import route_renderer
from test_m1_review_repairs import desktop_values


@pytest.mark.parametrize('prompt,minimum,maximum,senders,profanity_forbidden', [
    ('Create a Discord desktop chat without profanity with 12 messages', 12, 12, 2, True),
    ('Create a one-sided Discord desktop chat without replies with 12 messages', 12, 12, 1, False),
    ('Create a Discord desktop chat without profanity with 10 to 12 messages', 10, 12, 2, True),
    ('Create a one-sided Discord desktop chat without replies with between 10 and 12 messages', 10, 12, 1, False),
    ('Create a Discord desktop chat with 12 messages instead of 8 messages', 12, 12, 2, False),
    ('Create a Discord desktop chat with 12 messages without replies', 12, 12, 1, False),
])
@pytest.mark.parametrize('entry_point', ['intent', 'structured'])
def test_independent_exclusions_preserve_affirmative_workflow_counts(tmp_path, prompt, minimum, maximum, senders, profanity_forbidden, entry_point):
    backend = CountBackend()
    settings = Settings.model_validate(settings_data(tmp_path))
    bounds = {'minimum': minimum, 'maximum': maximum}
    if entry_point == 'intent':
        backend.responses['IntentSlots'].append(dict(category='messaging', platform='discord', target_words=24,
                                                     message_count=bounds, visual_parameters={'surface': 'desktop_app'}))
        request = IntentAgent(settings, backend).plan(prompt)['request']
        assert backend.calls[0]['schema'] == 'IntentSlots'
    else:
        request = desktop_values(prompt)
    result = ArtifactWorkflow(settings, backend, route_renderer).run(request, seed=17, require_human_review=True)
    assert result['status'] == 'pending_human_review', result['error'] or result['findings']
    assert result['request']['message_count'] == bounds
    selected = result['turn_plan']['bubble_count']
    assert minimum <= selected <= maximum
    assert len(result['content']['messages']) == selected
    assert len({message['sender'] for message in result['content']['messages']}) == senders
    assert prompt == result['request']['prompt']
    if profanity_forbidden:
        assert result['persona_selection']['no_swearing'] is True
        assert all(persona['swearing_level'] == 'none' for persona in result['personas'].values())
    assert all(call['turn_plan']['bubble_count'] == selected for call in backend.generations + backend.reviews)
    assert plan_turns(parse_category_request(result['request']), result['identities'], result['personas'], seed=17,
                      job_id=result['job_id'])['bubble_count'] == selected


@pytest.mark.parametrize('one_sided', [False, True])
@pytest.mark.parametrize('edit,minimum,maximum', [('with 12 messages', 12, 12),
                                                ('with 10 to 12 messages', 10, 12),
                                                ('Do not change the 8 messages', 8, 8)])
def test_revision_exclusions_count_changes_and_true_negation_preserve_old_bytes(tmp_path, one_sided, edit, minimum, maximum):
    exclusion = 'without replies' if one_sided else 'without profanity'
    prompt = f'Create a {"one-sided " if one_sided else ""}Discord desktop chat {exclusion}'
    backend = CountBackend()
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend, route_renderer)
    original = workflow.run(desktop_values(prompt, job_id='JOB_M1_NEGATION'), seed=17, require_human_review=True)
    assert original['status'] == 'pending_human_review', original['findings']
    accepted = workflow.decide_artifact(original['job_id'], original['artifact_id'], 'accept')
    paths = [Path(original['ground_truth_path']), Path(accepted['artifacts'][0]['path'])]
    before = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    feedback = f'Keep the chat {exclusion} {edit}' if edit.startswith('with') else edit
    revised = workflow.revise_artifact(original['job_id'], original['artifact_id'], feedback)
    assert revised['status'] == 'pending_human_review', revised['error'] or revised['findings']
    count = revised['turn_plan']['bubble_count']
    assert minimum <= count <= maximum and len(revised['content']['messages']) == count
    assert len({message['sender'] for message in revised['content']['messages']}) == (1 if one_sided else 2)
    assert revised['request']['message_count'] == {'minimum': minimum, 'maximum': maximum}
    if not one_sided:
        assert revised['persona_selection']['no_swearing'] is True
        assert all(persona['swearing_level'] == 'none' for persona in revised['personas'].values())
    assert all(hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest for path, digest in before.items())
    assert original['turn_plan']['bubble_count'] == 8
