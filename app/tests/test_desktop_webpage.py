import hashlib
import json
import re
import struct
from copy import deepcopy
from pathlib import Path

import pytest
from pypdf import PdfReader

from webpage_helpers import webpage_content
from synthdoc.contracts import Content, WebpageContent, parse_category_request, validate_category_content
from synthdoc.rendering import TemplateRegistry, render_local
from synthdoc.webpage_presentation import webpage_presentation


VIEWS = ['article', 'landing_page', 'forum_thread', 'support_page']


def test_webpage_contract_roundtrip_and_normalization_preserve_source():
    raw = webpage_content()
    original = deepcopy(raw)
    metadata = WebpageContent.model_validate(dict(raw['webpage'], host='NOTES.ATRIUM.EXAMPLE'))
    assert metadata.host == 'notes.atrium.example'
    assert WebpageContent.model_validate_json(metadata.model_dump_json()) == metadata
    normalized = webpage_presentation(raw)
    assert normalized['author'] == 'Luma Vey'
    assert [message['sender'] for message in normalized['messages']] == ['Luma Vey', 'Eren Solm']
    assert normalized['thread'][1]['parent_sender'] == 'Luma Vey'
    assert normalized['thread'][1]['parent_id'] == 'first'
    assert normalized['thread'][1]['depth'] == 1
    assert raw == original


def test_webpage_unknown_identity_ids_get_consistent_display_names():
    raw = webpage_content()
    del raw['identities']
    raw['messages'][1]['sender'] = raw['messages'][0]['sender']
    normalized = webpage_presentation(raw)
    assert normalized['author'] == normalized['messages'][0]['sender'] == normalized['messages'][1]['sender']
    assert 'PERSON_' not in json.dumps(normalized)


@pytest.mark.parametrize('host', ['www.example', 'www.atrium.example', 'notes.west.atrium.example'])
def test_webpage_reserved_subdomains_are_valid_inert_addresses(host):
    raw = webpage_content()
    raw['webpage']['host'] = host
    assert webpage_presentation(raw)['host'] == host


@pytest.mark.parametrize('host', ['example.com', 'real.invalid', '.example', 'example', 'https://notes.example',
                                'notes.example/path', 'notes.example:443', 'user@notes.example', '127.0.0.1',
                                '-notes.example', 'notes-.example', 'notes..example', 'notes_example'])
def test_webpage_rejects_nonreserved_or_malformed_hosts(host):
    with pytest.raises(ValueError, match='(?i)host'):
        WebpageContent.model_validate(dict(webpage_content()['webpage'], host=host))


@pytest.mark.parametrize('updates', [
    {'site_name': ''}, {'site_name': 'a' * 81}, {'navigation': []}, {'navigation': ['a'] * 7},
    {'navigation': ['Home', 'home']}, {'navigation': ['a' * 33]},
    {'sections': [{'heading': 'Notes', 'paragraphs': ['a' * 601]}]},
    {'sections': [{'heading': 'Notes', 'paragraphs': ['Ready.']}] * 5},
    {'cards': [{'title': 'Notes', 'text': 'a' * 401}]}, {'cards': [{'title': 'Notes', 'text': 'Ready.'}] * 5},
    {'published_at': '2026-99-99'}, {'image': 'logo.png'}, {'html': '<p>Notes</p>'},
])
def test_webpage_metadata_is_bounded_and_has_no_markup_or_asset_fields(updates):
    with pytest.raises(ValueError):
        WebpageContent.model_validate(dict(webpage_content()['webpage'], **updates))


@pytest.mark.parametrize('unsafe', ['<script>alert(1)</script>', '<img src=x>', '&lt;b&gt;notes&lt;/b&gt;',
                                  'https://assets.invalid/image.png', '//assets.invalid/image.png',
                                  'www.actual.invalid', 'javascript:alert(1)', 'data:image/png;base64,AAAA',
                                  'body { color: red; }', 'url(logo.png)', '@import "style.css"',
                                  'window.location = "elsewhere"', 'function loadPage() {}', '![photo](image.png)',
                                  's3://bucket/asset.png', 'mailto:hello@actual.invalid', '() => 42', 'www.actual.example.com'])
