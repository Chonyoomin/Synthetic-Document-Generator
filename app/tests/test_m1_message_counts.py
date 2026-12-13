import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from synthdoc.config import Settings
from synthdoc.contracts import Request, parse_category_request
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.personas import plan_turns
from synthdoc.rendering import TemplateRegistry
from test_contracts import settings_data
from test_message_counts import CountBackend, people
from test_new_workflow import fixture_renderer


def route_renderer(content, category, path, **options):
    result = fixture_renderer(content, category, path, **options)
    platform = options.get('platform')
    surface = options.get('surface', 'mobile')
    registry = TemplateRegistry()
    result.update(platform=platform or '', surface=surface, requested_alias=options.get('requested_alias', ''),
                  viewport=dict(zip(('width', 'height'), options['viewport'])),
                  template_id=registry.resolve(category, platform, surface).template_id,
                  template_version=registry.fingerprint(category, platform, surface))
    return result


class SeriesCountBackend(CountBackend):
    def invoke(self, spec, effort, schema, messages, output_tokens):
        result = super().invoke(spec, effort, schema, messages, output_tokens)
        if schema.__name__ == 'Content':
            payload = json.loads(messages[-1]['content'])
            history = payload.get('series_history', [])
            prior = [item['timestamp'] for content in history for item in content.get('messages', [])]
            start = datetime.fromisoformat(max(prior)) + timedelta(minutes=1) if prior else datetime(2026, 11, 25, 18)
            for index, item in enumerate(result.data['messages']):
                item['timestamp'] = (start + timedelta(minutes=index)).isoformat()
                if history:
                    item['text'] = ' '.join(reversed(item['text'].split()))
        return result


@pytest.mark.parametrize('count', [None, 'omitted'])
@pytest.mark.parametrize('surface,platform', [('mobile', 'imessage'), ('desktop_app', 'slack'), ('desktop_web', 'discord')])
def test_new_messaging_default_is_eight_visible_items_on_each_surface(tmp_path, count, surface, platform):
    values = dict(category='messaging', platform=platform, prompt='Archive chat', target_words=24,
                  visual_parameters={'surface': surface}, output_formats=['png'])
    if count is None:
        values['message_count'] = None
    request = parse_category_request(values)
    backend = CountBackend()
    result = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend, route_renderer).run(request, require_human_review=True)
    assert result['status'] == 'pending_human_review', result['error'] or result['findings']
    assert result['request']['message_count'] == {'minimum': 8, 'maximum': 8}
    assert result['turn_plan']['bubble_count'] == len(result['content']['messages']) == 8
    assert all(call['turn_plan']['bubble_count'] == 8 for call in backend.generations + backend.reviews)


def test_default_bursts_preserve_eight_items_in_fewer_internal_turns():
    request = Request(category='messaging', prompt='Archive chat', voice_guidance='Short bursts')
    identities = people()
    profiles = {identity['identity_id']: {'burst_tendency': 'burst'} for identity in identities}
    plan = plan_turns(request, identities, profiles, seed=1)
    assert plan['bubble_count'] == sum(turn['bubble_count'] for turn in plan['turns']) == 8
    assert len(plan['turns']) < 8
    assert any(turn['bubble_count'] == 3 for turn in plan['turns'])


@pytest.mark.parametrize('count', [1, 12, 20, 21])
def test_explicit_count_is_not_clamped_during_generation_or_review(tmp_path, count):
    backend = CountBackend()
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend, fixture_renderer)
    result = workflow.run(Request(category='messaging', prompt='Archive chat', target_words=24,
                                  message_count={'minimum': count, 'maximum': count}, output_formats=['png']), require_human_review=True)
    if count > 20:
        assert result['status'] == 'confirmation_required' and not backend.generations
        result = workflow.confirm_count(result['confirmation_id'], result['fingerprint'])
    assert result['status'] == 'pending_human_review', result['error'] or result['findings']
    assert len(result['content']['messages']) == result['turn_plan']['bubble_count'] == count
    assert all(call['turn_plan']['bubble_count'] == count for call in backend.generations + backend.reviews)


@pytest.mark.parametrize('bounds', [{'minimum': 0, 'maximum': 1}, {'minimum': -1, 'maximum': 4}, {'minimum': 8, 'maximum': 2}])
def test_invalid_message_bounds_reject_before_backend(tmp_path, bounds):
    backend = CountBackend()
    with pytest.raises(ValueError):
        ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend, fixture_renderer).run(
            dict(category='messaging', prompt='Archive chat', message_count=bounds))
    assert not backend.calls and not backend.generations


