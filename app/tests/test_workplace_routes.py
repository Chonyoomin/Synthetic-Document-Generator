import hashlib
import json
import struct
from pathlib import Path

import pytest

from chat_helpers import chat_content
from helpers import FakeBackend
from synthdoc.config import Settings, load_request
from synthdoc.contracts import Request, parse_category_request
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.rendering import TemplateRegistry, render_local
from synthdoc.routing import Result
from test_contracts import settings_data


@pytest.mark.parametrize('platform', ['slack', 'microsoft_teams', 'teams', 'discord'])
@pytest.mark.parametrize('selector', ['platform', 'artifact_type'])
def test_workplace_route_and_alias_roundtrip(platform, selector):
    request = parse_category_request(dict(category='messaging', prompt='Archive conversation',
                                          visual_parameters={'surface': 'desktop_app'}, **{selector: platform}))
    canonical = 'microsoft_teams' if platform == 'teams' else platform
    assert request.platform == request.artifact_type == canonical
    assert request.requested_alias == ('teams' if platform == 'teams' else '')
    assert request.output_formats == ['png'] and request.target_words == 150
    assert (request.visual_parameters.width, request.visual_parameters.height) == (1440, 900)
    assert parse_category_request(request.model_dump()) == request


@pytest.mark.parametrize('platform,artifact_type', [('teams', 'microsoft_teams'), ('microsoft_teams', 'teams')])
def test_teams_alias_and_canonical_selectors_agree(platform, artifact_type):
    request = Request(category='messaging', platform=platform, artifact_type=artifact_type, prompt='Archive conversation',
                      visual_parameters={'surface': 'desktop_app'})
    assert request.platform == request.artifact_type == 'microsoft_teams' and request.requested_alias == 'teams'


@pytest.mark.parametrize('platform', ['slack', 'microsoft_teams', 'teams'])
@pytest.mark.parametrize('surface', ['mobile', 'desktop_web'])
def test_workplace_unsupported_surfaces_fail_before_model_calls(tmp_path, platform, surface):
    backend = FakeBackend()
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend)
    with pytest.raises(ValueError):
        workflow.run(dict(category='messaging', platform=platform, prompt='Archive conversation',
                          visual_parameters={'surface': surface}))
    assert backend.calls == []
    with pytest.raises(ValueError):
        TemplateRegistry().resolve('messaging', platform, surface)


@pytest.mark.parametrize('updates', [
    {'platform': 'slack', 'artifact_type': 'teams'}, {'platform': 'teams', 'artifact_type': 'discord'},
    {'platform': 'slack', 'requested_alias': 'teams'}, {'platform': 'microsoft_teams', 'requested_alias': 'hotmail'},
])
def test_workplace_conflicting_selectors_and_aliases_are_rejected(updates):
    with pytest.raises(ValueError):
        Request(category='messaging', prompt='Archive conversation', visual_parameters={'surface': 'desktop_app'}, **updates)


def test_discord_routes_and_existing_templates_are_unchanged():
    registry = TemplateRegistry()
    assert registry.resolve('messaging', 'discord').template_id == 'messaging'
    assert registry.resolve('messaging', 'discord').html_file == 'messaging.html'
    for surface in ['desktop_app', 'desktop_web']:
        selected = registry.resolve('messaging', 'discord', surface)
        assert selected.html_file == 'desktop_messaging.html'
        assert selected.template_id == f'{surface}__messaging__discord'
    assert parse_category_request(dict(category='messaging', platform='discord', prompt='Archive conversation')).visual_parameters.surface == 'mobile'


@pytest.mark.parametrize('platform', ['slack', 'microsoft_teams', 'teams', 'discord'])
def test_real_chromium_workplace_route_renders_with_canonical_metadata(tmp_path, platform):
    canonical = 'microsoft_teams' if platform == 'teams' else platform
    result = render_local(chat_content(), 'messaging', tmp_path / 'conversation.png', platform=platform,
                          surface='desktop_app', viewport=(1280, 800))
    assert result['platform'] == canonical and result['surface'] == 'desktop_app'
    assert result['requested_alias'] == ('teams' if platform == 'teams' else '')
    assert result['template_id'] == f'desktop_app__messaging__{canonical}'
    assert result['template_version'] == TemplateRegistry().fingerprint('messaging', canonical, 'desktop_app')
    assert result['synthetic'] is True and struct.unpack('>II', Path(result['path']).read_bytes()[16:24]) == (1280, 800)


def test_teams_alias_matches_canonical_template_and_display_names():
    registry = TemplateRegistry()
    aliased = registry.render_html(chat_content(), 'messaging', 'teams', surface='desktop_app')
    canonical = registry.render_html(chat_content(), 'messaging', 'microsoft_teams', surface='desktop_app')
    assert aliased == canonical
    assert 'PERSON_' not in aliased[0] and 'Luma Vey' in aliased[0] and 'Eren Solm' in aliased[0]


