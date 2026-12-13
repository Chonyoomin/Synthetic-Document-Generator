import hashlib
import math
from pathlib import Path

import pytest
from PIL import Image

from synthdoc.config import Settings
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.phone_profiles import phone_device
from synthdoc.phone_rendering import message_manifest
from synthdoc.phone_review import validate_capture_set
from m3_phone_helpers import NativeChatBackend, phone_values
from test_contracts import settings_data


def workflow_at(root, oversized=False, max_captures=24):
    settings = settings_data(root)
    settings.setdefault('limits', {})['max_captures'] = max_captures
    backend = NativeChatBackend(oversized)
    return ArtifactWorkflow(Settings.model_validate(settings), backend), backend


def assert_complete(result, count, profile):
    assert result['status'] == 'pending_human_review', result.get('error') or result.get('findings')
    assert result['turn_plan']['bubble_count'] == len(result['content']['messages']) == count
    manifest = validate_capture_set(result)
    assert manifest['message_count'] == count
    assert manifest['messages'] == message_manifest(result['content'])
    assert len({item['message_id'] for item in manifest['messages']}) == count
    captures = [item for item in result['artifacts'] if item['role'] == 'capture']
    assert len(captures) == manifest['capture_count']
    assert {line['id'] for line in manifest['lines']} == {line for item in captures for line in item['coverage']}
    assert [item['scroll_offset'] for item in captures] == sorted({item['scroll_offset'] for item in captures})
    device = phone_device(profile)
    assert manifest['content_pane']['y'] >= device.safe_area.top
    assert manifest['content_pane']['y'] + manifest['content_pane']['height'] <= device.height - device.safe_area.bottom
    chrome = None
    for item in captures:
        with Image.open(item['path']) as image:
            assert image.size == (device.width * device.raster_scale, device.height * device.raster_scale)
            top = math.floor(manifest['content_pane']['y'] * device.raster_scale)
            bottom = math.ceil((manifest['content_pane']['y'] + manifest['content_pane']['height']) * device.raster_scale)
            edges = (image.crop((0, 0, image.width, top)).tobytes(), image.crop((0, bottom, image.width, image.height)).tobytes())
            assert chrome is None or chrome == edges
            chrome = edges
        assert hashlib.sha256(Path(item['path']).read_bytes()).hexdigest() == item['sha256']
    blocks = {block['id']: block for block in manifest['blocks']}
    ordinary = {key for key, block in blocks.items() if block['bottom'] - block['top'] <= manifest['content_pane']['height'] + .1}
    assert ordinary <= {block for item in captures for block in item['block_ids']}
    for item in captures:
        for block_id in item['block_ids']:
            block = blocks[block_id]
            assert block['top'] >= item['scroll_offset'] - .1
            assert block['bottom'] <= item['scroll_offset'] + manifest['content_pane']['height'] + .1
    assert result['generation_audit']['network_requests'] == 0
    return manifest


@pytest.mark.parametrize('profile', ['iphone_island', 'iphone_notch', 'android_gesture', 'android_three_button'])
def test_default_eight_uses_native_useful_captures_without_count_changes(tmp_path, profile):
    workflow, backend = workflow_at(tmp_path)
    result = workflow.run(phone_values(profile=profile, default=True), require_human_review=True)
    manifest = assert_complete(result, 8, profile)
    assert result['request']['message_count'] == {'minimum': 8, 'maximum': 8}
    assert manifest['capture_count'] >= 1
    assert len(backend.generations) == 1
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))


@pytest.mark.parametrize('profile', ['iphone_island', 'android_gesture'])
def test_confirmed_long_phone_chat_retains_exact_messages_and_authorization(tmp_path, profile):
    workflow, backend = workflow_at(tmp_path)
    request = phone_values(21, profile=profile, job_id='JOB_M3_LONG')
    pending = workflow.run(request)
    assert pending['status'] == 'confirmation_required' and pending['selected_counts'] == [21]
    assert not backend.calls and not backend.generations
    assert not list(Path(workflow.settings.data_dir).rglob('*.png'))
    restarted, fresh = workflow_at(tmp_path)
    result = restarted.confirm_count(pending['confirmation_id'], pending['fingerprint'])
    manifest = assert_complete(result, 21, profile)
    assert manifest['capture_count'] > 1
    assert result['message_confirmation']['confirmation_id'] == pending['confirmation_id']
    assert result['message_confirmation']['selected_count'] == 21
    assert [item['text'] for item in result['content']['messages']] == [item['text'] for item in fresh.reviews[-1]['content']['messages']]
    assert [item['message_id'] for item in manifest['messages']] == [f'chat_{index}' for index in range(1, 22)]
    before = {item['path']: Path(item['path']).read_bytes() for item in result['artifacts']}
    assert restarted.resume_count(pending['confirmation_id']) == result
    assert all(Path(path).read_bytes() == raw for path, raw in before.items())
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))


