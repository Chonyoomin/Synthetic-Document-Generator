import hashlib
import json
import sqlite3
import struct
from pathlib import Path

import pytest
import yaml

from helpers import FakeBackend
from synthdoc.config import Settings, load_request
from synthdoc.contracts import Request, parse_category_request
from synthdoc.dataset import run_dataset
from synthdoc.intent_agent import IntentAgent, IntentSlots
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.phone_profiles import PHONE_CATEGORIES, materialize_request_version, phone_device
from synthdoc.rendering import render_local
from synthdoc.routing import Result
from test_contracts import settings_data


PROFILES = [('iphone_island', 'ios', 393, 852, 59, 34), ('iphone_notch', 'ios', 390, 844, 47, 34),
            ('android_gesture', 'android', 360, 800, 28, 24), ('android_three_button', 'android', 360, 800, 28, 48)]


def phone_request(**changes):
    return parse_category_request(dict(request_version=2, category='messaging', platform='whatsapp', prompt='Archive chat',
                                       target_words=4, message_count=dict(minimum=2, maximum=2), **changes))


@pytest.mark.parametrize('profile,family,width,height,top,bottom', PROFILES)
def test_phone_profiles_normalize_and_roundtrip(profile, family, width, height, top, bottom):
    request = phone_request(visual_parameters={'device_profile': profile}, capture_count=2, avatar_style='abstract', mockup=True)
    visual = request.visual_parameters
    assert request.output_formats == ['png']
    assert (visual.width, visual.height, visual.os_family) == (width, height, family)
    assert visual.device.raster_scale == 3 and visual.device.profile_version == 1
    assert (visual.device.safe_area.top, visual.device.safe_area.bottom) == (top, bottom)
    assert set(visual.device.icon_bounds) == {'time', 'cellular', 'wifi', 'battery'}
    assert parse_category_request(json.loads(request.model_dump_json())) == request
    assert request.capture_count == 2 and request.avatar_style == 'abstract' and request.mockup


@pytest.mark.parametrize('category', sorted(PHONE_CATEGORIES))
def test_normal_structured_loader_defaults_in_scope_mobile_to_version_two(tmp_path, category):
    path = tmp_path / 'request.yaml'
    path.write_text(yaml.safe_dump(dict(category=category, prompt='Archive update',
                                        **({'visual_parameters': {'surface': 'mobile'}} if category == 'forum' else {}))))
    request = load_request(path)
    assert request.request_version == 2
    assert request.visual_parameters.device_profile == 'iphone_island'
    assert request.visual_parameters.device == phone_device()
    assert (request.visual_parameters.width, request.visual_parameters.height) == (393, 852)


def test_mobile_structured_android_and_legacy_version_use_phone_profiles(tmp_path):
    path = tmp_path / 'request.yaml'
    path.write_text(yaml.safe_dump(dict(category='messaging', platform='whatsapp', prompt='Archive chat',
                                        request_version=1, visual_parameters={'os_family': 'android'})))
    request = load_request(path)
    assert request.request_version == 2
    assert request.visual_parameters.device == phone_device('android_gesture')
    path.write_text(yaml.safe_dump(dict(category='messaging', prompt='Archive chat', request_version=1,
                                        visual_parameters={'width': 390, 'height': 844})))
    request = load_request(path)
    assert request.request_version == 2
    assert request.visual_parameters.device_profile == 'iphone_notch'


def test_mobile_structured_arbitrary_canvas_is_rejected(tmp_path):
    path = tmp_path / 'request.yaml'
    path.write_text(yaml.safe_dump(dict(category='messaging', prompt='Archive chat',
                                        visual_parameters={'width': 390, 'height': 1400})))
    with pytest.raises(ValueError, match='phone profile'):
        load_request(path)


@pytest.mark.parametrize('payload', [dict(category='visual_text'), dict(category='document'),
                                   dict(category='messaging', platform='discord', visual_parameters={'surface': 'desktop_app'}),
                                   dict(category='messaging', output_formats=['pdf'])])
def test_normal_loader_retains_version_one_for_other_routes_and_explicit_legacy(tmp_path, payload):
    path = tmp_path / 'request.yaml'
    path.write_text(yaml.safe_dump(dict(prompt='Archive update', **payload)))
    request = load_request(path)
    assert request.request_version == 1 and request.visual_parameters.device is None


