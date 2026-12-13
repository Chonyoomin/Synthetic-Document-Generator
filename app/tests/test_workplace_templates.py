import re
import struct
from copy import deepcopy
from pathlib import Path

import pytest

from workplace_helpers import workplace_content
from synthdoc.chat_presentation import chat_presentation
from synthdoc.rendering import TemplateRegistry, render_local


PLATFORMS = ['slack', 'microsoft_teams', 'discord']


@pytest.mark.parametrize('field', ['Workspace', 'Team', 'workspace'])
def test_workspace_names_and_channel_headers_preserve_source_and_participants(field):
    content = workplace_content(True, field)
    original = deepcopy(content)
    chat = chat_presentation(content, 'slack')
    assert chat['workspace'] == chat['server'] == 'Alder Archive Circle'
    assert chat['header'] == 'reading-room' and chat['is_channel']
    assert len(chat['participants']) == 2
    assert content == original
    assert [item['text'] for item in chat['messages']] == [item['text'] for item in content['messages']]


@pytest.mark.parametrize('platform', PLATFORMS)
@pytest.mark.parametrize('channel', [False, True])
def test_workplace_markup_has_platform_navigation_and_complete_escaped_content(platform, channel):
    content = workplace_content(channel)
    content['messages'][0]['text'] += ' <script>notes</script>'
    html, spec, version = TemplateRegistry().render_html(content, 'messaging', platform, surface='desktop_app')
    expected_template = 'desktop_messaging.html' if platform == 'discord' else f'desktop_{platform}.html'
    assert spec.html_file == expected_template and spec.template_id == f'desktop_app__messaging__{platform}'
    assert len(version) == 16
    header = re.search(r'data-required="conversation-header"[^>]*>(.*?)</', html, re.S)
    assert header and ('reading-room' if channel else 'Eren Solm') in header.group(1)
    assert content['title'] not in header.group(1)
    for value in [content['title'], content['paragraphs'][0], 'North reading alcove', 'Alder Archive Circle',
                  'Luma Vey', 'Eren Solm', '&lt;script&gt;notes&lt;/script&gt;']:
        assert value in html
    assert re.findall(r'data-message-id="([^"]+)"', html) == [message['message_id'] for message in content['messages']]
    for message in content['messages']:
        assert message['timestamp'].replace('T', ' ') in html
    assert 'PERSON_' not in html and 'SYNTHETIC FICTIONAL DOCUMENT' not in html
    assert '<script>' not in html and 'https://' not in html and 'http://' not in html
    if platform == 'slack':
        assert 'Channels' in html and 'Direct messages' in html
    elif platform == 'microsoft_teams':
        assert 'Favorites' in html and 'Chats' in html and 'Teams and channels' in html
    else:
        assert 'dm-server-rail' in html and ('CHANNELS' if channel else 'DIRECT MESSAGES') in html


def test_workplace_platform_templates_and_versions_are_distinct():
    registry = TemplateRegistry()
    assert len({registry.fingerprint('messaging', platform, 'desktop_app') for platform in PLATFORMS}) == 3
    assert registry.resolve('messaging', 'slack', 'desktop_app').html_file != registry.resolve('messaging', 'microsoft_teams', 'desktop_app').html_file


@pytest.mark.parametrize('platform', ['slack', 'microsoft_teams'])
def test_selected_channel_is_absent_from_direct_chat_navigation(platform):
    html, _, _ = TemplateRegistry().render_html(workplace_content(True), 'messaging', platform, surface='desktop_app')
    if platform == 'slack':
        direct_chats = html.split('Direct messages', 1)[1].split('ws-slack-sidebar-foot', 1)[0]
    else:
        direct_chats = html.split('Favorites', 1)[1].split('Teams and channels', 1)[0]
    assert 'reading-room' not in direct_chats
    assert html.count('data-required="selected-channel"') == 1


@pytest.mark.parametrize('platform', PLATFORMS)
@pytest.mark.parametrize('channel', [False, True])
@pytest.mark.parametrize('width,height', [(1440, 900), (1280, 800)])
@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_real_chromium_workplace_six_messages_fit_both_sizes_and_themes(tmp_path, platform, channel, width, height, theme):
    result = render_local(workplace_content(channel), 'messaging', tmp_path / 'workplace.png', platform=platform,
                          surface='desktop_app', viewport=(width, height), theme=theme)
    assert struct.unpack('>II', Path(result['path']).read_bytes()[16:24]) == (width, height)
    assert result['template_id'] == f'desktop_app__messaging__{platform}'


@pytest.mark.parametrize('platform', PLATFORMS)
@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_real_chromium_workplace_oversized_message_is_rejected(tmp_path, platform, theme):
    content = workplace_content(True)
    content['messages'][0]['text'] = 'The archive team compares the reading room notes. ' * 150
    path = tmp_path / 'oversized.png'
    with pytest.raises(ValueError, match='clipped|overflows'):
        render_local(content, 'messaging', path, platform=platform, surface='desktop_app', viewport=(1280, 800), theme=theme)
    assert not path.exists()


@pytest.mark.parametrize('platform', PLATFORMS)
@pytest.mark.parametrize('channel', [False, True])
@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_real_chromium_workplace_required_text_contrast(platform, channel, theme):
    from playwright.sync_api import sync_playwright

    html, _, _ = TemplateRegistry().render_html(workplace_content(channel), 'messaging', platform, surface='desktop_app', theme=theme)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={'width': 1280, 'height': 800})
            page.route('**/*', lambda route: route.abort())
            page.set_content(html)
            failures = page.evaluate('''() => {
                const rgb = value => value.match(/[\\d.]+/g).slice(0, 3).map(Number);
                const luminance = color => rgb(color).map(value => {
                    const channel = value / 255;
                    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
                }).reduce((sum, value, index) => sum + value * [0.2126, 0.7152, 0.0722][index], 0);
                const failures = [];
                for (const required of document.querySelectorAll('[data-required]')) {
                    const walker = document.createTreeWalker(required, NodeFilter.SHOW_TEXT);
                    let node;
                    while ((node = walker.nextNode())) {
                        if (!node.textContent.trim() || node.parentElement.closest('[aria-hidden="true"]')) continue;
                        let parent = node.parentElement;
                        let background;
                        while (parent) {
                            background = getComputedStyle(parent).backgroundColor;
                            if (!['transparent', 'rgba(0, 0, 0, 0)'].includes(background)) break;
                            parent = parent.parentElement;
                        }
                        const foreground = luminance(getComputedStyle(node.parentElement).color);
                        const backdrop = luminance(background);
                        const ratio = (Math.max(foreground, backdrop) + 0.05) / (Math.min(foreground, backdrop) + 0.05);
                        if (ratio < 4.5) failures.push({text: node.textContent.trim(), ratio});
                    }
                }
                return failures;
            }''')
        finally:
            browser.close()
    assert not failures, failures
