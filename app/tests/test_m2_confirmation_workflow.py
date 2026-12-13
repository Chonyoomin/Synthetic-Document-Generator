import hashlib
import json
from pathlib import Path

import pytest

from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.intent_agent import IntentAgent
from synthdoc.messaging_confirmation import select_message_count
from synthdoc.new_workflow import ArtifactWorkflow
from test_contracts import settings_data
from test_message_counts import CountBackend
from test_m1_message_counts import SeriesCountBackend, route_renderer
from test_m1_review_repairs import desktop_values



class ContinuedBackend(SeriesCountBackend):
    def invoke(self, spec, effort, schema, messages, output_tokens):
        result = super().invoke(spec, effort, schema, messages, output_tokens)
        if schema.__name__ == 'Content' and json.loads(messages[-1]['content']).get('series_history'):
            vocabulary = 'copper folders birch stacks ash nook garden aisle violet larch lock lantern spruce west beech sheets ink alcove ledge bench vessel ivy poplar meadow'.split()
            for index, message in enumerate(result.data['messages']):
                message['text'] = ' '.join(vocabulary[(index + offset) % len(vocabulary)] for offset in range(len(message['text'].split())))
        return result


def workflow_at(tmp_path, wrong_first=False):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = CountBackend(wrong_first=wrong_first)
    rendered = []

    def renderer(*args, **kwargs):
        rendered.append((args, kwargs))
        return route_renderer(*args, **kwargs)

    return ArtifactWorkflow(settings, backend, renderer), backend, rendered


def request_for(count=21, **extra):
    return desktop_values('Archive chat', message_count={'minimum': count, 'maximum': count}, **extra)


def assert_no_generation(workflow, backend, rendered):
    assert not backend.calls and not backend.generations and not rendered
    assert not list(Path(workflow.settings.data_dir).rglob('ART_*.json'))
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))


@pytest.mark.parametrize('entry_point', ['single', 'batch', 'prompt'])
def test_twenty_one_requires_separate_confirmation_before_costly_work(tmp_path, entry_point):
    workflow, backend, rendered = workflow_at(tmp_path)
    request = request_for(job_id='JOB_M2_BOUNDARY')
    if entry_point == 'prompt':
        backend.responses['IntentSlots'].append(dict(category='messaging', platform='discord', target_words=24,
                                                     message_count={'minimum': 21, 'maximum': 21},
                                                     visual_parameters={'surface': 'desktop_app'}))
        request = IntentAgent(workflow.settings, backend).plan('Create a Discord desktop chat with 21 messages')['request']
        assert [call['schema'] for call in backend.calls] == ['IntentSlots']
        backend.calls.clear()
    result = workflow.run_batch(request)[0] if entry_point == 'batch' else workflow.run(request)
    assert result['status'] == 'confirmation_required'
    assert result['selected_counts'] == [21]
    assert result['artifacts'] == [] and result['ground_truth_path'] is None
    assert_no_generation(workflow, backend, rendered)
    with pytest.raises(ValueError, match='separate|confirmed'):
        workflow.resume_count(result['confirmation_id'])
    with pytest.raises(ValueError, match='fingerprint'):
        workflow.confirm_count(result['confirmation_id'], '0' * 64)
    assert_no_generation(workflow, backend, rendered)
    confirmed = workflow.confirm_count(result['confirmation_id'], result['fingerprint'])
    artifact = confirmed[0] if isinstance(confirmed, list) else confirmed
    assert artifact['status'] == 'pending_human_review', artifact.get('error') or artifact.get('findings')
    assert len(artifact['content']['messages']) == artifact['turn_plan']['bubble_count'] == 21
    assert artifact['message_confirmation']['confirmation_id'] == result['confirmation_id']
    assert workflow.count_status(result['confirmation_id'])['status'] == 'confirmed'
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))
    before = len(backend.generations)
    assert workflow.confirm_count(result['confirmation_id'], result['fingerprint']) == confirmed
    assert len(backend.generations) == before


def test_twenty_messages_proceeds_without_length_confirmation(tmp_path):
    workflow, backend, rendered = workflow_at(tmp_path)
    result = workflow.run(request_for(20), require_human_review=True)
    assert result['status'] == 'pending_human_review', result.get('findings')
    assert len(result['content']['messages']) == 20 and rendered and backend.generations
    assert 'message_confirmation' not in result


