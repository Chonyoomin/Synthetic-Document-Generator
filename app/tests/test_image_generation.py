import io
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PIL import Image

from synthdoc.avatar_stage import AvatarLease, avatar_plan
from synthdoc.config import Settings
from synthdoc.contracts import parse_category_request
from synthdoc.image_generation import generate_image, image_prompt
from synthdoc.avatar_images import normalize_generated_image
from synthdoc.intent_agent import IntentAgent
from synthdoc.phone_profiles import phone_device
from synthdoc.phone_rendering import phone_html
from synthdoc.phone_rendering import render_phone_set
from synthdoc.rendering import _safe_html
from helpers import FakeBackend
from test_contracts import settings_data
from test_phone_pages import content


def png():
    stream = io.BytesIO()
    Image.new('RGB', (128, 128), '#7299aa').save(stream, format='PNG')
    return stream.getvalue()


def test_intent_routes_requested_images_to_generation(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='social_media', platform='instagram', visual_parameters={'profile_pictures': True}, product_image='a cobalt ceramic travel mug'))
    plan = IntentAgent(settings, backend).plan('Make an Instagram phone post with a profile picture and a product photo of a cobalt ceramic travel mug.')
    assert plan['request']['image_generation'] is True
    assert plan['request']['visual_parameters']['profile_pictures'] is True
    assert plan['request']['product_image'] == 'a cobalt ceramic travel mug'
    assert backend.calls[0]['schema'] == 'IntentSlots'


def test_image_request_rejects_unsupported_routes():
    with pytest.raises(ValueError, match='version-2 mobile PNG'):
        parse_category_request(dict(category='document', prompt='A product post', image_generation=True, product_image='ceramic travel mug'))
    with pytest.raises(ValueError, match='supported phone post'):
        parse_category_request(dict(request_version=2, category='messaging', platform='whatsapp', prompt='A product post', image_generation=True, product_image='ceramic travel mug'))


def test_dating_profile_portraits_use_image_generation():
    request = parse_category_request(dict(request_version=2, category='social_media', platform='dating_profile',
                                          prompt='Invent an adult dating profile', output_formats=['png'],
                                          visual_parameters=dict(device_profile='iphone_island')))
    assert request.visual_parameters.profile_pictures is True
    assert request.image_generation is True
    assert parse_category_request(request.model_dump()).image_generation is True
    with pytest.raises(ValueError, match='require image generation'):
        parse_category_request(dict(request.model_dump(), image_generation=False))
    recipe = avatar_plan(dict(identity=dict(identity_id='PERSON_123456',name='Mira Vale',username='mira_vale'),
                              social=dict(author='PERSON_123456')), 'social_media', 'dating_profile')['assets']
    portrait = next(iter(recipe.values()))
    assert portrait['composition'] == 'dating-profile-card'
    assert 'Vertical editorial composition' in image_prompt(portrait)


def test_provider_uses_codex_cli_and_cleans_generated_file(tmp_path, monkeypatch):
    monkeypatch.setenv('CODEX_HOME', str(tmp_path / 'codex'))
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    calls = []
    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        image = tmp_path / 'codex' / 'generated_images' / 'thread-1' / 'image.png'
        image.parent.mkdir(parents=True)
        image.write_bytes(png())
        Path(command[command.index('--output-last-message') + 1]).write_text(str(image))
        return SimpleNamespace(returncode=0)
    with patch('synthdoc.image_generation.shutil.which', return_value='/usr/bin/codex'), patch('synthdoc.image_generation.subprocess.run', fake_run):
        raw, mime = generate_image(dict(kind='product', description='cobalt ceramic mug'))
    assert raw == png() and mime == 'image/png'
    command, options = calls[0]
    assert command[:2] == ['/usr/bin/codex', 'exec']
    assert ['--enable', 'image_generation'] == command[-3:-1]
    assert 'cobalt ceramic mug' in options['input'] and options['timeout'] == 300
    assert not list((tmp_path / 'codex' / 'generated_images').rglob('*.png'))
    with patch('synthdoc.image_generation.shutil.which', return_value=None), pytest.raises(ValueError, match='Codex CLI'):
        generate_image(dict(kind='product', description='mug'))


