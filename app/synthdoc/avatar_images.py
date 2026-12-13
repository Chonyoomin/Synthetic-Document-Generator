import hashlib
import io
import struct
import zlib

from PIL import Image, UnidentifiedImageError


MAX_ENCODED = 2 * 1024 * 1024
MAX_DIMENSION = 1024
MAX_DECODED = 4 * 1024 * 1024
MAX_OUTPUT = 512 * 1024


def _validate_png(raw, max_dimension=MAX_DIMENSION, max_decoded=MAX_DECODED, max_chunk=MAX_ENCODED):
    if not raw.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('PNG signature is invalid')
    offset = 8
    chunks = []
    while offset < len(raw):
        if offset + 12 > len(raw):
            raise ValueError('PNG chunk is truncated')
        length = struct.unpack_from('>I', raw, offset)[0]
        end = offset + 12 + length
        if length > max_chunk or end > len(raw):
            raise ValueError('PNG chunk length is invalid')
        kind = raw[offset + 4:offset + 8]
        if not all(65 <= byte <= 90 or 97 <= byte <= 122 for byte in kind):
            raise ValueError('PNG chunk type is invalid')
        payload = raw[offset + 8:offset + 8 + length]
        expected = struct.unpack_from('>I', raw, end - 4)[0]
        if zlib.crc32(kind + payload) & 0xffffffff != expected:
            raise ValueError('PNG chunk checksum is invalid')
        if kind in {b'acTL', b'fcTL', b'fdAT'}:
            raise ValueError('Animated PNG is unsupported')
        chunks.append(kind)
        offset = end
        if kind == b'IEND':
            if length or offset != len(raw):
                raise ValueError('PNG has trailing data')
            break
    if not chunks or chunks[0] != b'IHDR' or chunks.count(b'IHDR') != 1 or chunks[-1] != b'IEND' or b'IDAT' not in chunks:
        raise ValueError('PNG structure is invalid')
    if len(raw) < 33 or struct.unpack_from('>I', raw, 8)[0] != 13:
        raise ValueError('PNG header is invalid')
    width, height = struct.unpack_from('>II', raw, 16)
    if width < 1 or height < 1 or width > max_dimension or height > max_dimension or width * height * 4 > max_decoded:
        raise ValueError('Avatar dimensions exceed limits')


def _validate_webp(raw):
    if len(raw) < 20 or raw[:4] != b'RIFF' or raw[8:12] != b'WEBP':
        raise ValueError('WebP header is invalid')
    if struct.unpack_from('<I', raw, 4)[0] + 8 != len(raw):
        raise ValueError('WebP has trailing or truncated data')
    offset = 12
    chunks = []
    while offset < len(raw):
        if offset + 8 > len(raw):
            raise ValueError('WebP chunk is truncated')
        kind = raw[offset:offset + 4]
        length = struct.unpack_from('<I', raw, offset + 4)[0]
        end = offset + 8 + length + (length & 1)
        if length > MAX_ENCODED or end > len(raw):
            raise ValueError('WebP chunk length is invalid')
        if kind in {b'ANIM', b'ANMF'}:
            raise ValueError('Animated WebP is unsupported')
        if kind == b'VP8X' and (length < 10 or raw[offset + 8] & 2):
            raise ValueError('Animated or invalid WebP is unsupported')
        chunks.append(kind)
        offset = end
    if offset != len(raw) or not any(kind in chunks for kind in (b'VP8 ', b'VP8L', b'VP8X')):
        raise ValueError('WebP structure is invalid')


def normalize_avatar(raw: bytes, mime: str) -> dict:
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_ENCODED:
        raise ValueError('Avatar must be nonempty bytes no larger than 2 MiB')
    if mime == 'image/png':
        _validate_png(raw)
        expected = 'PNG'
    elif mime == 'image/webp':
        _validate_webp(raw)
        expected = 'WEBP'
    else:
        raise ValueError('Avatar MIME type must be image/png or image/webp')
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.format != expected:
                raise ValueError('Avatar MIME type does not match its bytes')
            width, height = image.size
            if width < 1 or height < 1 or width > MAX_DIMENSION or height > MAX_DIMENSION or width * height * 4 > MAX_DECODED:
                raise ValueError('Avatar dimensions exceed limits')
            if image.mode not in {'RGB', 'RGBA'}:
                raise ValueError('Avatar color mode must be RGB or RGBA')
            if getattr(image, 'is_animated', False) or getattr(image, 'n_frames', 1) != 1:
                raise ValueError('Animated avatars are unsupported')
            image.load()
            if image.mode == 'RGBA' and image.getchannel('A').getextrema()[1] == 0:
                raise ValueError('Fully transparent avatars are unsupported')
            image.thumbnail((256, 256), Image.Resampling.LANCZOS)
            if image.mode == 'RGBA' and image.getchannel('A').getextrema()[1] == 0:
                raise ValueError('Normalized avatar is fully transparent')
            clean = Image.new(image.mode, image.size)
            clean.paste(image)
            output = io.BytesIO()
            clean.save(output, format='PNG', optimize=True)
            normalized = output.getvalue()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as error:
        raise ValueError(f'Avatar image is invalid: {error}') from error
    if len(normalized) > MAX_OUTPUT:
        raise ValueError('Normalized avatar exceeds 512 KiB')
    return {'bytes': normalized, 'mime': 'image/png', 'width': clean.width,
            'height': clean.height, 'sha256': hashlib.sha256(normalized).hexdigest()}


def normalize_generated_image(raw: bytes, mime: str) -> dict:
    if mime != 'image/png' or not isinstance(raw, bytes) or not raw or len(raw) > 8 * 1024 * 1024:
        raise ValueError('Generated image must be a PNG no larger than 8 MiB')
    _validate_png(raw, 4096, 64 * 1024 * 1024, 8 * 1024 * 1024)
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.format != 'PNG' or image.mode not in {'RGB', 'RGBA'} or getattr(image, 'is_animated', False):
                raise ValueError('Generated image has an unsupported format')
            image.load()
            image.thumbnail((512, 512), Image.Resampling.LANCZOS)
            output = io.BytesIO()
            image.save(output, format='PNG')
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as error:
        raise ValueError('Generated image is invalid') from error
    return normalize_avatar(output.getvalue(), 'image/png')
