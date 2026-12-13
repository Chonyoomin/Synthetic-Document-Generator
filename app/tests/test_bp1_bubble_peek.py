import json
from pathlib import Path

import pytest

from m3_phone_helpers import phone_values
from synthdoc.phone_profiles import phone_device
from synthdoc.phone_rendering import bubble_peeks, render_phone_set
from test_m3_phone_workflow import assert_complete, workflow_at
from test_phone_pages import content


def test_peek_selection_requires_real_next_message_and_advancing_continuation():
    blocks = [dict(id='message-a', top=0, bottom=50), dict(id='message-b', top=80, bottom=140)]
    lines = [dict(id='a', block='message-a'), dict(id='b', block='message-b')]
    offsets = [dict(offset=0, line_ids=['a']), dict(offset=80, line_ids=['b'])]
    selected = bubble_peeks(offsets, lines, blocks, 100)
    assert selected == [[dict(block_id='message-b', message_id='b', top=80, bottom=140,
                             visible_height=20, next_page_index=2, next_scroll_offset=80)], []]
    assert bubble_peeks(offsets[:1], lines, blocks, 100) == [[]]
    offsets[1]['offset'] = 140
    with pytest.raises(ValueError, match='continuation'):
        bubble_peeks(offsets, lines, blocks, 100)


@pytest.mark.parametrize('profile,theme', [('iphone_island', 'light'), ('iphone_notch', 'dark')])
def test_fifteen_message_workflow_peeks_continue_with_complete_native_coverage(tmp_path, profile, theme):
    workflow, backend = workflow_at(tmp_path / 'workflow')
    rendered_inputs = []
    original_renderer = workflow.renderer
    def capture_input(source, *args, **kwargs):
        rendered_inputs.append(source)
        return original_renderer(source, *args, **kwargs)
    workflow.renderer = capture_input
    result = workflow.run(phone_values(15, profile=profile, theme=theme))
    manifest = assert_complete(result, 15, profile)
    assert manifest['bubble_peek_version'] == 1
    captures = [item for item in result['artifacts'] if item['role'] == 'capture']
    assert len(captures) > 1
    assert all(item['bubble_peeks'] for item in captures[:-1])
    assert captures[-1]['bubble_peeks'] == []
    height = manifest['content_pane']['height']
    ids = {item['message_id'] for item in manifest['messages']}
    for index, item in enumerate(captures[:-1]):
        for peek in item['bubble_peeks']:
            assert peek['message_id'] in ids
            geometry = next(row for row in item['natural_bubble_geometry'] if row['block_id'] == peek['block_id'])
            assert geometry['visibility'] == 'visible' and geometry['clip_path'] == 'none'
            assert 4 < height - geometry['top'] < geometry['bottom'] - geometry['top']
            assert peek['block_id'] not in item['masked_blocks']
            following = captures[index + 1]
            assert peek['message_id'] in following['continuing_peek_ids']
            resumed = next(row for row in following['natural_bubble_geometry'] if row['block_id'] == peek['block_id'])
            assert resumed['message_id'] == geometry['message_id'] and resumed['visibility'] == 'visible'
            assert resumed['top'] < height and resumed['bottom'] > 0
            assert following['scroll_offset'] > item['scroll_offset']
    replay = render_phone_set(rendered_inputs[0], 'messaging', tmp_path / 'replay.png', phone_device(profile),
                              platform='imessage', theme=theme, language=result['request']['language'], captured_at=result['request']['captured_at'],
                              capture_count=len(captures))
    assert [(item['scroll_offset'], item['sha256']) for item in replay['artifacts']] == [
        (item['scroll_offset'], item['sha256']) for item in captures]
    assert len(backend.generations) == 1
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))
    for name, options in [('too_few', dict(capture_count=1)), ('limit', dict(max_captures=1)),
                          ('too_many', dict(capture_count=24))]:
        with pytest.raises(ValueError, match='capture|limit|useful'):
            render_phone_set(result['content'], 'messaging', tmp_path / name / 'capture.png', phone_device(profile),
                             platform='imessage', theme=theme, **options)
        assert not list((tmp_path / name).rglob('*.png'))


@pytest.mark.parametrize('profile,count,words', [('android_gesture', 15, 1), ('iphone_island', 1, 1),
                                               ('iphone_island', 1, 100)])
def test_outside_peek_scope_keeps_existing_masks_and_source(tmp_path, profile, count, words):
    source = content(count, words)
    before = json.dumps(source, sort_keys=True)
    result = render_phone_set(source, 'messaging', tmp_path / 'capture.png', phone_device(profile), platform='whatsapp')
    manifest = result['capture_manifest']['manifest']
    assert json.dumps(source, sort_keys=True) == before
    assert not any(item.get('bubble_peeks') for item in result['artifacts'])
    if profile.startswith('android') or manifest['capture_count'] == 1:
        assert 'bubble_peek_version' not in manifest
        assert all('natural_bubble_geometry' not in item for item in result['artifacts'])
    assert {line['id'] for line in manifest['lines']} == {line for item in result['artifacts'] for line in item['coverage']}


@pytest.mark.parametrize('extra', [
    ' Please leave the blue folder near the window for our gathering later today. Set the chairs beside the empty shelves.',
    ' Please leave the blue folder near the window for our gathering later today. Set the chairs beside the quiet shelves.',
])
def test_gap_wrapping_selects_useful_peek_offsets_and_exact_replay(tmp_path, extra):
    from m3_phone_helpers import NativeChatBackend
    class GapBackend(NativeChatBackend):
        def invoke(self, *args, **kwargs):
            result = super().invoke(*args, **kwargs)
            if args[2].__name__ == 'Content':
                result.data['messages'][0]['text'] += extra
            return result
    workflow, _ = workflow_at(tmp_path / 'workflow')
    workflow.backend = GapBackend()
    inputs = []
    renderer = workflow.renderer
    def record(source, *args, **kwargs):
        inputs.append(source)
        return renderer(source, *args, **kwargs)
    workflow.renderer = record
    request = phone_values(15)
    request['target_words'] += len(extra.split())
    result = workflow.run(request)
    manifest = assert_complete(result, 15, 'iphone_island')
    captures = result['artifacts']
    assert len(captures) == 2
    assert 0 < captures[0]['scroll_offset'] <= 10
    peek = captures[0]['bubble_peeks'][0]
    assert peek['message_id'] == 'chat_9' and peek['visible_height'] >= 6
    assert 'chat_9' in captures[1]['continuing_peek_ids']
    assert manifest['message_count'] == 15
    exact = render_phone_set(inputs[0], 'messaging', tmp_path / 'exact.png', phone_device('iphone_island'),
                             platform='imessage', language=result['request']['language'], capture_count=2,
                             captured_at=result['request']['captured_at'])
    assert [(item['scroll_offset'], item['sha256']) for item in exact['artifacts']] == [
        (item['scroll_offset'], item['sha256']) for item in captures]
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))


def test_infeasible_native_gap_reports_peek_conflict():
    from synthdoc.phone_pagination import iphone_peek_offsets
    blocks = [dict(id='message-a', top=0, bottom=95), dict(id='message-b', top=105, bottom=180)]
    lines = [dict(id='a', block='message-a', top=5, bottom=15), dict(id='b', block='message-b', top=110, bottom=120)]
    for count in [None, 2, 3]:
        with pytest.raises(ValueError, match='peek.*complete coverage'):
            iphone_peek_offsets(lines, blocks, 100, count)