@pytest.mark.parametrize('updates', [
    dict(visual_parameters={'device_profile': 'unknown'}),
    dict(visual_parameters={'device_profile': 'iphone_island', 'width': 390}),
    dict(visual_parameters={'device_profile': 'iphone_island', 'height': 1400}),
    dict(visual_parameters={'device_profile': 'android_gesture', 'os_family': 'ios'}),
    dict(output_formats=['pdf']), dict(output_formats=['png', 'pdf']),
    dict(visual_parameters={'device_profile': 'iphone_notch', 'device': {'raster_scale': 1}}),
])
def test_invalid_phone_contract_fails_before_content_calls(tmp_path, updates):
    backend = FakeBackend()
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend)
    with pytest.raises(ValueError):
        workflow.run(dict(request_version=2, category='messaging', prompt='Archive chat', **updates))
    assert backend.calls == []


def test_imessage_android_and_phone_options_on_legacy_or_desktop_are_rejected():
    with pytest.raises(ValueError, match='iMessage'):
        Request(request_version=2, category='messaging', platform='imessage', prompt='Archive chat',
                visual_parameters={'device_profile': 'android_gesture'})
    with pytest.raises(ValueError, match='version'):
        Request(request_version=1, category='messaging', prompt='Archive chat', visual_parameters={'device_profile': 'iphone_island'})
    with pytest.raises(ValueError, match='mobile'):
        Request(request_version=2, category='messaging', platform='discord', prompt='Archive chat', visual_parameters={'surface': 'desktop_app'})
    assert Request(request_version=1, category='messaging', prompt='Archive chat', output_formats=['pdf']).output_formats == ['pdf']


@pytest.mark.parametrize('profile,family,width,height,top,bottom', PROFILES)
def test_intent_selects_phone_profile_without_computed_geometry(tmp_path, profile, family, width, height, top, bottom):
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging', platform='whatsapp', visual_parameters={'device_profile': profile}))
    result = IntentAgent(Settings.model_validate(settings_data(tmp_path)), backend).plan(f'Archive chat on {profile}')
    assert result['request']['request_version'] == 2
    assert result['request']['visual_parameters']['device'] == phone_device(profile).model_dump()
    assert result['request_fields']['visual_parameters'] == {'device_profile': profile}
    assert 'device' not in IntentSlots.model_json_schema()['$defs']['IntentVisualParameters']['properties']


def test_intent_upgrades_explicit_legacy_mobile_to_phone_capture(tmp_path):
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging', request_version=1))
    result = IntentAgent(Settings.model_validate(settings_data(tmp_path)), backend).plan('Use legacy request version 1 for an archive chat')
    assert result['request']['request_version'] == 2
    assert result['request']['visual_parameters']['device'] == phone_device().model_dump()


@pytest.mark.parametrize('version', [None, 1, 2])
@pytest.mark.parametrize('platform', ['youtube_comments', 'livestream_chat'])
def test_video_comments_intent_alias_matches_structured_phone_contract(tmp_path, version, platform):
    values = dict(category='video_comments', platform=platform, target_words=120)
    if version is not None:
        values['request_version'] = version
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(values)
    prompt = 'Archive discussion'
    result = IntentAgent(Settings.model_validate(settings_data(tmp_path)), backend).plan(prompt)
    path = tmp_path / 'request.yaml'
    path.write_text(yaml.safe_dump(dict(values, prompt=prompt)))
    structured = load_request(path)
    intent = parse_category_request(result['request'])
    assert result['attempt'] == 1 and result['route'] == 'artifact'
    assert result['request_fields']['category'] == intent.category == structured.category == 'video_platform'
    assert intent.platform == structured.platform == platform
    assert intent.request_version == structured.request_version == 2
    assert intent.output_formats == structured.output_formats == ['png']
    assert intent.visual_parameters == structured.visual_parameters


def test_intent_alias_normalization_still_rejects_unknown_categories(tmp_path):
    backend = FakeBackend()
    backend.responses['IntentSlots'].extend([dict(category='video_unknown')] * 2)
    with pytest.raises(ValueError, match='unsupported category'):
        IntentAgent(Settings.model_validate(settings_data(tmp_path)), backend).plan('Archive discussion')


class ChatBackend(FakeBackend):
    def invoke(self, spec, effort, schema, messages, output_tokens):
        if schema.__name__ != 'Content':
            return super().invoke(spec, effort, schema, messages, output_tokens)
        payload = json.loads(messages[-1]['content'])
        return Result(dict(title='Archive chat', paragraphs=[], messages=[
            dict(sender=person['identity_id'], text=text, timestamp=f'2026-11-25T18:0{index}:00')
            for index, (person, text) in enumerate(zip(payload['identities'], ['Bring notes', 'At six']))]), self.usage)


