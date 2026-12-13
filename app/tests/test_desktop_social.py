import re
import shutil
import struct
from copy import deepcopy
from pathlib import Path

import pytest
from pypdf import PdfReader

from social_helpers import desktop_social_content
from synthdoc.contracts import parse_category_request
from synthdoc.rendering import TemplateRegistry, render_local
from synthdoc.social_presentation import social_presentation


PLATFORMS = [('social_media', 'reddit'), ('social_media', 'instagram'), ('social_media', 'x'),
             ('video_platform', 'youtube_comments'), ('video_platform', 'livestream_chat')]


def test_social_reply_handles_are_normalized_without_mutating_source():
    content = desktop_social_content()
    original = deepcopy(content)
    presentation = social_presentation(content, 'reddit')
    assert [message['message_id'] for message in presentation['thread']] == ['first', 'third', 'fourth', 'second']
    assert [message['message_id'] for message in presentation['messages']] == ['first', 'second', 'third', 'fourth']
    assert presentation['messages'][2]['parent_handle'] == '@luma_vey'
    assert presentation['messages'][3]['parent_handle'] == '@eren_solm'
    assert presentation['messages'][3]['depth'] == 2
    assert content == original


@pytest.mark.parametrize('category,platform', PLATFORMS)
def test_desktop_social_dispatch_preserves_escaped_text_metadata_and_relationships(category, platform):
    content = desktop_social_content(platform)
    content['title'] += ' <east>'
    content['messages'][0]['text'] += ' <script>notes</script>'
    html, selected, version = TemplateRegistry().render_html(content, category, platform, surface='desktop_web')
    assert selected.template_id == f'desktop_web__{category}__{platform}'
    assert selected.html_file == f'desktop_{platform}.html'
    assert len(version) == 16
    for value in ['Evening archive plans &lt;east&gt;', 'The reading circle will compare the new catalogue notes after six.',
                  'Meeting place', 'North reading alcove', 'West study wing', 'Atrium pages', 'Luma Vey',
                  'Eren Solm', '&lt;script&gt;notes&lt;/script&gt;', '2026-11-25T18:00:00']:
        assert value in html
    for message in content['messages']:
        assert message['timestamp'] in html
    for count in ('likes', 'comments', 'shares', 'views'):
        marked = re.search(r'<(?P<tag>\w+)[^>]*data-required="' + count + r'"[^>]*>(.*?)</(?P=tag)>', html, re.S)
        assert marked and re.search(r'\b' + str(content['social'][count]) + r'\b', re.sub(r'<[^>]+>', '', marked.group(2)))
    assert 'PERSON_' not in html and 'SYNTHETIC FICTIONAL DOCUMENT' not in html
    assert '<script>' not in html
    assert re.findall(r'data-message-id="([^"]+)"', html) == (
        ['first', 'second', 'third', 'fourth'] if platform == 'livestream_chat' else ['first', 'third', 'fourth', 'second'])
    if platform != 'livestream_chat':
        assert 'data-parent-id="first"' in html and 'data-parent-id="third"' in html


@pytest.mark.parametrize('category,platform', PLATFORMS)
def test_desktop_social_legacy_content_uses_complete_nonnullable_defaults(category, platform):
    content = dict(title='Archive notes', paragraphs=['Bring a journal.'],
                   fields=[dict(label='Place', value='North desk')],
                   messages=[dict(sender='PERSON_000001', text='The room is ready.')])
    html, _, _ = TemplateRegistry().render_html(content, category, platform, surface='desktop_web')
    for value in ['Archive notes', 'Bring a journal.', 'North desk', 'The room is ready.']:
        assert value in html
    assert 'None' not in html and 'PERSON_' not in html


def test_five_desktop_social_versions_are_distinct_and_mobile_ids_are_unchanged(tmp_path):
    registry = TemplateRegistry()
    versions = set()
    for category, platform in PLATFORMS:
        versions.add(registry.fingerprint(category, platform, surface='desktop_web'))
        mobile = registry.resolve(category, platform)
        assert mobile.template_id == platform and mobile.html_file == f'{platform}.html'
    assert len(versions) == 5
    shutil.copytree(registry.root, tmp_path / 'templates')
    copied = TemplateRegistry(tmp_path / 'templates')
    before = copied.fingerprint('social_media', 'reddit', surface='desktop_web')
    shared = copied.root / 'desktop_social.css'
    shared.write_text(shared.read_text() + '\nbody{letter-spacing:.01px}\n')
    assert copied.fingerprint('social_media', 'reddit', surface='desktop_web') != before


