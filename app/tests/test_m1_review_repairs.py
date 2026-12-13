import hashlib
from pathlib import Path

import pytest

from synthdoc.config import Settings
from synthdoc.contracts import Request, parse_category_request
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.personas import plan_turns
from test_contracts import settings_data
from test_message_counts import CountBackend, people
from test_m1_message_counts import route_renderer


def desktop_values(prompt, **extra):
    return dict(category='messaging', platform='discord', prompt=prompt, target_words=24,
                visual_parameters={'surface': 'desktop_app'}, output_formats=['png'], **extra)


@pytest.mark.parametrize('phrase', ['12-message', 'twelve-message'])
@pytest.mark.parametrize('entry_point', ['intent', 'structured'])
def test_hyphenated_twelve_count_reaches_actual_workflow(tmp_path, phrase, entry_point):
    prompt = f'Create a {phrase} Discord desktop chat'
    backend = CountBackend()
    settings = Settings.model_validate(settings_data(tmp_path))
    if entry_point == 'intent':
        backend.responses['IntentSlots'].append(dict(category='messaging', platform='discord', target_words=24,
                                                     message_count={'minimum': 12, 'maximum': 12},
                                                     visual_parameters={'surface': 'desktop_app'}))
        request = IntentAgent(settings, backend).plan(prompt)['request']
        assert backend.calls[0]['schema'] == 'IntentSlots'
    else:
        request = desktop_values(prompt)
    result = ArtifactWorkflow(settings, backend, route_renderer).run(request, require_human_review=True)
    assert result['status'] == 'pending_human_review', result['error'] or result['findings']
    assert result['request']['message_count'] == {'minimum': 12, 'maximum': 12}
    assert result['turn_plan']['bubble_count'] == len(result['content']['messages']) == 12
    assert all(value['turn_plan']['bubble_count'] == 12 for value in backend.generations + backend.reviews)


@pytest.mark.parametrize('phrase', ['12-message', 'twelve-message'])
def test_hyphenated_revision_changes_only_new_version(tmp_path, phrase):
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), CountBackend(), route_renderer)
    original = workflow.run(desktop_values('Create a Discord desktop chat', job_id='JOB_M1_HYPHEN'), require_human_review=True)
    assert original['status'] == 'pending_human_review', original['findings']
    assert len(original['content']['messages']) == 8
    accepted = workflow.decide_artifact(original['job_id'], original['artifact_id'], 'accept')
    tracked = [Path(original['ground_truth_path']), Path(accepted['artifacts'][0]['path'])]
    before = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in tracked}
    revised = workflow.revise_artifact(original['job_id'], original['artifact_id'], f'Change this to a {phrase} chat.')
    assert revised['status'] == 'pending_human_review', revised['error'] or revised['findings']
    assert len(revised['content']['messages']) == revised['turn_plan']['bubble_count'] == 12
    assert revised['artifact_id'] != original['artifact_id']
    assert all(hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest for path, digest in before.items())


@pytest.mark.parametrize('prompt', [
    'Create a Discord desktop chat with .5 messages',
    'Create a Discord desktop chat with zero messages',
    'Create a Discord desktop chat with zero to three messages',
    'Create a Discord desktop chat with minus three messages',
    'Create a Discord desktop chat with 1,23 messages',
    'Create a Discord desktop chat with 1,234,56 messages',
    'Create a Discord desktop chat with 1,23-2,345 messages',
    'Create a .5-message Discord desktop chat',
    'Create a 10-person Discord desktop chat with 4 back-and-forth pairs',
    'Create a twelve-person Discord desktop chat with 4 back-and-forth pairs',
    'Create a Discord desktop chat for a group of ten with 4 back-and-forth pairs',
])
@pytest.mark.parametrize('entry_point', ['intent', 'structured', 'structured_explicit'])
def test_fraction_and_ambiguous_group_pairs_never_reach_content_or_renderer(tmp_path, prompt, entry_point):
    backend = CountBackend()
    settings = Settings.model_validate(settings_data(tmp_path))
    rendered = []

    def renderer(*args, **kwargs):
        rendered.append((args, kwargs))
        return route_renderer(*args, **kwargs)

    workflow = ArtifactWorkflow(settings, backend, renderer)
    with pytest.raises(ValueError, match='whole|positive|two-sided|participants|group|numeric|number|integer|grouping'):
        if entry_point == 'intent':
            backend.responses['IntentSlots'].extend([dict(category='messaging', platform='discord',
                                                          message_count={'minimum': 8, 'maximum': 8},
                                                          visual_parameters={'surface': 'desktop_app'})] * 2)
            request = IntentAgent(settings, backend).plan(prompt)['request']
        else:
            extra = {'message_count': {'minimum': 8, 'maximum': 8}} if entry_point == 'structured_explicit' else {}
            request = desktop_values(prompt, **extra)
        workflow.run(request, require_human_review=True)
    assert not backend.generations and not rendered
    assert all(call['schema'] == 'IntentSlots' for call in backend.calls)
    assert not list(Path(settings.data_dir).rglob('ART_*.json'))


@pytest.mark.parametrize('span,minimum,maximum', [('1,000-2,000', 1000, 2000), ('1,234-2,345', 1234, 2345)])
def test_grouped_dash_range_contract_and_plan_preserve_complete_numbers(span, minimum, maximum):
    request = parse_category_request(desktop_values(f'Create a Discord desktop chat with {span} messages'))
    assert request.message_count.model_dump() == {'minimum': minimum, 'maximum': maximum}
    first = plan_turns(request, people(), {}, seed=31, job_id='JOB_M1_GROUPED')
    second = plan_turns(request, people(), {}, seed=31, job_id='JOB_M1_GROUPED')
    assert first == second
    assert minimum <= first['bubble_count'] <= maximum
    assert sum(turn['bubble_count'] for turn in first['turns']) == first['bubble_count']


@pytest.mark.parametrize('prompt', ['Create a Discord desktop chat about the phrase twelve-message chat',
                                   'Create a Discord desktop chat titled "Twelve-message chat"',
                                   'Create a Discord desktop chat discussing a 1.5 meter shelf'])
def test_count_like_topic_prose_keeps_default_eight(prompt):
    assert Request(**desktop_values(prompt)).message_count.model_dump() == {'minimum': 8, 'maximum': 8}


@pytest.mark.parametrize('group', ['two-person', 'group of two'])
def test_explicit_two_person_pair_structure_remains_valid(tmp_path, group):
    prompt = f'Create a Discord desktop chat for a {group} conversation with four back-and-forth pairs'
    result = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), CountBackend(), route_renderer).run(
        desktop_values(prompt), require_human_review=True)
    assert result['status'] == 'pending_human_review', result['error'] or result['findings']
    assert result['turn_plan']['bubble_count'] == len(result['content']['messages']) == 8
    assert len({message['sender'] for message in result['content']['messages']}) == 2