@pytest.mark.parametrize('platform', ['slack', 'microsoft_teams', 'teams', 'discord'])
def test_workplace_intent_selects_desktop_application(tmp_path, platform):
    backend = FakeBackend()
    slots = dict(category='messaging', platform=platform)
    if platform == 'discord':
        slots['visual_parameters'] = {'surface': 'desktop_app'}
    backend.responses['IntentSlots'].append(slots)
    plan = IntentAgent(Settings.model_validate(settings_data(tmp_path)), backend).plan(f'Create a {platform} desktop app conversation.')
    assert backend.calls[0]['schema'] == 'IntentSlots'
    assert plan['request']['visual_parameters']['surface'] == 'desktop_app'
    assert plan['request']['platform'] == ('microsoft_teams' if platform == 'teams' else platform)
    assert plan['request']['requested_alias'] == ('teams' if platform == 'teams' else '')
    assert plan['route'] == 'artifact' and plan['request']['output_formats'] == ['png']
    assert backend.calls[0]['payload']['desktop_aliases']['teams']['platform'] == 'microsoft_teams'


def test_workplace_intent_does_not_override_explicit_unsupported_surface(tmp_path):
    backend = FakeBackend()
    backend.responses['IntentSlots'].extend([dict(category='messaging', platform='slack', visual_parameters={'surface': 'mobile'})] * 2)
    with pytest.raises(ValueError, match='validated'):
        IntentAgent(Settings.model_validate(settings_data(tmp_path)), backend).plan('Create a Slack mobile screenshot.')


@pytest.mark.parametrize('platform', ['slack', 'microsoft_teams', 'teams'])
def test_workplace_metadata_reaches_rendering_and_ground_truth(tmp_path, platform):
    class Backend(FakeBackend):
        def invoke(self, spec, effort, schema, messages, output_tokens):
            if schema.__name__ != 'Content':
                return super().invoke(spec, effort, schema, messages, output_tokens)
            payload = json.loads(messages[-1]['content'])
            content = dict(title='Archive conversation', paragraphs=[], messages=[
                dict(sender=person['identity_id'], text=text, timestamp=f'2026-11-25T18:0{index}:00')
                for index, (person, text) in enumerate(zip(payload['identities'], ['Bring the notes.', 'I have them.']))])
            return Result(content, self.usage)

    def renderer(content, category, path, **options):
        html, selected, version = TemplateRegistry().render_html(content, category, options['platform'], surface=options['surface'])
        assert 'PERSON_' not in html
        path.write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 24)
        return dict(path=str(path), format='png', synthetic=True, platform=options['platform'], surface=options['surface'],
                    requested_alias=options['requested_alias'], viewport={'width': options['viewport'][0], 'height': options['viewport'][1]},
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest(), template_id=selected.template_id, template_version=version)

    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), Backend(), renderer)
    result = workflow.run(dict(
        category='messaging', platform=platform, prompt='Archive conversation', target_words=6,
        message_count={'minimum': 2, 'maximum': 2},
        visual_parameters={'surface': 'desktop_app', 'width': 1280, 'height': 800}), require_human_review=True)
    assert result['status'] == 'pending_human_review', result['error'] or result['findings']
    saved = json.loads(Path(result['ground_truth_path']).read_text())
    assert saved['request']['platform'] == ('microsoft_teams' if platform == 'teams' else platform)
    assert saved['request']['requested_alias'] == ('teams' if platform == 'teams' else '')
    artifact = saved['artifacts'][0]
    assert artifact['requested_alias'] == saved['request']['requested_alias']
    assert artifact['surface'] == 'desktop_app' and artifact['viewport'] == dict(width=1280, height=800)
    assert artifact['synthetic'] is True and artifact['template_id'].endswith(saved['request']['platform'])
    accepted = workflow.decide_artifact(result['job_id'], result['artifact_id'], 'accept')
    assert accepted['status'] == 'accepted'
    assert accepted['artifacts'][0]['requested_alias'] == artifact['requested_alias']
    assert accepted['artifacts'][0]['sha256'] == artifact['sha256']
    assert workflow.decide_artifact(result['job_id'], result['artifact_id'], 'accept') == accepted


@pytest.mark.parametrize('platform', ['slack', 'teams', 'discord'])
def test_workplace_operator_examples_are_explicit_desktop_apps(platform):
    request = load_request(Path(__file__).parents[1] / 'examples' / f'desktop-{platform}.yaml')
    assert request.visual_parameters.surface == 'desktop_app'
    assert request.platform == ('microsoft_teams' if platform == 'teams' else platform)
