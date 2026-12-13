import json
import struct
from pathlib import Path

import pytest
from email_helpers import email_content

from synthdoc.contracts import DESKTOP_PLATFORMS, Request, VisualParameters, parse_category_request
from synthdoc.rendering import TemplateRegistry, TemplateSpec, render_local


MATRIX = [(category, surface, platform) for (category, surface), platforms in DESKTOP_PLATFORMS.items()
          for platform in platforms] + [('email', 'desktop_web', 'hotmail')]


@pytest.mark.parametrize('category,surface,platform', MATRIX)
def test_supported_desktop_matrix_and_dump_roundtrip(category, surface, platform):
    payload = dict(category=category, prompt='An evening update', visual_parameters={'surface': surface})
    request = parse_category_request(dict(payload, platform=platform))
    if category == 'forum':
        alternate = parse_category_request(dict(payload, platform=platform, artifact_type='discussion_thread'))
        assert alternate.platform == request.platform
        assert alternate.artifact_type == 'discussion_thread' and request.artifact_type == ''
        with pytest.raises(ValueError):
            parse_category_request(dict(payload, artifact_type=platform))
    else:
        alternate = parse_category_request(dict(payload, artifact_type=platform))
        assert request.model_dump() == alternate.model_dump()
    assert request.output_formats == ['png']
    assert (request.visual_parameters.width, request.visual_parameters.height) == (1440, 900)
    canonical = 'outlook' if platform == 'hotmail' else platform
    assert request.platform == canonical
    if category != 'forum':
        assert request.artifact_type == canonical
    assert request.requested_alias == ('hotmail' if platform == 'hotmail' else '')
    assert parse_category_request(request.model_dump()).model_dump() == request.model_dump()
    assert Request.model_validate_json(request.model_dump_json()).visual_parameters == request.visual_parameters


@pytest.mark.parametrize('width,height', [(1280, 800), (1440, 900), (1920, 1080), (4096, 4096)])
def test_explicit_supported_desktop_dimensions_and_layout_are_preserved(width, height):
    request = Request(category='email', platform='hotmail', prompt='An evening update', layout='document',
                      visual_parameters={'surface': 'desktop_web', 'width': width, 'height': height, 'theme': 'dark'})
    restored = parse_category_request(request.model_dump())
    assert (restored.visual_parameters.width, restored.visual_parameters.height) == (width, height)
    assert restored.visual_parameters.theme == 'dark'
    assert restored.layout == 'document'
    assert restored.requested_alias == 'hotmail'


def test_partial_dimensions_fill_only_omitted_values():
    assert VisualParameters(surface='desktop_app', width=1280).height == 900
    assert VisualParameters(surface='desktop_web', height=800).width == 1440
    with pytest.raises(ValueError):
        VisualParameters(surface='desktop_web', width=390, height=844)


@pytest.mark.parametrize('category,platform', [('email', 'gmail'), ('webpage', 'article')])
@pytest.mark.parametrize('visual', [None, {'theme': 'dark'}, VisualParameters()])
def test_new_desktop_only_categories_default_to_desktop_web(category, platform, visual):
    payload = dict(category=category, platform=platform, prompt='Evening update')
    if visual is not None:
        payload['visual_parameters'] = visual
    request = parse_category_request(payload)
    assert request.visual_parameters.surface == 'desktop_web'
    assert (request.visual_parameters.width, request.visual_parameters.height) == (1440, 900)
    assert parse_category_request(request.model_dump()).model_dump() == request.model_dump()


@pytest.mark.parametrize('visual', [
    {'width': 1279}, {'height': 799}, {'width': 4097}, {'height': 4097},
    {'width': True}, {'height': '900'}, {'theme': 'sepia'}, {'surface': 'desktop'},
])
def test_invalid_desktop_visual_parameters_are_rejected(visual):
    with pytest.raises(ValueError):
        Request(category='email', platform='gmail', prompt='An evening update',
                visual_parameters=dict({'surface': 'desktop_web'}, **visual))


@pytest.mark.parametrize('category,surface,platform,artifact_type', [
    ('email', 'mobile', 'gmail', ''), ('webpage', 'mobile', 'article', ''),
    ('messaging', 'desktop_app', 'messenger', ''), ('messaging', 'desktop_web', 'imessage', ''),
    ('email', 'desktop_app', 'hotmail', ''), ('email', 'desktop_web', 'apple_mail', ''),
    ('social_media', 'desktop_app', 'x', ''), ('video_platform', 'desktop_app', 'youtube_comments', ''),
    ('webpage', 'desktop_app', 'article', ''), ('medical', 'desktop_web', '', ''),
    ('email', 'desktop_web', '', ''), ('email', 'desktop_web', 'gmail', 'outlook'),
    ('messaging', 'desktop_web', 'discord', 'telegram'), ('webpage', 'desktop_web', 'unknown', ''),
])
def test_unsupported_desktop_matrix_fails_before_backend_calls(tmp_path, category, surface, platform, artifact_type):
    from helpers import FakeBackend
    from synthdoc.config import Settings
    from synthdoc.new_workflow import ArtifactWorkflow
    from test_contracts import settings_data

    backend = FakeBackend()
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend)
    with pytest.raises(ValueError):
        workflow.run(dict(category=category, platform=platform, artifact_type=artifact_type,
                          prompt='An evening update', visual_parameters={'surface': surface}))
    assert backend.calls == []