@pytest.mark.parametrize('bounds', [None, {'minimum': 3, 'maximum': 7}])
def test_connected_quantity_selects_and_preserves_count_per_artifact(tmp_path, bounds):
    backend = SeriesCountBackend()
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend, fixture_renderer)
    request = Request(category='messaging', prompt='Connected archive chat', quantity=2,
                      target_words=24, job_id='JOB_M1_CONNECTED', output_formats=['png'], message_count=bounds)
    results = workflow.run_batch(request, seed=9, require_human_review=True)
    assert len(results) == 2
    assert all(result['status'] == 'pending_human_review' for result in results), [result['findings'] for result in results]
    selected = [result['turn_plan']['bubble_count'] for result in results]
    assert [len(result['content']['messages']) for result in results] == selected
    if bounds is None:
        assert selected == [8, 8]
    else:
        assert all(bounds['minimum'] <= count <= bounds['maximum'] for count in selected)
    assert selected == [plan_turns(request, result['identities'], result['personas'], index + 1, seed=9, job_id=request.job_id)['bubble_count'] for index, result in enumerate(results)]
    assert results[0]['identities'] == results[1]['identities']
    assert results[0]['content']['messages'][-1]['timestamp'] < results[1]['content']['messages'][0]['timestamp']
    before = {result['ground_truth_path']: hashlib.sha256(Path(result['ground_truth_path']).read_bytes()).hexdigest() for result in results}
    revised = workflow.revise_artifact(results[1]['job_id'], results[1]['artifact_id'], 'Make the tone clearer')
    assert revised['status'] == 'pending_human_review', revised['findings']
    assert revised['turn_plan']['bubble_count'] == len(revised['content']['messages']) == selected[1]
    assert all(hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest for path, digest in before.items())


def test_explicit_large_range_selection_has_no_renderer_limit_clamp():
    request = Request(category='messaging', prompt='Archive chat', message_count={'minimum': 1000, 'maximum': 1100})
    plan = plan_turns(request, people(), {}, seed=31, job_id='JOB_LARGE')
    assert 1000 <= plan['bubble_count'] <= 1100
    assert plan == plan_turns(request, people(), {}, seed=31, job_id='JOB_LARGE')
    assert sum(turn['bubble_count'] for turn in plan['turns']) == plan['bubble_count']


@pytest.mark.parametrize('prompt,count', [('Archive chat with 12 turns', 12), ('Archive chat with eight exchanges', 8), ('Archive chat with eight back-and-forth pairs', 16)])
def test_structured_prompt_count_is_inferred_when_bounds_are_missing(prompt, count):
    for extra in ({}, {'message_count': None}):
        request = parse_category_request(dict(category='messaging', prompt=prompt, **extra))
        assert request.message_count.model_dump() == {'minimum': count, 'maximum': count}


@pytest.mark.parametrize('prompt,participants,count', [
    ('Archive chat with 12 messages', None, 8),
    ('One-sided archive chat with eight back-and-forth pairs', None, 16),
    ('Archive group chat with eight back-and-forth pairs', {'minimum': 3, 'maximum': 3}, 16),
    ('Archive chat with eight pairs', None, 16),
])
def test_structured_count_conflicts_fail_before_generation(tmp_path, prompt, participants, count):
    backend = CountBackend()
    with pytest.raises(ValueError, match='count|pairs|two|clarif'):
        ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend, fixture_renderer).run(
            dict(category='messaging', prompt=prompt, participants=participants,
                 message_count={'minimum': count, 'maximum': count}))
    assert not backend.calls and not backend.generations


@pytest.mark.parametrize('feedback,count', [('Use twelve total exchanges', 12), ('Use twenty turns', 20), ('Use eight back-and-forth pairs', 16)])
def test_revision_explicit_count_changes_only_new_version(tmp_path, feedback, count):
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), CountBackend(), fixture_renderer)
    original = workflow.run(Request(category='messaging', prompt='Archive chat with eight messages', target_words=24,
                                    job_id='JOB_M1_REVISE', output_formats=['png']), require_human_review=True)
    assert original['status'] == 'pending_human_review', original['findings']
    accepted = workflow.decide_artifact(original['job_id'], original['artifact_id'], 'accept')
    paths = [Path(original['ground_truth_path']), Path(accepted['artifacts'][0]['path'])]
    before = {str(path): path.read_bytes() for path in paths}
    revised = workflow.revise_artifact(original['job_id'], original['artifact_id'], feedback)
    assert revised['status'] == 'pending_human_review', revised['findings']
    assert revised['turn_plan']['bubble_count'] == len(revised['content']['messages']) == count
    assert revised['request']['message_count'] == {'minimum': count, 'maximum': count}
    assert all(Path(path).read_bytes() == data for path, data in before.items())
    assert len(json.loads(paths[0].read_text())['content']['messages']) == 8