def test_provider_rejects_path_outside_codex_home(tmp_path, monkeypatch):
    monkeypatch.setenv('CODEX_HOME', str(tmp_path / 'codex'))
    outside = tmp_path / 'outside.png'
    outside.write_bytes(png())
    def fake_run(command, **kwargs):
        Path(command[command.index('--output-last-message') + 1]).write_text(str(outside))
        return SimpleNamespace(returncode=0)
    with patch('synthdoc.image_generation.shutil.which', return_value='/usr/bin/codex'), patch('synthdoc.image_generation.subprocess.run', fake_run):
        with pytest.raises(ValueError, match='outside its generated image directory'):
            generate_image(dict(kind='product', description='mug'))
    assert outside.exists()


def test_generated_image_normalizes_cli_dimensions():
    stream = io.BytesIO()
    Image.new('RGB', (1536, 1024), '#7299aa').save(stream, format='PNG')
    result = normalize_generated_image(stream.getvalue(), 'image/png')
    assert result['width'] <= 256 and result['height'] <= 256
    assert len(result['sha256']) == 64


def test_generated_image_accepts_large_png_data_chunk():
    stream = io.BytesIO()
    Image.frombytes('RGB', (1024, 1024), os.urandom(1024 * 1024 * 3)).save(stream, format='PNG')
    assert len(stream.getvalue()) > 2 * 1024 * 1024
    result = normalize_generated_image(stream.getvalue(), 'image/png')
    assert result['width'] == 256 and result['height'] == 256


def test_product_asset_has_trusted_placement_and_internal_hash(tmp_path):
    plan = avatar_plan({}, 'social_media', 'instagram', product_image='cobalt ceramic mug', profile_pictures=False)
    lease = AvatarLease(tmp_path / 'assets', 'job', 'artifact')
    try:
        bundle = lease.generate(plan, lambda recipe: (png(), 'image/png'))
        product = bundle.context()['product']
        assert product['src'].startswith('data:image/png;base64,')
        _safe_html('<img src="' + product['src'] + '" data-avatar-key="' + product['key'] + '" data-avatar-identity="" data-avatar-placement="product">', bundle)
        metadata = bundle.metadata()
        assert metadata['assets'][0]['kind'] == 'product'
        assert len(metadata['assets'][0]['sha256']) == 64
        assert 'description' not in metadata['assets'][0]
        html, _, _, _ = phone_html(content(1, 1), 'social_media', 'instagram', phone_device(), 'light', 'en', avatar_bundle=bundle)
        assert 'data-avatar-placement="product"' in html
        assert 'data-phone-block="product-image"' in html
    finally:
        lease.close()
    assert not list((tmp_path / 'assets').glob('av_*'))


def test_phone_capture_embeds_generated_product_and_records_model(tmp_path, monkeypatch):
    monkeypatch.setenv('SYNTHDOC_IMAGE_CODEX_MODEL', 'gpt-6-sol')
    result = render_phone_set(content(1, 1), 'social_media', tmp_path / 'post.png', phone_device(),
                              platform='instagram', product_image='cobalt ceramic mug', image_generation=True,
                              avatar_generator=lambda recipe: (png(), 'image/png'))
    manifest = result['capture_manifest']['manifest']
    assert manifest['avatars']['generator'] == 'codex-cli-image-tool'
    assert manifest['avatars']['codex_model'] == 'gpt-6-sol'
    assert manifest['avatars']['assets'][0]['kind'] == 'product'
    assert manifest['avatars']['assets'][0]['placements'] == ['product']
    assert result['generation_audit']['avatar_cleanup'] == 'complete'
    with Image.open(result['path']) as image:
        assert image.size == (1179, 2556)
    assert not list((tmp_path / '.avatar-work').glob('av_*'))
