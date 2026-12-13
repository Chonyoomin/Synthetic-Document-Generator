import json
from pathlib import Path

import pytest
import yaml

from email_helpers import email_content
from chat_helpers import chat_content
from helpers import FakeBackend
from synthdoc.config import Settings, load_request
from synthdoc.contracts import DESKTOP_PLATFORMS
from synthdoc.intent_agent import IntentAgent
from synthdoc.rendering import TemplateRegistry
from test_contracts import settings_data


ROUTES = [(category, platform, surface) for (category, surface), platforms in DESKTOP_PLATFORMS.items() for platform in platforms]
EXAMPLES = ['desktop-email.yaml', 'desktop-messaging.yaml', 'desktop-social.yaml', 'desktop-video.yaml', 'desktop-webpage.yaml']


@pytest.mark.parametrize('category,platform,surface', ROUTES)
def test_intent_selects_all_desktop_routes_before_generation(tmp_path, category, platform, surface):
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category=category, platform=platform, visual_parameters={'surface': surface}))
    plan = IntentAgent(Settings.model_validate(settings_data(tmp_path)), backend).plan('Create an invented desktop screenshot.')
    assert backend.calls[0]['schema'] == 'IntentSlots'
    assert plan['route'] == 'artifact' and plan['request']['output_formats'] == ['png']
    assert plan['request']['visual_parameters']['surface'] == surface
    assert plan['request']['visual_parameters']['width'] == 1440
    assert plan['request']['target_words'] == 150
    assert backend.calls[0]['payload']['desktop_surfaces']


@pytest.mark.parametrize('category,platform', [('email', 'hotmail'), ('webpage', 'article')])
def test_intent_new_desktop_categories_keep_implicit_surface_and_theme(tmp_path, category, platform):
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category=category, platform=platform, visual_parameters={'theme': 'dark'}))
    plan = IntentAgent(Settings.model_validate(settings_data(tmp_path)), backend).plan('Create an invented dark desktop screenshot.')
    assert plan['request']['output_formats'] == ['png']
    assert plan['request']['visual_parameters'] == dict(surface='desktop_web', theme='dark', width=1440, height=900, profile_pictures=False)
    assert plan['request']['requested_alias'] == ('hotmail' if platform == 'hotmail' else '')
    assert backend.calls[0]['payload']['desktop_aliases']['hotmail'] == dict(category='email', platform='outlook', surface='desktop_web')


@pytest.mark.parametrize('filename', EXAMPLES)
def test_desktop_operator_examples_route_to_pending_human_review(tmp_path, capsys, monkeypatch, filename):
    import synthdoc.__main__ as cli
    import synthdoc.new_workflow as workflow

    path = Path(__file__).parents[1] / 'examples' / filename
    expected = load_request(path)
    seen = {}

    class PendingWorkflow:
        def __init__(self, settings):
            pass

        def run_batch(self, request, require_human_review=False):
            seen.update(request=request, human_review=require_human_review)
            return [dict(job_id='JOB_DESKTOP', artifact_id='ART_000001', status='pending_human_review')]

    monkeypatch.setattr(workflow, 'ArtifactWorkflow', PendingWorkflow)
    monkeypatch.setattr(cli, 'Engine', lambda *args: pytest.fail('Desktop request reached the legacy PDF engine'))
    assert cli.main(['generate', '--request', str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'pending_human_review'
    assert seen['human_review'] is True and seen['request'] == expected


def test_generate_v2_preserves_explicit_desktop_yaml_route(tmp_path, capsys, monkeypatch):
    import synthdoc.__main__ as cli
    import synthdoc.new_workflow as workflow

    path = tmp_path / 'desktop.yaml'
    path.write_text(yaml.safe_dump(dict(category='email', platform='hotmail', prompt='Invent an archive update.',
                                     visual_parameters=dict(surface='desktop_web', width=1280, height=800, theme='dark'))))
    seen = {}

    class Workflow:
        def __init__(self, settings):
            pass

        def run_batch(self, request, seed=0):
            seen.update(request=request, seed=seed)
            return [dict(job_id='JOB_DESKTOP', status='approved')]

    monkeypatch.setattr(workflow, 'ArtifactWorkflow', Workflow)
    assert cli.main(['generate-v2', '--request', str(path), '--seed', '12']) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'approved'
    assert seen['request'].platform == 'outlook' and seen['request'].requested_alias == 'hotmail'
    assert seen['request'].visual_parameters.width == 1280 and seen['seed'] == 12


@pytest.mark.parametrize('category,platform,surface', [route for route in ROUTES if route[0] in {'email', 'messaging'}])
@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_real_chromium_email_and_messaging_required_text_contrast(category, platform, surface, theme):
    from playwright.sync_api import sync_playwright

    content = email_content() if category == 'email' else chat_content()
    html, _, _ = TemplateRegistry().render_html(content, category, platform, surface=surface, theme=theme)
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
                        if (node.parentElement.closest('[aria-hidden="true"]')) continue;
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