@pytest.mark.parametrize('profile,family,width,height,top,bottom', PROFILES)
def test_real_chromium_phone_raster_and_metadata_reach_records(tmp_path, profile, family, width, height, top, bottom):
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), ChatBackend())
    result = workflow.run(phone_request(visual_parameters={'device_profile': profile}), require_human_review=True)
    assert result['status'] == 'pending_human_review', result['error'] or result['findings']
    saved = json.loads(Path(result['ground_truth_path']).read_text())
    artifact = saved['artifacts'][0]
    assert artifact['device'] == saved['request']['visual_parameters']['device'] == phone_device(profile).model_dump()
    assert artifact['request_version'] == 2 and artifact['device_profile'] == profile and artifact['os_family'] == family
    assert artifact['viewport'] == dict(width=width, height=height)
    assert artifact['pixel_dimensions'] == dict(width=width * 3, height=height * 3)
    assert struct.unpack('>II', Path(artifact['path']).read_bytes()[16:24]) == (width * 3, height * 3)
    with sqlite3.connect(workflow._database_path()) as database:
        job = json.loads(database.execute('SELECT data FROM jobs').fetchone()[0])
        stored_artifact = json.loads(database.execute('SELECT data FROM artifacts').fetchone()[0])
    assert job['request']['visual_parameters']['device'] == phone_device(profile).model_dump()
    assert stored_artifact['device'] == artifact['device']
    expected = Path(artifact['path'])
    tampered = dict(artifact, raster_scale=1)
    with pytest.raises(ValueError, match='metadata'):
        workflow._validate_render(tampered, expected, 'png', 'messaging', 'whatsapp', viewport=artifact['viewport'], device=phone_device(profile))


def test_real_chromium_direct_legacy_request_upgrades_and_revisions_stay_phone_sized(tmp_path):
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), ChatBackend())
    request = Request(request_version=1, category='messaging', platform='whatsapp', prompt='Archive chat', target_words=4,
                      output_formats=['png'], message_count=dict(minimum=2, maximum=2), job_id='JOB_LEGACY_PHONE',
                      visual_parameters={'width': 390, 'height': 844})
    result = workflow.run(request, require_human_review=True)
    assert result['status'] == 'pending_human_review', result['error'] or result['findings']
    record = Path(result['ground_truth_path'])
    assert result['request']['request_version'] == 2
    assert result['request']['visual_parameters']['device_profile'] == 'iphone_notch'
    before = record.read_bytes()
    original = Path(result['artifacts'][0]['path']).read_bytes()
    assert workflow.run(result['request'])['status'] == 'pending_human_review'
    assert record.read_bytes() == before
    accepted = workflow.decide_artifact(result['job_id'], result['artifact_id'], 'accept')
    accepted_record = record.read_bytes()
    assert Path(accepted['artifacts'][0]['path']).read_bytes() == original
    assert workflow.decide_artifact(result['job_id'], result['artifact_id'], 'accept') == accepted
    revised = workflow.revise_artifact(result['job_id'], result['artifact_id'], 'Keep the wording concise')
    assert revised['status'] == 'pending_human_review', revised['error'] or revised['findings']
    assert revised['request']['request_version'] == 2
    assert revised['artifacts'][0]['device_profile'] == 'iphone_notch'
    assert revised['artifacts'][0]['pixel_dimensions'] == dict(width=1170, height=2532)
    assert record.read_bytes() == accepted_record
    assert hashlib.sha256(Path(accepted['artifacts'][0]['path']).read_bytes()).hexdigest() == hashlib.sha256(original).hexdigest()


def test_compatibility_loader_and_dataset_reject_phone_version_two_before_generation(tmp_path):
    path = tmp_path / 'request.yaml'
    path.write_text('category: messaging\nprompt: Archive chat\n')
    with pytest.raises(ValueError, match='phone capture'):
        load_request(path, compatibility=True)
    path.write_text('request_version: 2\ncategory: messaging\nprompt: Archive chat\n')
    with pytest.raises(ValueError, match='normal generate'):
        load_request(path, compatibility=True)
    data = settings_data(tmp_path)
    for value in data['models'].values():
        value['model'] = 'codex:test'
    settings = Settings.model_validate(data)
    with pytest.raises(ValueError, match='normal generate'):
        run_dataset(dict(dataset_id='PHONE_COMPAT', requests=[dict(request_version=2, category='messaging', prompt='Archive chat')]),
                    settings, workflow_factory=lambda settings: pytest.fail('Version-2 dataset reached generation'))
    with pytest.raises(ValueError, match='phone capture'):
        materialize_request_version(dict(category='messaging'), compatibility=True)


