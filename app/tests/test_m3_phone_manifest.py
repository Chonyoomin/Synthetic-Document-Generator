import hashlib
from pathlib import Path

import pytest

from synthdoc.phone_profiles import phone_device
from synthdoc.phone_rendering import message_manifest, render_phone_set
from test_phone_pages import content


def test_message_manifest_preserves_order_ids_and_source_hashes():
    source = content(messages=2, words=1)
    source['messages'][1]['message_id'] = ''
    expected = message_manifest(source)
    assert [item['message_id'] for item in expected] == ['message-0', 'message_2']
    assert [item['sender'] for item in expected] == [item['sender'] for item in source['messages']]
    assert [item['timestamp'] for item in expected] == [item['timestamp'] for item in source['messages']]
    assert [item['text_sha256'] for item in expected] == [
        hashlib.sha256(item['text'].encode('utf-8')).hexdigest() for item in source['messages']]


@pytest.mark.parametrize('profile', ['iphone_island', 'android_gesture'])
@pytest.mark.parametrize('count,words', [(8, 1), (21, 1), (1, 100)])
def test_real_native_phone_manifest_preserves_messaging_source(tmp_path, profile, count, words):
    source = content(messages=count, words=words)
    device = phone_device(profile)
    result = render_phone_set(source, 'messaging', tmp_path / 'ART_000001.png', device,
                              platform='discord', theme='light')
    manifest = result['capture_manifest']['manifest']
    assert manifest['pagination_version'] == 2
    assert manifest['message_count'] == count
    assert manifest['messages'] == message_manifest(source)
    assert {block['id'] for block in manifest['blocks']} >= {
        'message-' + item['message_id'] for item in manifest['messages']}
    assert manifest['capture_count'] == len([item for item in result['artifacts'] if item['role'] == 'capture'])
    assert [item['scroll_offset'] for item in result['artifacts']] == sorted({
        item['scroll_offset'] for item in result['artifacts']})
    assert set(line['id'] for line in manifest['lines']) == {
        line for item in result['artifacts'] for line in item['coverage']}
    pane_height = manifest['content_pane']['height']
    fitting = {block['id'] for block in manifest['blocks']
               if block['bottom'] - block['top'] <= pane_height + .1}
    assert fitting <= {block_id for item in result['artifacts'] for block_id in item['block_ids']}
    for item in result['artifacts']:
        offset = item['scroll_offset']
        partial = {block['id'] for block in manifest['blocks']
                   if block['id'] in fitting and block['top'] < offset + pane_height
                   and block['bottom'] > offset and
                   (block['top'] < offset - .1 or block['bottom'] > offset + pane_height + .1)}
        natural = {entry['block_id'] for entry in item.get('natural_bubble_geometry', [])}
        assert partial - natural == set(item['masked_blocks'])
        assert not set(item['masked_blocks']) & set(item['block_ids'])
    assert all(item['pixel_dimensions'] == {'width': device.width * device.raster_scale,
                                            'height': device.height * device.raster_scale}
               for item in result['artifacts'])
    assert result['generation_audit']['network_requests'] == 0
    assert not list(Path(tmp_path).glob('.phone-*'))