@pytest.mark.parametrize('profile', ['iphone_island', 'android_gesture'])
def test_oversized_single_bubble_retains_all_lines_and_original_text(tmp_path, profile):
    workflow, backend = workflow_at(tmp_path, oversized=True)
    result = workflow.run(phone_values(1, profile=profile, oversized=True), require_human_review=True)
    manifest = assert_complete(result, 1, profile)
    assert manifest['capture_count'] > 1
    assert result['content']['messages'] == backend.reviews[-1]['content']['messages']
    assert all(item['overlap'] <= manifest['content_pane']['height'] * .15 + .1 for item in result['artifacts'][1:])


def test_phone_capture_limit_quarantines_complete_source_without_partial_images(tmp_path):
    workflow, backend = workflow_at(tmp_path, max_captures=1)
    pending = workflow.run(phone_values(21, job_id='JOB_M3_LIMIT'))
    result = workflow.confirm_count(pending['confirmation_id'], pending['fingerprint'])
    assert result['status'] == 'quarantined'
    assert 'limit 1' in result['error'] and ('requires' in result['error'] or 'minimum' in result['error'])
    assert len(result['content']['messages']) == result['turn_plan']['bubble_count'] == 21
    assert result['artifacts'] == [] and 'capture_manifest' not in result
    assert not list(Path(workflow.settings.data_dir).rglob('*.png'))
    assert not list(Path(workflow.settings.data_dir).rglob('*.capture-set'))
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))


def test_quantity_and_exact_useful_capture_count_remain_independent(tmp_path):
    baseline, _ = workflow_at(tmp_path / 'baseline')
    first = baseline.run(phone_values(default=True), require_human_review=True)
    count = assert_complete(first, 8, 'iphone_island')['capture_count']
    workflow, backend = workflow_at(tmp_path / 'batch')
    results = workflow.run_batch(phone_values(default=True, quantity=2, capture_count=count), require_human_review=True)
    assert len(results) == 2
    for result in results:
        assert assert_complete(result, 8, 'iphone_island')['capture_count'] == count
    assert len(backend.generations) == 2
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))


@pytest.mark.parametrize('count,capture_count', [(21, 1), (1, 3)])
def test_impossible_exact_capture_count_never_truncates_source(tmp_path, count, capture_count):
    workflow, backend = workflow_at(tmp_path)
    result = workflow.run(phone_values(count, capture_count=capture_count))
    if count > 20:
        assert result['status'] == 'confirmation_required'
        result = workflow.confirm_count(result['confirmation_id'], result['fingerprint'])
    assert result['status'] == 'quarantined'
    assert 'capture_count' in result['error'] and ('minimum' in result['error'] or 'useful' in result['error'])
    assert len(result['content']['messages']) == count
    assert result['content']['messages'] == backend.reviews[-1]['content']['messages']
    assert result['artifacts'] == [] and 'capture_manifest' not in result
    assert not list(Path(workflow.settings.data_dir).rglob('*.png'))
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))


def test_workflow_rejects_renderer_message_binding_mismatch(tmp_path):
    from synthdoc.rendering import render_local

    workflow, backend = workflow_at(tmp_path)
    def changed_receipt(*args, **kwargs):
        result = render_local(*args, **kwargs)
        result['capture_manifest']['manifest']['messages'][0]['text_sha256'] = '0' * 64
        return result
    workflow.renderer = changed_receipt
    result = workflow.run(phone_values(default=True), require_human_review=True)
    assert result['status'] == 'quarantined'
    assert 'preserve the selected messages' in result['error']
    assert len(result['content']['messages']) == 8
    assert result['artifacts'] == [] and 'capture_manifest' not in result
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))
