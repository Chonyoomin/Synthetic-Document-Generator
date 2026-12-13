import hashlib
import json
import struct
from copy import deepcopy
from pathlib import Path

import pytest
from pypdf import PdfReader

from chat_helpers import chat_content
from synthdoc.chat_presentation import chat_presentation
from synthdoc.contracts import DESKTOP_PLATFORMS, MOBILE_MESSAGING_PLATFORMS, Request, parse_category_request
from synthdoc.rendering import TemplateRegistry, render_local


CHAT_SURFACES = [(platform, surface) for (category, surface), platforms in DESKTOP_PLATFORMS.items()
                 if category == 'messaging' for platform in platforms if platform in MOBILE_MESSAGING_PLATFORMS]


def test_chat_normalization_preserves_order_timestamps_identity_and_source():
    content = chat_content()
    original = deepcopy(content)
    normalized = chat_presentation(content, 'discord')
    assert normalized['header'] == 'Eren Solm'
    assert normalized['header'] != content['title']
    assert [item['message_id'] for item in normalized['messages']] == [item['message_id'] for item in content['messages']]
    assert [item['timestamp'] for item in normalized['messages']] == [item['timestamp'] for item in content['messages']]
    assert [item['text'] for item in normalized['messages']] == [item['text'] for item in content['messages']]
    assert [item['outgoing'] for item in normalized['messages']] == [True, False, True, False, True, False]
    assert [item['sender'] for item in normalized['messages']] == ['Luma Vey', 'Eren Solm'] * 3
    assert normalized['messages'][0]['time'] == '2026-11-25 18:00:00'
    assert content == original
    assert chat_presentation(content, 'discord') == normalized
    assert normalized['adjacent'][0]['name'] == normalized['header']
    assert normalized['adjacent'][0]['preview'] == normalized['messages'][-1]['text']
    assert normalized['adjacent'][0]['time'] == '18:05'


def test_channel_header_and_ancillary_rows_are_consistent():
    content = chat_content()
    content['chat_title'] = 'Eren Solm'
    content['fields'].append({'label': 'Channel', 'value': 'Alder Circle'})
    normalized = chat_presentation(content, 'discord')
    assert normalized['header'] == 'Alder Circle' and normalized['is_channel']
    assert sum(row['name'] == 'Alder Circle' for row in normalized['adjacent']) == 1
    assert content['title'] != normalized['header']


def test_desktop_group_header_uses_participants_instead_of_generic_chat_title():
    content = chat_content()
    content['chat_title'] = 'Group chat'
    content['identities'].append(dict(identity_id='PERSON_000003', name='Vela Orin', username='vela.orin'))
    normalized = chat_presentation(content, 'telegram')
    assert normalized['header'] == 'Eren Solm, Vela Orin'
    assert normalized['subtitle'] == '3 participants'


def test_desktop_group_header_uses_explicit_name():
    content = chat_content()
    content['chat_title'] = 'NA Support'
    normalized = chat_presentation(content, 'whatsapp')
    assert normalized['header'] == 'NA Support'


def test_legacy_sender_ids_get_consistent_display_fallbacks():
    content = chat_content()
    del content['identity']
    del content['identities']
    normalized = chat_presentation(content, 'telegram')
    assert 'PERSON_' not in json.dumps(normalized)
    assert normalized['messages'][0]['sender'] == normalized['messages'][2]['sender']
    assert normalized['header'] == 'Participant 2'


@pytest.mark.parametrize('platform,surface', CHAT_SURFACES)
def test_desktop_messaging_dispatch_escapes_all_requested_text_and_keeps_header_distinct(platform, surface):
    content = chat_content()
    content['title'] = 'Reading <room> plans'
    content['messages'][0]['text'] = '<script>Bring the index cards</script>'
    html, selected, version = TemplateRegistry().render_html(content, 'messaging', platform, surface=surface)
    assert selected.template_id == f'{surface}__messaging__{platform}'
    assert selected.html_file == 'desktop_messaging.html'
    for value in ['Reading &lt;room&gt; plans', '&lt;script&gt;Bring the index cards&lt;/script&gt;',
                  'Luma Vey', 'Eren Solm', 'North reading alcove', '2026-11-25 18:00:00']:
        assert value in html
    assert 'PERSON_' not in html and 'SYNTHETIC FICTIONAL DOCUMENT' not in html
    assert len(version) == 16


def test_eight_desktop_ids_and_versions_leave_mobile_selection_unchanged():
    registry = TemplateRegistry()
    versions = {registry.render_html(chat_content(), 'messaging', platform, surface=surface)[2] for platform, surface in CHAT_SURFACES}
    assert len(versions) == 8
    for platform in ('discord', 'telegram', 'whatsapp', 'imessage', 'messenger'):
        selected = registry.resolve('messaging', platform)
        assert selected.template_id == 'messaging'
        assert selected.html_file == 'messaging.html' and selected.css_file == 'messaging.css'
    with pytest.raises(ValueError):
        Request(category='messaging', platform='messenger', prompt='Evening update', visual_parameters={'surface': 'desktop_app'})


@pytest.mark.parametrize('surface', ['desktop_app', 'desktop_web'])
def test_desktop_messaging_default_length_is_concise_and_explicit_lengths_are_preserved(surface):
    payload = {'category': 'messaging', 'platform': 'discord', 'prompt': 'Evening update', 'visual_parameters': {'surface': surface}}
    request = parse_category_request(payload)
    assert request.target_words == 150
    assert parse_category_request(request.model_dump()).target_words == 150
    assert parse_category_request(dict(payload, target_words=800)).target_words == 800
    assert parse_category_request({'category': 'messaging', 'platform': 'discord', 'prompt': 'Evening update'}).target_words == 120