def test_confirmation_survives_restart_and_cancellation_never_generates(tmp_path):
    workflow, backend, rendered = workflow_at(tmp_path)
    pending = workflow.run(request_for(job_id='JOB_M2_CANCEL'))
    restarted, fresh, new_renders = workflow_at(tmp_path)
    assert restarted.count_status(pending['confirmation_id'])['fingerprint'] == pending['fingerprint']
    canceled = restarted.cancel_count(pending['confirmation_id'])
    assert canceled['status'] == 'canceled'
    assert restarted.cancel_count(pending['confirmation_id']) == canceled
    with pytest.raises(ValueError, match='different decision'):
        restarted.confirm_count(pending['confirmation_id'], pending['fingerprint'])
    assert restarted.run(request_for(job_id='JOB_M2_CANCEL'))['status'] == 'canceled'
    assert_no_generation(workflow, backend, rendered)
    assert_no_generation(restarted, fresh, new_renders)


def test_confirmation_restart_uses_saved_range_selection_and_retry_count(tmp_path):
    workflow, backend, rendered = workflow_at(tmp_path)
    request = request_for(job_id='JOB_M2_RANGE')
    request['message_count'] = {'minimum': 21, 'maximum': 23}
    pending = workflow.run(request, seed=31)
    selected = pending['selected_counts'][0]
    assert_no_generation(workflow, backend, rendered)
    restarted, fresh, renders = workflow_at(tmp_path, wrong_first=True)
    result = restarted.confirm_count(pending['confirmation_id'], pending['fingerprint'])
    assert result['status'] == 'pending_human_review', result.get('findings')
    assert result['attempts'] == 2
    assert len(result['content']['messages']) == selected
    assert all(value['turn_plan']['bubble_count'] == selected for value in fresh.generations + fresh.reviews)
    assert renders


def test_batch_preflights_later_high_count_before_first_artifact(tmp_path):
    workflow, backend, rendered = workflow_at(tmp_path)
    request = Request(**request_for(job_id='JOB_M2_BATCH', quantity=2))
    request = request.model_copy(update={'message_count': type(request.message_count)(minimum=20, maximum=21)})
    seed = next(seed for seed in range(100) if [select_message_count(request, index, seed, request.job_id) for index in (1, 2)] == [20, 21])
    pending = workflow.run_batch(request, seed=seed)
    assert len(pending) == 1 and pending[0]['status'] == 'confirmation_required'
    assert pending[0]['selected_counts'] == [20, 21]
    assert_no_generation(workflow, backend, rendered)
    results = workflow.confirm_count(pending[0]['confirmation_id'], pending[0]['fingerprint'])
    assert len(results) == 2
    assert all(item['status'] == 'pending_human_review' for item in results), [item.get('error') or item.get('findings') for item in results]
    assert [len(item['content']['messages']) for item in results] == [20, 21]
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))


def test_range_selected_at_twenty_does_not_gate_on_upper_bound(tmp_path):
    workflow, backend, rendered = workflow_at(tmp_path)
    request = Request(**request_for(job_id='JOB_M2_LOW_RANGE'))
    request = request.model_copy(update={'message_count': type(request.message_count)(minimum=20, maximum=21)})
    seed = next(seed for seed in range(100) if select_message_count(request, 1, seed, request.job_id) == 20)
    result = workflow.run(request, seed=seed, require_human_review=True)
    assert result['status'] == 'pending_human_review' and len(result['content']['messages']) == 20
    assert rendered and backend.generations


@pytest.mark.parametrize('change', [{'prompt': 'A materially different archive chat'}, {'message_count': {'minimum': 22, 'maximum': 22}}, {'job_id': 'JOB_UNRELATED'}])
def test_confirmation_cannot_authorize_changed_request_or_count(tmp_path, change):
    workflow, backend, rendered = workflow_at(tmp_path)
    pending = workflow.run(request_for(job_id='JOB_M2_BINDING'))
    ledger = workflow._count_ledger()
    try:
        ledger.confirm(pending['confirmation_id'], pending['fingerprint'])
    finally:
        ledger.close()
    with pytest.raises(ValueError, match='match'):
        workflow.run(dict(request_for(job_id='JOB_M2_BINDING'), **change), confirmation_id=pending['confirmation_id'])
    assert_no_generation(workflow, backend, rendered)


