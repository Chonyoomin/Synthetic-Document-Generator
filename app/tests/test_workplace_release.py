import hashlib
import json
import shutil
import struct
from pathlib import Path

import pytest

from scripts.verify_workplace_references import CAPTURES, PLATFORMS, validate_references
from synthdoc.config import Settings, load_request
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.rendering import TemplateRegistry
from synthdoc.template_authoring import author_template
from helpers import FakeBackend
from test_contracts import settings_data
from test_desktop_templates import DESKTOP_HTML
from test_template_authoring import Backend, spec
from workplace_helpers import workplace_content


@pytest.mark.parametrize('platform', PLATFORMS)
def test_workplace_version_tracks_shared_parent_and_specific_css(tmp_path, platform):
    root = tmp_path / 'templates'
    shutil.copytree(Path(__file__).parents[1] / 'synthdoc' / 'templates', root)
    registry = TemplateRegistry(root)
    previous = registry.fingerprint('messaging', platform, 'desktop_app')
    mobile = registry.fingerprint('messaging', 'discord')
    for filename in ['desktop.css', 'desktop_base.html', registry.resolve('messaging', platform, 'desktop_app').css_file]:
        with (root / filename).open('a') as stream:
            stream.write('\n')
        current = registry.fingerprint('messaging', platform, 'desktop_app')
        assert current != previous
        assert registry.fingerprint('messaging', 'discord') == mobile
        previous = current


@pytest.mark.parametrize('platform', PLATFORMS)
def test_workplace_authored_override_is_isolated_to_platform_surface(tmp_path, platform):
    settings = Settings.model_validate(settings_data(tmp_path))
    catalog = Path(settings.data_dir) / 'templates'
    authored = author_template(spec(), 'messaging', platform, 'Local desktop conversation', catalog,
                               backend=Backend(DESKTOP_HTML), surface='desktop_app')
    workflow = ArtifactWorkflow(settings, FakeBackend())
    selected = workflow._template_registry('messaging', platform, surface='desktop_app')
    assert selected.resolve('messaging', platform, 'desktop_app').template_id == f'messaging/{platform}/desktop_app/{authored["version"]}'
    for other in set(PLATFORMS) - {platform}:
        assert workflow._template_registry('messaging', other, surface='desktop_app') is None
    assert workflow._template_registry('messaging', 'discord', surface='mobile') is None
    assert workflow._template_registry('messaging', 'discord', surface='desktop_web') is None


@pytest.mark.parametrize('platform', PLATFORMS)
def test_real_chromium_workplace_requests_no_external_resources(platform):
    from playwright.sync_api import sync_playwright

    html, _, _ = TemplateRegistry().render_html(workplace_content(True), 'messaging', platform, surface='desktop_app')
    requests = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            context = browser.new_context(viewport={'width': 1280, 'height': 800})
            context.route('**/*', lambda route: (requests.append(route.request.url), route.abort()))
            page = context.new_page()
            page.set_content(html, wait_until='networkidle')
            assert page.locator('script, iframe, img, video, audio').count() == 0
            assert page.locator('[data-message-id]').count() == 6
        finally:
            browser.close()
    assert requests == []


@pytest.mark.parametrize('platform', ['slack', 'teams', 'discord'])
@pytest.mark.parametrize('suffix', ['', '-channel'])
def test_workplace_examples_preserve_route_and_require_human_decision(tmp_path, monkeypatch, capsys, platform, suffix):
    import synthdoc.__main__ as cli
    import synthdoc.new_workflow as workflow

    path = Path(__file__).parents[1] / 'examples' / f'desktop-{platform}{suffix}.yaml'
    expected = load_request(path)
    assert type(expected).model_validate_json(expected.model_dump_json()) == expected
    assert expected.platform == ('microsoft_teams' if platform == 'teams' else platform)
    assert expected.requested_alias == ('teams' if platform == 'teams' else '')
    assert expected.visual_parameters.surface == 'desktop_app'
    observed = {}

    class PendingWorkflow:
        def __init__(self, settings):
            pass

        def run_batch(self, request, require_human_review=False):
            observed.update(request=request, human_review=require_human_review)
            return [dict(job_id='JOB_WORKPLACE', artifact_id='ART_000001', status='pending_human_review')]

    monkeypatch.setattr(workflow, 'ArtifactWorkflow', PendingWorkflow)
    monkeypatch.setattr(cli, 'Engine', lambda *args: pytest.fail('Workplace request reached the legacy PDF engine'))
    assert cli.main(['generate', '--request', str(path)]) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'pending_human_review'
    assert observed == dict(request=expected, human_review=True)


@pytest.fixture
def reference_catalog(tmp_path):
    registry = TemplateRegistry()
    references, sheets = [], []

    def record(filename, width, height):
        data = b'\x89PNG\r\n\x1a\n' + b'\x00' * 8 + struct.pack('>II', width, height)
        (tmp_path / filename).write_bytes(data)
        return dict(file=filename, sha256=hashlib.sha256(data).hexdigest())

    for platform in PLATFORMS:
        for context in ['dm', 'channel']:
            for width, height, theme in CAPTURES:
                references.append(dict(category='messaging', platform=platform, surface='desktop_app', context=context,
                                       requested_alias='', viewport=dict(width=width, height=height), theme=theme,
                                       template_id=registry.resolve('messaging', platform, 'desktop_app').template_id,
                                       template_version=registry.fingerprint('messaging', platform, 'desktop_app'),
                                       fixture_source='fixture', **record(f'{platform}-{context}-{width}-{theme}.png', width, height)))
    alias = dict(next(entry for entry in references if entry['platform'] == 'microsoft_teams' and entry['context'] == 'dm'
                      and entry['viewport']['width'] == 1280 and entry['theme'] == 'light'))
    alias.update(requested_alias='teams', **record('alias.png', 1280, 800))
    references.append(alias)
    for width, height, theme in CAPTURES:
        sheets.append(dict(viewport=dict(width=width, height=height), theme=theme, references=6,
                           **record(f'sheet-{width}-{theme}.png', width, height)))
    manifest = dict(schema_version=1, synthetic=True, generation='offline_fixture', design_count=3,
                    reference_count=19, fixture_sources={'fixture': 'offline test'}, references=references, contact_sheets=sheets)
    (tmp_path / 'manifest.json').write_text(json.dumps(manifest))
    return tmp_path, manifest


def test_workplace_reference_verifier_accepts_complete_matrix(reference_catalog):
    root, _ = reference_catalog
    assert validate_references(root) == dict(designs=3, canonical_captures=18, alias_captures=1, contact_sheets=3)


@pytest.mark.parametrize('defect', ['missing', 'duplicate', 'hash', 'dimensions', 'version', 'alias', 'sheet', 'escape'])
def test_workplace_reference_verifier_rejects_incomplete_or_tampered_catalog(reference_catalog, defect):
    root, manifest = reference_catalog
    entry = manifest['references'][0]
    if defect == 'missing':
        manifest['references'].pop(0)
    elif defect == 'duplicate':
        manifest['references'].append(dict(entry))
    elif defect == 'hash':
        (root / entry['file']).write_bytes(b'changed')
    elif defect == 'dimensions':
        entry['viewport']['width'] = 1290
    elif defect == 'version':
        entry['template_version'] = '0' * 16
    elif defect == 'alias':
        manifest['references'][-1]['requested_alias'] = 'hotmail'
    elif defect == 'sheet':
        manifest['contact_sheets'][0]['sha256'] = '0' * 64
    else:
        entry['file'] = '../outside.png'
    (root / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(AssertionError):
        validate_references(root)