def test_normal_cli_uses_phone_capture_and_compatibility_cli_rejects_mobile(tmp_path, monkeypatch, capsys):
    import synthdoc.__main__ as cli
    import synthdoc.new_workflow as workflow

    path = tmp_path / 'request.yaml'
    path.write_text('category: messaging\nprompt: Archive chat\n')
    data = settings_data(tmp_path)
    for value in data['models'].values():
        value['model'] = 'codex:test'
    settings = Settings.model_validate(data)
    seen = {}

    class Workflow:
        def __init__(self, settings):
            pass

        def run_batch(self, request, seed=0, require_human_review=False):
            seen.update(version=request.request_version, review=require_human_review)
            return [dict(job_id='JOB_PHONE_CLI', status='pending_human_review' if require_human_review else 'approved')]

    monkeypatch.setattr(cli, 'load_settings', lambda path: settings)
    monkeypatch.setattr(workflow, 'ArtifactWorkflow', Workflow)
    assert cli.main(['generate', '--request', str(path)]) == 0
    assert seen == dict(version=2, review=True)
    capsys.readouterr()
    seen.clear()
    assert cli.main(['generate-v2', '--request', str(path)]) != 0
    assert seen == {}
    assert 'normal generate' in capsys.readouterr().err


def test_dataset_compatibility_rejects_unframed_mobile_requests(tmp_path, monkeypatch, capsys):
    import synthdoc.__main__ as cli

    data = settings_data(tmp_path)
    for value in data['models'].values():
        value['model'] = 'codex:test'
    settings = Settings.model_validate(data)
    seen = []

    class Workflow:
        def __init__(self, settings):
            pass

        def run_batch(self, request, seed=0):
            seen.append(request.request_version)
            return [dict(status='approved', request=request.model_dump(), job_id=request.job_id,
                         artifact_id='ART_000001', artifacts=[], ground_truth_path='fixture.json')]

    with pytest.raises(ValueError, match='phone capture'):
        run_dataset(dict(dataset_id='LEGACY_PHONE_DATASET', requests=[dict(category='messaging', prompt='Archive chat')]), settings, Workflow)
    assert seen == []
    path = tmp_path / 'dataset.yaml'
    path.write_text(yaml.safe_dump(dict(dataset_id='INVALID_PHONE_DATASET', requests=[dict(request_version=2, category='messaging', prompt='Archive chat')])))
    monkeypatch.setattr(cli, 'load_settings', lambda path: settings)
    assert cli.main(['dataset-v2', '--plan', str(path)]) != 0
    assert 'normal generate' in capsys.readouterr().err


def test_phone_renderer_rejects_one_times_pixels_despite_requested_three_times_scale(tmp_path, monkeypatch):
    from playwright.sync_api import Page

    def wrong_scale(self, path, **kwargs):
        Path(path).write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 8 + struct.pack('>II', 393, 852))

    monkeypatch.setattr(Page, 'screenshot', wrong_scale)
    path = tmp_path / 'phone.png'
    with pytest.raises(ValueError, match='dimensions'):
        render_local(dict(title='Archive chat', messages=[]), 'messaging', path, request_version=2)
    assert not path.exists()


def test_profile_geometry_is_read_only_but_matching_explicit_dimensions_are_allowed():
    request = phone_request(visual_parameters=dict(width=393, height=852))
    assert request.visual_parameters.device_profile == 'iphone_island'
    changed = phone_device().model_dump()
    changed['safe_area']['top'] = 0
    with pytest.raises(ValueError, match='read-only'):
        phone_request(visual_parameters=dict(device_profile='iphone_island', device=changed))


def test_real_chromium_phone_overflow_splits_without_growing_or_clipping_the_fixed_capture(tmp_path):
    request = Request(request_version=2, category='messaging', prompt='Archive chat', target_words=1000,
                      message_count=dict(minimum=10, maximum=10))
    assert request.visual_parameters.height == 852
    content = dict(title='Archive chat', identity={'identity_id': 'PERSON_000001', 'name': 'Luma Vey'}, messages=[
        dict(sender='Luma Vey', text='The archive notes remain in the reading room. ' * 12,
             timestamp=f'2026-11-25T18:{index:02d}:00') for index in range(10)])
    path = tmp_path / 'overflow.png'
    result = render_local(content, 'messaging', path, request_version=2)
    assert result['capture_manifest']['manifest']['capture_count'] > 1
    assert all(item['pixel_dimensions'] == dict(width=1179, height=2556) for item in result['artifacts'])
    assert not path.exists()


def test_real_chromium_mobile_blog_uses_phone_ui_and_dimensions(tmp_path):
    content = dict(title='A quiet update', identity={'identity_id': 'PERSON_000001', 'name': 'Luma Vey'},
                   paragraphs=['The archive is open this morning.'], messages=[])
    result = render_local(content, 'blogs', tmp_path / 'blog.png', request_version=2)
    assert result['device_profile'] == 'iphone_island'
    assert result['pixel_dimensions'] == dict(width=1179, height=2556)
    assert result['capture_manifest']['manifest']['content_pane']['y'] >= phone_device().safe_area.top