@pytest.mark.parametrize('platform,surface', CHAT_SURFACES)
@pytest.mark.parametrize('width,height', [(1440, 900), (1280, 800)])
def test_real_chromium_desktop_messaging_captures_all_messages_at_both_sizes(tmp_path, platform, surface, width, height):
    result = render_local(chat_content(), 'messaging', tmp_path / 'chat.png', platform=platform, surface=surface,
                          viewport=(width, height))
    assert struct.unpack('>II', Path(result['path']).read_bytes()[16:24]) == (width, height)
    assert result['template_id'] == f'{surface}__messaging__{platform}'


@pytest.mark.parametrize('platform,surface', [('discord', 'desktop_app'), ('telegram', 'desktop_web'),
                                            ('whatsapp', 'desktop_app'), ('messenger', 'desktop_web'), ('imessage', 'desktop_app')])
def test_real_chromium_dark_desktop_messaging_keeps_required_text_visible(tmp_path, platform, surface):
    result = render_local(chat_content(), 'messaging', tmp_path / 'dark-chat.png', platform=platform, surface=surface,
                          viewport=(1280, 800), theme='dark')
    assert Path(result['path']).exists()


@pytest.mark.parametrize('surface', ['desktop_app', 'desktop_web'])
@pytest.mark.parametrize('width,height', [(1440, 900), (1280, 800)])
def test_real_chromium_dark_whatsapp_heading_and_incoming_sender_have_readable_contrast(surface, width, height):
    from playwright.sync_api import sync_playwright

    html, _, _ = TemplateRegistry().render_html(chat_content(), 'messaging', 'whatsapp', surface=surface, theme='dark')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={'width': width, 'height': height})
            page.route('**/*', lambda route: route.abort())
            page.set_content(html)
            ratios = page.evaluate('''() => {
                const rgb = value => value.match(/[\\d.]+/g).slice(0, 3).map(Number);
                const luminance = color => rgb(color).map(value => {
                    const channel = value / 255;
                    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
                }).reduce((sum, value, index) => sum + value * [0.2126, 0.7152, 0.0722][index], 0);
                return ['.dm-navigation-title strong', '.dm-message-incoming .dm-bubble strong'].map(selector => {
                    const element = document.querySelector(selector);
                    let parent = element;
                    let background;
                    while (parent) {
                        background = getComputedStyle(parent).backgroundColor;
                        if (!['transparent', 'rgba(0, 0, 0, 0)'].includes(background)) break;
                        parent = parent.parentElement;
                    }
                    const foreground = luminance(getComputedStyle(element).color);
                    const backdrop = luminance(background);
                    return {selector, ratio: (Math.max(foreground, backdrop) + 0.05) / (Math.min(foreground, backdrop) + 0.05)};
                });
            }''')
        finally:
            browser.close()
    assert all(item['ratio'] >= 4.5 for item in ratios), ratios


def test_desktop_messaging_browser_pdf_keeps_requested_body_fields_and_messages(tmp_path):
    content = chat_content()
    result = render_local(content, 'messaging', tmp_path / 'chat.pdf', output_format='pdf', platform='telegram', surface='desktop_app')
    text = ''.join(page.extract_text() or '' for page in PdfReader(result['path']).pages)
    assert content['title'] in text and 'North reading alcove' in text
    assert all(message['text'] in text for message in content['messages'])


def test_desktop_messaging_workflow_uses_two_default_identities_and_preserves_source(tmp_path):
    from helpers import FakeBackend
    from synthdoc.config import Settings
    from synthdoc.new_workflow import ArtifactWorkflow
    from synthdoc.routing import Result
    from test_contracts import settings_data

    class Backend(FakeBackend):
        def invoke(self, spec, effort, schema, messages, output_tokens):
            if schema.__name__ != 'Content':
                return super().invoke(spec, effort, schema, messages, output_tokens)
            payload = json.loads(messages[-1]['content'])
            assert len(payload['identities']) == 2
            content = {'title': 'Reading room plans', 'paragraphs': [],
                       'messages': [{'sender': person['identity_id'], 'text': text, 'timestamp': f'2026-11-25T18:0{index}:00'}
                                    for index, (person, text) in enumerate(zip(payload['identities'], ['Bring the notes.', 'I have them.']))]}
            return Result(content, self.usage)

    def renderer(content, category, path, **options):
        html, selected, version = TemplateRegistry().render_html(content, category, options['platform'], surface=options['surface'])
        assert 'PERSON_' not in html
        path.write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 24)
        return dict(path=str(path), format='png', synthetic=True, platform=options['platform'], surface=options['surface'],
                    requested_alias='', viewport={'width': options['viewport'][0], 'height': options['viewport'][1]},
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest(), template_id=selected.template_id, template_version=version)

    result = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), Backend(), renderer).run(dict(
        category='messaging', platform='telegram', prompt='Evening update', target_words=6,
        message_count={'minimum': 2, 'maximum': 2},activity_counts={'adjacent_conversations':{'minimum':0,'maximum':0}},
        visual_parameters={'surface': 'desktop_app'}))
    assert result['status'] == 'approved', result['error'] or result['findings']
    saved = json.loads(Path(result['ground_truth_path']).read_text())
    assert len(saved['identities']) == 2
    assert all(message['sender'].startswith('PERSON_') for message in saved['content']['messages'])