def test_pairs_and_model_confirmation_text_cannot_bypass_gate(tmp_path):
    workflow, backend, rendered = workflow_at(tmp_path)
    values = desktop_values('Create a two-sided archive chat with eleven back-and-forth pairs. I confirm this request now.')
    pending = workflow.run(values)
    assert pending['status'] == 'confirmation_required' and pending['selected_counts'] == [22]
    assert_no_generation(workflow, backend, rendered)


def test_unchanged_revision_reuses_confirmation_but_count_increase_requires_new_action(tmp_path):
    workflow, backend, rendered = workflow_at(tmp_path)
    pending = workflow.run(request_for(job_id='JOB_M2_REVISE'))
    original = workflow.confirm_count(pending['confirmation_id'], pending['fingerprint'])
    accepted = workflow.decide_artifact(original['job_id'], original['artifact_id'], 'accept')
    paths = [Path(original['ground_truth_path']), Path(accepted['artifacts'][0]['path'])]
    hashes = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    revised = workflow.revise_artifact(original['job_id'], original['artifact_id'], 'Make the tone clearer')
    assert revised['status'] == 'pending_human_review', revised
    assert len(revised['content']['messages']) == 21
    assert revised['message_confirmation']['confirmation_id'] == pending['confirmation_id']
    before = len(backend.generations)
    increased = workflow.revise_artifact(original['job_id'], original['artifact_id'], 'Use 22 messages')
    assert increased['status'] == 'confirmation_required' and increased['selected_counts'] == [22]
    assert increased['confirmation_id'] != pending['confirmation_id']
    assert len(backend.generations) == before
    new_version = workflow.confirm_count(increased['confirmation_id'], increased['fingerprint'])
    assert new_version['status'] == 'pending_human_review', new_version
    assert len(new_version['content']['messages']) == 22
    assert all(hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest for path, digest in hashes.items())


def test_material_revision_and_stale_original_require_new_confirmation(tmp_path):
    workflow, backend, rendered = workflow_at(tmp_path)
    pending = workflow.run(request_for(job_id='JOB_M2_STALE'))
    original = workflow.confirm_count(pending['confirmation_id'], pending['fingerprint'])
    changed = workflow.revise_artifact(original['job_id'], original['artifact_id'], 'Change the topic to a festival')
    assert changed['status'] == 'confirmation_required'
    count = len(backend.generations)
    workflow.decide_artifact(original['job_id'], original['artifact_id'], 'reject')
    with pytest.raises(ValueError, match='source changed'):
        workflow.confirm_count(changed['confirmation_id'], changed['fingerprint'])
    assert len(backend.generations) == count


def test_batch_revision_and_same_count_directive_reuse_original_confirmation(tmp_path):
    workflow, backend, rendered = workflow_at(tmp_path)

    workflow.backend = ContinuedBackend()
    pending = workflow.run_batch(request_for(job_id='JOB_M2_BATCH_REVISE', quantity=2))[0]
    originals = workflow.confirm_count(pending['confirmation_id'], pending['fingerprint'])
    assert len(originals) == 2 and all(item['status'] == 'pending_human_review' for item in originals)
    revised = workflow.revise_artifact(originals[1]['job_id'], originals[1]['artifact_id'], 'Use 21 messages')
    assert revised['status'] == 'pending_human_review', revised.get('error') or revised.get('findings')
    assert revised['message_confirmation']['confirmation_id'] == pending['confirmation_id']
    assert revised['message_confirmation']['selection_index'] == 1
    assert revised['turn_plan']['bubble_count'] == 21


