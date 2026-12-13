import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path


DEFAULT_MODEL = 'gpt-6-sol'


def image_prompt(recipe):
    if recipe['kind'] == 'product':
        return 'Create a realistic original product photograph of this wholly invented product: ' + recipe['description'] + '. No real brand, logo, trademark, readable text, or existing product design. One product, clean composition.'
    if recipe.get('composition') == 'dating-profile-card':
        return 'Create one original photographic dating-profile portrait of a wholly invented adult person. Vertical editorial composition, chest-up or three-quarter view, natural light, tasteful everyday clothing, detailed background, subject centered with room near the lower edge for a text overlay. No text, logo, celebrity likeness, real person reference, or existing app imagery.'
    style = recipe['style_id'].split('-')[0]
    appearance = 'Abstract shapes, no face.' if style == 'abstract' or recipe['kind'] == 'group' else 'Friendly illustrated portrait.' if style == 'illustration' else 'Natural photographic head and shoulders portrait.'
    return 'Create a single original profile picture for a wholly invented person. ' + appearance + ' Centered square composition, no text, logo, celebrity likeness, or real person reference.'


def generate_image(recipe):
    executable = shutil.which(os.environ.get('SYNTHDOC_CODEX_BIN', 'codex'))
    if executable is None:
        raise ValueError('Image generation requires the installed Codex CLI and a Codex login')
    model = os.environ.get('SYNTHDOC_IMAGE_CODEX_MODEL', DEFAULT_MODEL)
    if not model or model.startswith('-') or any(character.isspace() for character in model):
        raise ValueError('Invalid Codex image route model')
    timeout = float(os.environ.get('SYNTHDOC_CODEX_IMAGE_TIMEOUT_SECONDS', '300'))
    if not 0 < timeout <= 1800:
        raise ValueError('Codex image timeout must be between 0 and 1800 seconds')
    root = (Path(os.environ.get('CODEX_HOME', Path.home() / '.codex')) / 'generated_images').resolve()
    existing = {path.resolve() for path in root.glob('*/*.png')} if root.exists() else set()
    with tempfile.TemporaryDirectory(prefix='synthdoc-codex-image-') as temporary:
        directory = Path(temporary)
        result_path = directory / 'result.txt'
        command = [executable, 'exec', '--ignore-user-config', '--ephemeral', '--skip-git-repo-check',
                   '--sandbox', 'read-only', '--cd', str(directory), '--json', '--color', 'never',
                   '--model', model, '--output-last-message', str(result_path),
                   '-c', 'approval_policy="never"', '-c', 'project_doc_max_bytes=0']
        for feature in ('shell_tool', 'apps', 'browser_use', 'computer_use', 'multi_agent'):
            command.extend(['--disable', feature])
        command.extend(['--enable', 'image_generation', '-'])
        prompt = 'Use the built-in image generation tool exactly once. Generate this image: ' + image_prompt(recipe) + '\nDo not use shell, API calls, or external resources. Return only the absolute path to the generated PNG.'
        started = time.time()
        try:
            response = subprocess.run(command, input=prompt, text=True, capture_output=True,
                                      cwd=directory, timeout=timeout, check=False)
        except subprocess.TimeoutExpired as error:
            raise ValueError('Codex image generation timed out') from error
        if response.returncode or not result_path.is_file():
            raise ValueError('Codex CLI image generation failed')
        if result_path.stat().st_size > 4096:
            raise ValueError('Codex CLI returned an invalid image path')
        raw_path = Path(result_path.read_text().strip())
        if not raw_path.is_absolute() or raw_path.suffix.lower() != '.png':
            raise ValueError('Codex CLI returned an invalid image path')
        try:
            raw_relative = raw_path.relative_to(root)
            if any((root / Path(*raw_relative.parts[:index])).is_symlink() for index in range(1, len(raw_relative.parts) + 1)):
                raise ValueError('Codex CLI image path traverses a symlink')
            path = raw_path.resolve(strict=True)
            path.relative_to(root)
        except (OSError, ValueError) as error:
            raise ValueError('Codex CLI image path is outside its generated image directory') from error
        if path in existing or not path.is_file() or path.stat().st_mtime < started - 2 or path.stat().st_size > 8 * 1024 * 1024:
            raise ValueError('Codex CLI returned no fresh bounded PNG')
        try:
            raw = path.read_bytes()
        finally:
            path.unlink()
            try:
                path.parent.rmdir()
            except OSError:
                pass
        return raw, 'image/png'