def test_webpage_rejects_raw_markup_scripts_urls_and_assets_across_visible_text(unsafe):
    for location in ('title', 'paragraph', 'field', 'message', 'navigation', 'section', 'card'):
        raw = webpage_content()
        del raw['identities']
        if location == 'title':
            raw['title'] = unsafe
        elif location == 'paragraph':
            raw['paragraphs'][0] = unsafe
        elif location == 'field':
            raw['fields'][0]['value'] = unsafe
        elif location == 'message':
            raw['messages'][0]['text'] = unsafe
        elif location == 'navigation':
            raw['webpage']['navigation'][0] = unsafe
        elif location == 'section':
            raw['webpage']['sections'][0]['paragraphs'][0] = unsafe
        else:
            raw['webpage']['cards'][0]['text'] = unsafe
        with pytest.raises(ValueError):
            Content.model_validate(raw)


def test_webpage_missing_metadata_and_invalid_raw_render_fail_before_browser(tmp_path, monkeypatch):
    def browser(*args):
        raise AssertionError('Browser must not run for invalid webpage content')

    monkeypatch.setattr('synthdoc.rendering._browser_render', browser)
    request = parse_category_request(dict(category='webpage', platform='article', prompt='Archive notes'))
    with pytest.raises(ValueError, match='site name'):
        validate_category_content(request, Content(title='Notes', paragraphs=['Ready.']), [])
    for updates in ({'webpage': None}, {'title': '<iframe src="https://actual.invalid"></iframe>'}):
        with pytest.raises(ValueError):
            render_local(dict(webpage_content(), **updates), 'webpage', tmp_path / 'invalid.png', platform='article', surface='desktop_web')
    assert not (tmp_path / 'invalid.png').exists()


def test_webpage_plain_comparisons_and_punctuation_remain_valid():
    raw = webpage_content()
    raw['paragraphs'] = ['Data: 12 notes & 3 cards. We opened the window. The count is < 20.']
    normalized = webpage_presentation(raw)
    assert normalized['site_name'] == 'Atrium Notes'


def test_webpage_body_can_use_sections_and_cards_without_duplicate_primary_paragraphs():
    raw = webpage_content()
    for key in ('identities', 'paragraphs', 'fields', 'messages'):
        raw.pop(key)
    assert Content.model_validate(raw).webpage.sections


@pytest.mark.parametrize('view', VIEWS)
def test_webpage_view_dispatch_escapes_text_and_keeps_all_structured_content(view):
    raw = webpage_content()
    raw['title'] += ' & journals'
    raw['webpage']['cards'][0]['text'] += ' Bring "blue" cards.'
    html, selected, version = TemplateRegistry().render_html(raw, 'webpage', view, surface='desktop_web')
    assert selected.template_id == f'desktop_web__webpage__{view}'
    assert selected.html_file == f'desktop_{view}.html'
    assert len(version) == 16
    for text in ['Evening archive plans &amp; journals', 'North reading alcove', 'notes.atrium.example',
                 'Atrium Notes', 'Community', 'Evening schedule', 'Prepare', 'Afterward', 'Luma Vey', 'Eren Solm',
                 '2026-11-25T18:00:00', '2026-11-25T18:01:00', '2026-11-25T18:02:00',
                 'The reading table is ready.', 'I will bring the catalogue notes.',
                 'Bring the blue cards for the first discussion.', 'Return the index cards to the front desk.']:
        assert text in html
    assert 'PERSON_' not in html and 'SYNTHETIC FICTIONAL DOCUMENT' not in html
    assert 'https://' not in html and 'http://' not in html


def test_webpage_forum_keeps_replies_with_their_parent_and_exposes_the_relationship():
    raw = webpage_content()
    raw['messages'][1]['parent_id'] = ''
    raw['messages'].append(dict(message_id='third', parent_id='first', sender='PERSON_000002',
                                text='The first table has room.', timestamp='2026-11-25T18:03:00'))
    html, _, _ = TemplateRegistry().render_html(raw, 'webpage', 'forum_thread', surface='desktop_web')
    assert re.findall(r'data-message-id="([^"]+)"', html) == ['first', 'third', 'second']
    assert 'data-parent-id="first"' in html and 'Luma Vey' in html