@pytest.mark.parametrize('platform', ['youtube_comments', 'livestream_chat'])
def test_desktop_video_alias_preserves_template_and_html(platform):
    registry = TemplateRegistry()
    content = desktop_social_content(platform)
    canonical = registry.render_html(content, 'video_platform', platform, surface='desktop_web')
    alias = registry.render_html(content, 'video_comments', platform, surface='desktop_web')
    assert canonical == alias


@pytest.mark.parametrize('category,platform', PLATFORMS)
def test_authored_desktop_social_templates_override_only_the_matching_surface(tmp_path, category, platform):
    from helpers import FakeBackend
    from synthdoc.config import Settings
    from synthdoc.new_workflow import ArtifactWorkflow
    from synthdoc.template_authoring import author_template
    from test_contracts import settings_data
    from test_desktop_templates import DESKTOP_HTML
    from test_template_authoring import Backend, spec

    settings = Settings.model_validate(settings_data(tmp_path))
    authored = author_template(spec(), category, platform, 'Evening archive conversation',
                               Path(settings.data_dir) / 'templates', backend=Backend(DESKTOP_HTML), surface='desktop_web')
    workflow = ArtifactWorkflow(settings, FakeBackend())
    registry = workflow._template_registry(category, platform, surface='desktop_web')
    assert registry.resolve(category, platform, 'desktop_web').template_id == f'{category}/{platform}/desktop_web/{authored["version"]}'
    assert workflow._template_registry(category, platform) is None


@pytest.mark.parametrize('mode', ['Top chat', 'Live chat'])
def test_desktop_livestream_keeps_all_supplied_messages_in_source_order(mode):
    content = desktop_social_content('livestream_chat')
    content['social']['chat_mode'] = mode
    html, _, _ = TemplateRegistry().render_html(content, 'video_platform', 'livestream_chat', surface='desktop_web')
    assert mode in html
    assert re.findall(r'data-message-id="([^"]+)"', html) == ['first', 'second', 'third', 'fourth']


@pytest.mark.parametrize('category,platform', PLATFORMS)
def test_desktop_social_omitted_length_is_concise_with_mobile_and_explicit_lengths_preserved(category, platform):
    payload = dict(category=category, platform=platform, prompt='Evening archive plans')
    assert parse_category_request(payload).target_words == 800
    payload['visual_parameters'] = {'surface': 'desktop_web'}
    request = parse_category_request(payload)
    assert request.target_words == 150
    assert parse_category_request(request.model_dump()).target_words == 150
    assert parse_category_request(dict(payload, target_words=800)).target_words == 800


@pytest.mark.parametrize('category,platform', PLATFORMS)
@pytest.mark.parametrize('width,height', [(1440, 900), (1280, 800)])
@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_real_chromium_desktop_social_captures_all_requested_text(tmp_path, category, platform, width, height, theme):
    result = render_local(desktop_social_content(platform), category, tmp_path / 'social.png', platform=platform,
                          surface='desktop_web', viewport=(width, height), theme=theme)
    assert struct.unpack('>II', Path(result['path']).read_bytes()[16:24]) == (width, height)
    assert result['template_id'] == f'desktop_web__{category}__{platform}'


@pytest.mark.parametrize('category,platform', [('social_media', 'instagram'), ('video_platform', 'livestream_chat')])
def test_real_chromium_desktop_social_rejects_requested_text_that_cannot_fit(tmp_path, category, platform):
    content = desktop_social_content(platform)
    content['messages'][0]['text'] = 'The archive conversation continues with detailed catalogue notes. ' * 150
    output = tmp_path / 'oversized.png'
    with pytest.raises(ValueError, match='clipped|overflows'):
        render_local(content, category, output, platform=platform, surface='desktop_web', viewport=(1280, 800))
    assert not output.exists()


@pytest.mark.parametrize('category,platform', PLATFORMS)
@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_real_chromium_desktop_social_required_text_has_readable_contrast(category, platform, theme):
    from playwright.sync_api import sync_playwright

    html, _, _ = TemplateRegistry().render_html(desktop_social_content(platform), category, platform,
                                               surface='desktop_web', theme=theme)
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
                        if (!node.textContent.trim()) continue;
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


@pytest.mark.parametrize('category,platform', PLATFORMS)
def test_desktop_social_browser_pdf_preserves_body_fields_and_all_comments(tmp_path, category, platform):
    content = desktop_social_content(platform)
    result = render_local(content, category, tmp_path / 'social.pdf', output_format='pdf', platform=platform,
                          surface='desktop_web')
    text = ''.join(page.extract_text() or '' for page in PdfReader(result['path']).pages)
    assert content['title'] in text and 'North reading alcove' in text and 'West study wing' in text
    assert all(message['text'] in text for message in content['messages'])
