import hashlib
import io

import pytest
from PIL import Image, features
from PIL.PngImagePlugin import PngInfo

from synthdoc.avatar_images import normalize_avatar


def image_bytes(mode='RGB', size=(300, 180), format='PNG', color=None):
    image = Image.new(mode, size, color or ((40, 80, 120, 255) if mode == 'RGBA' else (40, 80, 120)))
    output = io.BytesIO()
    image.save(output, format=format)
    return output.getvalue()


def test_png_is_normalized_and_bounded():
    original = image_bytes()
    result = normalize_avatar(original, 'image/png')
    assert result['mime'] == 'image/png'
    assert (result['width'], result['height']) == (256, 154)
    assert len(result['bytes']) <= 512 * 1024
    assert result['sha256'] == hashlib.sha256(result['bytes']).hexdigest()
    with Image.open(io.BytesIO(result['bytes'])) as image:
        assert image.format == 'PNG' and image.mode == 'RGB'


@pytest.mark.skipif(not features.check('webp'), reason='WebP decoder unavailable')
def test_webp_is_reencoded_to_png():
    result = normalize_avatar(image_bytes(format='WEBP'), 'image/webp')
    assert result['mime'] == 'image/png'
    assert result['bytes'].startswith(b'\x89PNG\r\n\x1a\n')


@pytest.mark.parametrize('raw,mime', [
    (b'', 'image/png'),
    (b'x' * (2 * 1024 * 1024 + 1), 'image/png'),
    (image_bytes(), 'image/webp'),
    (image_bytes(), 'image/jpeg'),
    (image_bytes() + b'<script>alert(1)</script>', 'image/png'),
    (image_bytes()[:-10], 'image/png'),
    (image_bytes(size=(1025, 1)), 'image/png'),
    (image_bytes(mode='L', size=(10, 10), color=90), 'image/png'),
    (image_bytes(mode='RGBA', size=(10, 10), color=(40, 80, 120, 0)), 'image/png'),
])
def test_rejects_invalid_or_unsafe_images(raw, mime):
    with pytest.raises(ValueError):
        normalize_avatar(raw, mime)


def test_rejects_corrupted_crc_and_animation():
    corrupted = bytearray(image_bytes())
    corrupted[29] ^= 1
    with pytest.raises(ValueError):
        normalize_avatar(bytes(corrupted), 'image/png')
    first = Image.new('RGBA', (8, 8), (255, 0, 0, 255))
    second = Image.new('RGBA', (8, 8), (0, 0, 255, 255))
    output = io.BytesIO()
    first.save(output, format='PNG', save_all=True, append_images=[second], duration=100, loop=0)
    with pytest.raises(ValueError):
        normalize_avatar(output.getvalue(), 'image/png')


def test_normalization_discards_embedded_metadata():
    image = Image.new('RGB', (24, 24), (40, 80, 120))
    metadata = PngInfo()
    metadata.add_text('payload', '<script>unsafe</script>')
    output = io.BytesIO()
    image.save(output, format='PNG', pnginfo=metadata)
    result = normalize_avatar(output.getvalue(), 'image/png')
    assert b'<script>' not in result['bytes']
    with Image.open(io.BytesIO(result['bytes'])) as normalized:
        assert 'payload' not in normalized.info


def test_sparse_alpha_that_disappears_after_resize_is_rejected():
    image = Image.new('RGBA', (1024, 1024), (0, 0, 0, 0))
    image.putpixel((0, 0), (255, 0, 0, 1))
    output = io.BytesIO()
    image.save(output, format='PNG')
    with pytest.raises(ValueError, match='Normalized avatar is fully transparent'):
        normalize_avatar(output.getvalue(), 'image/png')


@pytest.mark.parametrize('format,mime', [('PNG', 'image/png'), ('WEBP', 'image/webp')])
def test_visible_partial_alpha_survives_normalization(format, mime):
    if format == 'WEBP' and not features.check('webp'):
        pytest.skip('WebP decoder unavailable')
    image = Image.new('RGBA', (512, 512), (40, 80, 120, 128))
    output = io.BytesIO()
    image.save(output, format=format)
    result = normalize_avatar(output.getvalue(), mime)
    with Image.open(io.BytesIO(result['bytes'])) as normalized:
        assert normalized.mode == 'RGBA'
        assert 0 < normalized.getchannel('A').getextrema()[1] < 255