def test_hotmail_canonical_and_alias_reconstruction_remain_consistent():
    request = Request(category='email', platform='hotmail', artifact_type='outlook', prompt='Evening update',
                      visual_parameters={'surface': 'desktop_web'})
    assert request.platform == request.artifact_type == 'outlook'
    assert request.requested_alias == 'hotmail'
    with pytest.raises(ValueError):
        Request(category='email', platform='gmail', requested_alias='hotmail', prompt='Evening update',
                visual_parameters={'surface': 'desktop_web'})


def test_mobile_messaging_auto_height_keeps_template_and_pdf_category_unchanged():
    request = parse_category_request(dict(category='messaging', platform='discord', prompt='Evening update'))
    assert request.visual_parameters.surface == 'mobile'
    assert (request.visual_parameters.width, request.visual_parameters.height) == (390, 1040)
    explicit = parse_category_request(dict(category='messaging', platform='discord', prompt='Evening update', visual_parameters={'height': 844}))
    assert explicit.visual_parameters.height == 844
    assert TemplateRegistry().resolve('messaging', 'discord').template_id == 'messaging'
    pdf = parse_category_request(dict(category='corporate', artifact_type='internal_email', prompt='Evening update'))
    assert pdf.output_formats == ['pdf']
    assert pdf.artifact_type == 'internal_email'


def test_canonical_desktop_request_reaches_generation_renderer_and_ground_truth(tmp_path):
    from helpers import FakeBackend
    from synthdoc.config import Settings
    from synthdoc.new_workflow import ArtifactWorkflow
    from test_contracts import settings_data

    backend = FakeBackend()
    content = email_content()
    email=content['email']
    for party in [email['sender'],*email['to'],*email['cc'],*[row['sender'] for row in email['inbox']]]:
        party['address']=party['address'].split('@')[0]+'@atrium-notes.net'
    content['paragraphs'] = [' '.join(f'word{index}' for index in range(80))]
    content['fields'] = []
    backend.responses['Content'].append(content)
    seen = []

    def renderer(content, category, path, **options):
        seen.append((category, options))
        raise ValueError('Desktop fixture stops at the rendering boundary')

    settings = Settings.model_validate(settings_data(tmp_path))
    result = ArtifactWorkflow(settings, backend, renderer).run(dict(
        category='email', artifact_type='hotmail', prompt='Evening update', target_words=80,
        visual_parameters={'surface': 'desktop_web', 'width': 1280, 'height': 800}))
    saved = json.loads(Path(result['ground_truth_path']).read_text())
    assert saved['request']['platform'] == saved['request']['artifact_type'] == 'outlook'
    assert saved['request']['requested_alias'] == 'hotmail'
    assert saved['request']['visual_parameters']['surface'] == 'desktop_web'
    assert all(call['payload']['request']['requested_alias'] == 'hotmail' for call in backend.calls)
    assert seen
    for category, options in seen:
        assert category == 'email'
        assert options['platform'] == 'outlook' and options['requested_alias'] == 'hotmail'
        assert options['surface'] == 'desktop_web' and options['viewport'] == (1280, 800)


def test_render_metadata_preserves_surface_alias_and_viewport(tmp_path, monkeypatch):
    class DesktopRegistry(TemplateRegistry):
        def resolve(self, category, platform=None, surface='mobile'):
            assert (category, platform, surface) == ('email', 'outlook', 'desktop_web')
            return TemplateSpec('desktop_outlook', category, 'screen.html', 'artifact.css', 'png')

    def browser(html, destination, output_format, width, height):
        destination.write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 8 + struct.pack('>II', width, height))

    monkeypatch.setattr('synthdoc.rendering._browser_render', browser)
    result = render_local(email_content(), 'email', tmp_path / 'desktop.png',
                          platform='hotmail', surface='desktop_web', registry=DesktopRegistry())
    assert result['platform'] == 'outlook'
    assert result['requested_alias'] == 'hotmail'
    assert result['surface'] == 'desktop_web'
    assert result['viewport'] == {'width': 1440, 'height': 900}