def test_webpage_views_have_unique_versions_and_concise_default_length():
    registry = TemplateRegistry()
    versions = set()
    for view in VIEWS:
        versions.add(registry.fingerprint('webpage', view, 'desktop_web'))
        payload = dict(category='webpage', platform=view, prompt='Evening archive plans')
        request = parse_category_request(payload)
        assert request.target_words == 150
        assert parse_category_request(request.model_dump()).target_words == 150
        assert parse_category_request(dict(payload, target_words=800)).target_words == 800
    assert len(versions) == 4


@pytest.mark.parametrize('view', VIEWS)
@pytest.mark.parametrize('width,height', [(1440, 900), (1280, 800)])
@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_real_chromium_webpage_preserves_all_requested_text_at_both_sizes(tmp_path, view, width, height, theme):
    result = render_local(webpage_content(), 'webpage', tmp_path / 'webpage.png', platform=view, surface='desktop_web',
                          viewport=(width, height), theme=theme)
    assert struct.unpack('>II', Path(result['path']).read_bytes()[16:24]) == (width, height)
    assert result['template_id'] == f'desktop_web__webpage__{view}'


@pytest.mark.parametrize('view', VIEWS)
@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_real_chromium_webpage_required_text_has_readable_contrast(view, theme):
    from playwright.sync_api import sync_playwright

    html, _, _ = TemplateRegistry().render_html(webpage_content(), 'webpage', view, surface='desktop_web', theme=theme)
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


@pytest.mark.parametrize('view', VIEWS)
def test_webpage_browser_pdf_preserves_typed_metadata_and_body(tmp_path, view):
    raw = webpage_content()
    result = render_local(raw, 'webpage', tmp_path / 'webpage.pdf', output_format='pdf', platform=view, surface='desktop_web')
    text = re.sub(r'\s+', ' ', ''.join(page.extract_text() or '' for page in PdfReader(result['path']).pages))
    for value in [raw['title'], raw['webpage']['site_name'], raw['webpage']['host'], raw['webpage']['sections'][0]['heading'],
                  raw['webpage']['cards'][1]['text'], raw['messages'][1]['text']]:
        assert value in text


@pytest.mark.parametrize('view', VIEWS)
def test_real_chromium_webpage_overflow_is_rejected_without_an_artifact(tmp_path, view):
    raw = webpage_content()
    raw['paragraphs'] = ['The archive discussion covers the catalogue notes. ' * 200]
    output = tmp_path / 'oversized.png'
    with pytest.raises(ValueError, match='clipped|overflows'):
        render_local(raw, 'webpage', output, platform=view, surface='desktop_web', viewport=(1280, 800))
    assert not output.exists()


def test_webpage_workflow_counts_sections_and_cards_and_roundtrips_metadata(tmp_path):
    from helpers import FakeBackend
    from synthdoc.config import Settings
    from synthdoc.new_workflow import ArtifactWorkflow
    from test_contracts import settings_data

    backend = FakeBackend()
    content = dict(title='Evening notes', paragraphs=['Bring a notebook.'], webpage=dict(
        site_name='Atrium Notes', host='notes.atrium.example', navigation=['Home'],
        sections=[dict(heading='Schedule', paragraphs=['Meet after dusk.'])], cards=[dict(title='Prepare', text='Keep notes.')]))
    backend.responses['Content'].append(content)

    def renderer(payload, category, path, **options):
        html, selected, version = TemplateRegistry().render_html(payload, category, options['platform'], surface=options['surface'])
        assert 'Meet after dusk.' in html and 'Keep notes.' in html
        path.write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 24)
        return dict(path=str(path), format='png', synthetic=True, platform=options['platform'], surface=options['surface'],
                    requested_alias='', viewport={'width': options['viewport'][0], 'height': options['viewport'][1]},
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest(), template_id=selected.template_id, template_version=version)

    result = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend, renderer).run(dict(
        category='webpage', platform='article', prompt='Evening notes', target_words=8))
    assert result['status'] == 'approved', result['error'] or result['findings']
    saved = json.loads(Path(result['ground_truth_path']).read_text())
    expected=Content.model_validate(content).webpage.model_dump()
    expected.update(host='atrium-notes.net',path='/articles/evening-notes',url_derivation_version=2)
    assert saved['content']['webpage'] == expected
    assert saved['web_address']==saved['content']['web_address']
    assert saved['web_address']['address']=='atrium-notes.net/articles/evening-notes'
    assert saved['request']['visual_parameters']['surface'] == 'desktop_web'