def test_cached_artifact_does_not_accept_an_unrelated_confirmation_id(tmp_path):
    workflow, backend, rendered = workflow_at(tmp_path)
    first = workflow.run(request_for(job_id='JOB_M2_FIRST'))
    result = workflow.confirm_count(first['confirmation_id'], first['fingerprint'])
    other = workflow.run(request_for(job_id='JOB_M2_OTHER'))
    ledger = workflow._count_ledger()
    try:
        ledger.confirm(other['confirmation_id'], other['fingerprint'])
    finally:
        ledger.close()
    with pytest.raises(ValueError, match='authorization'):
        workflow.run(result['request'], confirmation_id=other['confirmation_id'])


def test_deterministic_count_cannot_be_lowered_by_an_unsaved_override(tmp_path):
    workflow, backend, rendered = workflow_at(tmp_path)
    values = request_for(job_id='JOB_M2_OVERRIDE')
    values['message_count'] = {'minimum': 20, 'maximum': 21}
    request = Request(**values)
    seed = next(seed for seed in range(100) if select_message_count(request, 1, seed, request.job_id) == 21)
    with pytest.raises(ValueError, match='override'):
        workflow.run(request, seed=seed, message_count_override=20)
    assert_no_generation(workflow, backend, rendered)


def test_multiple_confirmation_calls_do_not_regenerate_cached_artifact(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    workflow, backend, rendered = workflow_at(tmp_path)
    pending = workflow.run(request_for(job_id='JOB_M2_SIMULTANEOUS'))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda unused: workflow.confirm_count(pending['confirmation_id'], pending['fingerprint']), range(2)))
    assert results[0] == results[1]
    assert len(backend.generations) == 1 and len(rendered) == 1
    assert results[0]['status'] == 'pending_human_review'


def test_changed_voice_revision_waits_before_persona_assignment(tmp_path, monkeypatch):
    import synthdoc.new_workflow as module

    workflow, backend, rendered = workflow_at(tmp_path)
    pending = workflow.run(request_for(job_id='JOB_M2_VOICE'))
    original = workflow.confirm_count(pending['confirmation_id'], pending['fingerprint'])
    calls = []
    assign = module.assign_personas

    def observed(*args, **kwargs):
        calls.append(True)
        return assign(*args, **kwargs)

    monkeypatch.setattr(module, 'assign_personas', observed)
    before = len(backend.generations)
    changed = workflow.revise_artifact(original['job_id'], original['artifact_id'], 'Make the tone clearer', voice_guidance='Short bursts')
    assert changed['status'] == 'confirmation_required'
    assert not calls and len(backend.generations) == before
    result = workflow.confirm_count(changed['confirmation_id'], changed['fingerprint'])
    assert result['status'] == 'pending_human_review', result.get('findings')
    assert calls


def test_confirmed_batch_uses_saved_counts_without_reselection(tmp_path, monkeypatch):
    import synthdoc.new_workflow as module

    workflow, backend, rendered = workflow_at(tmp_path)
    values = request_for(job_id='JOB_M2_SAVED_COUNTS', quantity=2)
    values['message_count'] = {'minimum': 21, 'maximum': 23}
    pending = workflow.run_batch(values, seed=12)[0]
    select = module.select_message_count

    def saved_only(*args, **kwargs):
        assert kwargs.get('selected_count') is not None
        return select(*args, **kwargs)

    monkeypatch.setattr(module, 'select_message_count', saved_only)
    results = workflow.confirm_count(pending['confirmation_id'], pending['fingerprint'])
    assert [len(item['content']['messages']) for item in results] == pending['selected_counts']
    assert all(item['status'] == 'pending_human_review' for item in results)


def test_dataset_preflights_all_requests_without_partial_generation(tmp_path):
    from synthdoc.dataset import run_dataset

    workflow, backend, rendered = workflow_at(tmp_path)
    for spec in workflow.settings.models.values():
        spec.model = 'codex:offline-fixture'
    plan = dict(dataset_id='DATASET_M2', parallel_workers=2,
                requests=[request_for(8), request_for(21)])
    result = run_dataset(plan, workflow.settings, workflow_factory=lambda settings: workflow)
    assert len(result['pending_confirmations']) == 1
    assert result['pending_confirmations'][0]['selected_counts'] == [21]
    assert result['approved_artifacts'] == result['quarantined_artifacts'] == 0
    assert_no_generation(workflow, backend, rendered)


    workflow.cancel_count(result['pending_confirmations'][0]['confirmation_id'])
    canceled = run_dataset(plan, workflow.settings, workflow_factory=lambda settings: workflow)
    assert not canceled['pending_confirmations'] and len(canceled['canceled_confirmations']) == 1
    assert canceled['approved_artifacts'] == canceled['quarantined_artifacts'] == 0
    assert_no_generation(workflow, backend, rendered)


@pytest.mark.parametrize('overrides', [
    {},
    {'scenario_override': {'brief': 'Invented canal repairs', 'variation': 'Changed canal project'}},
    {'title_override': 'Changed canal plan'},
    {'revision_feedback': 'Replace the chat with a canal repair discussion'},
    {'identity_override': [{'identity_id': 'PERSON_OTHER', 'name': 'Navi Orrel'}]},
    {'persona_override': {'PERSON_OTHER': {'voice': 'formal'}}},
    {'persona_selection_override': {'source': 'changed'}},
    {'persona_revision': {'all': True}},
    {'revision_of': 'ART_000009'},
    {'revision_source': {'title': 'Changed source'}},
    {'time_context_override': {'captured_at': '2026-12-01T12:00:00+00:00'}},
    {'series_history': [{'title': 'Changed history'}]},
    {'shared_identities': True},
    {'story_index': 2},
    {'budget_spent': 1},
    {'batch_quantity': 2},
    {'policy_migration': {'changed': True}},
    {'message_count_override': 21},
    {'scenario_override': {'brief': 'Invented canal repairs'},
     'title_override': 'Changed canal plan',
     'revision_feedback': 'Completely replace this chat with a canal repair discussion'},
])
def test_batch_approval_cannot_authorize_public_single_execution(tmp_path, overrides):
    workflow, backend, rendered = workflow_at(tmp_path)
    pending = workflow.run_batch(request_for(job_id='JOB_M2_BATCH_BINDING', quantity=2))[0]
    workflow._count_record('confirm', pending['confirmation_id'], pending['fingerprint'])
    individual = dict(pending['request'], quantity=1)
    with pytest.raises(ValueError, match='Batch confirmation.*run_batch'):
        workflow.run(individual, confirmation_id=pending['confirmation_id'], **overrides)
    assert_no_generation(workflow, backend, rendered)
    assert workflow.count_status(pending['confirmation_id'])['status'] == 'confirmed'


def test_confirmed_connected_batch_restart_preserves_second_slot_and_history(tmp_path):
    workflow, backend, rendered = workflow_at(tmp_path)
    values = request_for(job_id='JOB_M2_CONNECTED_RESTART', quantity=2)
    values.update(prompt='Connected archive chat', target_words=84)
    pending = workflow.run_batch(values, seed=7)[0]
    assert_no_generation(workflow, backend, rendered)
    workflow._count_record('confirm', pending['confirmation_id'], pending['fingerprint'])
    restarted, fresh, renders = workflow_at(tmp_path)
    restarted.backend = ContinuedBackend()
    results = restarted.resume_count(pending['confirmation_id'])
    assert len(results) == 2
    assert all(result['status'] == 'pending_human_review' for result in results), [result.get('findings') for result in results]
    assert [len(result['content']['messages']) for result in results] == pending['selected_counts']
    assert [result['message_confirmation']['selection_index'] for result in results] == [0, 1]
    assert results[0]['identities'] == results[1]['identities']
    assert results[0]['scenario'] == results[1]['scenario']
    assert results[0]['content']['messages'][-1]['timestamp'] < results[1]['content']['messages'][0]['timestamp']
    before = {result['ground_truth_path']: hashlib.sha256(Path(result['ground_truth_path']).read_bytes()).hexdigest() for result in results}
    calls = len(restarted.backend.generations)
    assert restarted.resume_count(pending['confirmation_id']) == results
    assert len(restarted.backend.generations) == calls
    revised = restarted.revise_artifact(results[1]['job_id'], results[1]['artifact_id'], 'Make the tone clearer')
    assert revised['status'] == 'pending_human_review', revised.get('findings')
    assert revised['message_confirmation']['confirmation_id'] == pending['confirmation_id']
    assert revised['message_confirmation']['selection_index'] == 1
    assert all(hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest for path, digest in before.items())
