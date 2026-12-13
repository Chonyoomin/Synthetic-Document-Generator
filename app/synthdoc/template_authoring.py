import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from jinja2 import FileSystemLoader, StrictUndefined, select_autoescape
from jinja2.sandbox import SandboxedEnvironment
from pydantic import Field

from .contracts import Contract, resolve_surface_platform
from .rendering import SCREEN_CATEGORIES, TemplateRegistry, TemplateSpec, _safe_html, desktop_context


class AuthoredTemplate(Contract):
    html: str = Field(min_length=1, max_length=100000)
    css: str = Field(min_length=1, max_length=100000)


def _segment(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,63}', value):
        raise ValueError('Category and platform must be short safe identifiers')
    return value


def _no_symlinks(path):
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError('Template storage cannot use symlinks')


def _sandbox(root):
    env = SandboxedEnvironment(loader=FileSystemLoader(root),
                               autoescape=select_autoescape(['html', 'xml']), undefined=StrictUndefined)
    return env


def _scope(category, platform, surface):
    category, platform = _segment(category), _segment(platform)
    if surface not in {'mobile', 'desktop_app', 'desktop_web'}:
        raise ValueError('Unknown authored template surface')
    if surface != 'mobile':
        platform, _, _ = resolve_surface_platform('video_platform' if category == 'video_comments' else category,
                                                  platform, '', surface)
    return category, platform


def _version(html, css, surface, shared):
    source = html + '\x00' + css
    if surface != 'mobile':
        source = surface + '\x00' + source + '\x00' + '\x00'.join(name + '\x00' + shared[name] for name in sorted(shared))
    return hashlib.sha256(source.encode()).hexdigest()[:16]


def validate_template(template, surface='mobile'):
    template = AuthoredTemplate.model_validate(template)
    html, css = template.html, template.css
    if '<!--' in html or '/*' in css:
        raise ValueError('Template comments are not allowed')
    if re.search(r'(?i)@import|url\s*\(|expression\s*\(|behavior\s*:', css):
        raise ValueError('Template CSS cannot load resources or execute expressions')
    if re.search(r'(?i)@import|url\s*\(|<\s*(?:base|link|svg)\b|<\s*meta\b[^>]*http-equiv', html):
        raise ValueError('Template HTML cannot load resources or redirect the browser')
    if re.search(r'{%\s*(?:set|import|from|include|extends|macro|call|with|filter|block|raw|do)\b', html):
        raise ValueError('Template has an unsupported Jinja statement')
    safe_filters = re.findall(r'\|\s*safe\b', html)
    if safe_filters != ['| safe'] and safe_filters != ['|safe']:
        raise ValueError('Only the trusted stylesheet may use the safe filter')
    if not re.search(r'{{\s*stylesheet\s*\|\s*safe\s*}}', html):
        raise ValueError('Template must embed its validated stylesheet')
    if 'content.title' not in html or 'SYNTHETIC FICTIONAL DOCUMENT' not in html:
        raise ValueError('Template must render title and visible synthetic marker')
    if surface != 'mobile' and 'data-required' not in html:
        raise ValueError('Desktop templates must label required text with data-required')
    _safe_html(html)
    env = SandboxedEnvironment(autoescape=select_autoescape(['html', 'xml']), undefined=StrictUndefined)
    rendered = env.from_string(html).render(
        content={'title': '<Fictional title>', 'paragraphs': ['Fixture paragraph'],
                 'messages': [], 'fields': [], 'line_items': []},
        category='fictional', platform='fictional', marker=True, language='en', theme='light',
        surface=surface, desktop=desktop_context('webpage', 'article', surface), stylesheet=css)
    _safe_html(rendered)
    if '&lt;Fictional title&gt;' not in rendered or 'SYNTHETIC FICTIONAL DOCUMENT' not in rendered:
        raise ValueError('Template did not safely render title and synthetic marker')
    unmarked = env.from_string(html).render(
        content={'title': 'Ordinary title', 'paragraphs': ['Ordinary paragraph'],
                 'messages': [], 'fields': [], 'line_items': []},
        category='ordinary', platform='ordinary', marker=False, language='en', theme='light',
        surface=surface, desktop=desktop_context('webpage', 'article', surface), stylesheet=css)
    _safe_html(unmarked)
    if 'SYNTHETIC FICTIONAL DOCUMENT' in unmarked:
        raise ValueError('Template must show the synthetic marker only when requested')
    visible_unmarked = re.sub(r'<style\b[^>]*>.*?</style>', '', unmarked, flags=re.I | re.S)
    if re.search(r'\b(?:fictional|synthetic|fabricated|ai[- ]generated|fake (?:document|record)|not a real)\b', visible_unmarked, re.I):
        raise ValueError('Unmarked template contains a fabrication-origin label')
    return template


class AuthoredRegistry(TemplateRegistry):
    def __init__(self, catalog_root, category, platform, version=None, surface='mobile'):
        category, platform = _scope(category, platform, surface)
        base = Path(catalog_root).absolute() / category / platform
        if surface != 'mobile':
            base /= surface
        _no_symlinks(base)
        manifest = base / 'manifest.json'
        _no_symlinks(manifest)
        if not manifest.is_file():
            raise ValueError('No authored template is registered for this category and platform')
        data = json.loads(manifest.read_text(encoding='utf-8'))
        if data.get('surface', 'mobile') != surface:
            raise ValueError('Authored template manifest does not match surface')
        version = version or data.get('current_version')
        if not isinstance(version, str) or not re.fullmatch(r'[0-9a-f]{16}', version):
            raise ValueError('Invalid authored template version')
        root = base / version
        _no_symlinks(root)
        if not root.is_dir():
            raise ValueError('Authored template version was not found')
        _no_symlinks(root / 'template.html')
        _no_symlinks(root / 'template.css')
        authored = (root / 'template.html').read_text(encoding='utf-8')
        css = (root / 'template.css').read_text(encoding='utf-8')
        shared = {}
        if surface != 'mobile':
            for name in ('artifact.css', 'theme.css', 'desktop.css'):
                _no_symlinks(root / name)
                shared[name] = (root / name).read_text(encoding='utf-8')
        if _version(authored, css, surface, shared) != version:
            raise ValueError('Stored template does not match its recorded version')
        super().__init__(root)
        self.env = _sandbox(root)
        self.category = category
        self.platform = platform
        self.version = version
        self.surface = surface

    def resolve(self, category, platform=None, surface='mobile'):
        if surface != self.surface:
            raise ValueError('Authored template does not match the selected surface')
        aliases = {'video_comments': 'video_platform'}
        if aliases.get(category, category) != aliases.get(self.category, self.category) or (platform and platform != self.platform):
            raise ValueError('Authored template does not match the selected category and platform')
        default = 'png' if category in SCREEN_CATEGORIES else 'pdf'
        key = f'{self.category}/{self.platform}' + (f'/{surface}' if surface != 'mobile' else '')
        return TemplateSpec(f'{key}/{self.version}', category, 'template.html', 'template.css', default,
                            shared_css=('desktop.css',) if surface != 'mobile' else ())


def load_authored_registry(catalog_root, category, platform, version=None, surface='mobile'):
    return AuthoredRegistry(catalog_root, category, platform, version, surface)


def author_template(spec, category, platform, brief, catalog_root, *, effort=None,
                    output_tokens=4096, backend=None, surface='mobile'):
    category, platform = _scope(category, platform, surface)
    if not getattr(spec, 'model', '').startswith('codex:'):
        raise ValueError('Template authoring requires a configured Codex model')
    if not isinstance(brief, str) or not brief.strip() or len(brief) > 20000:
        raise ValueError('A concise template brief is required')
    if not isinstance(output_tokens, int) or output_tokens < 256:
        raise ValueError('Output token limit must be at least 256')
    root = Path(catalog_root).absolute() / category / platform
    if surface != 'mobile':
        root /= surface
    _no_symlinks(root)
    if backend is None:
        from .codex_backend import CodexBackend

        backend = CodexBackend()
    messages = [
        {'role': 'system', 'content': 'Create one reusable local HTML/CSS template. Return only structured html and css. '
         'Use Jinja variables content, category, platform, marker, language, theme, stylesheet, surface, desktop. '
         'Embed <style>{{ stylesheet | safe }}</style>, render {{ content.title }}, and show the literal '
         'SYNTHETIC FICTIONAL DOCUMENT only inside {% if marker %}...{% endif %}. '
         'Use autoescaped values, no scripts, remote references, comments or includes. '
         'For desktop surfaces include local inert window/browser chrome and data-required attributes on every '
         'requested title, paragraph, field, selected email, sender, timestamp and message. Never clip or hide required text.'},
        {'role': 'user', 'content': json.dumps({'category': category, 'platform': platform,
                                              'surface': surface, 'brief': brief}, ensure_ascii=False)},
    ]
    result = backend.invoke(spec, effort, AuthoredTemplate, messages, output_tokens)
    if result.error:
        raise ValueError(result.error)
    template = validate_template(result.data, surface)
    root.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).parent / 'templates'
    names = ('artifact.css', 'theme.css', 'desktop.css') if surface != 'mobile' else ('artifact.css', 'theme.css')
    shared = {name: (source / name).read_text(encoding='utf-8') for name in names}
    version = _version(template.html, template.css, surface, shared)
    target = root / version
    reused = target.exists()
    if not reused:
        temporary = Path(tempfile.mkdtemp(dir=root))
        try:
            (temporary / 'template.html').write_text(template.html, encoding='utf-8')
            (temporary / 'template.css').write_text(template.css, encoding='utf-8')
            for name in names:
                (temporary / name).write_text(shared[name], encoding='utf-8')
            os.replace(temporary, target)
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)
    else:
        _no_symlinks(target)
        if (target / 'template.html').read_text(encoding='utf-8') != template.html or (target / 'template.css').read_text(encoding='utf-8') != template.css:
            raise ValueError('Template version collision or modified stored template')
        if surface != 'mobile' and any((target / name).read_text(encoding='utf-8') != shared[name] for name in names):
            raise ValueError('Template shared styles do not match the recorded version')
    manifest = {'category': category, 'platform': platform, 'current_version': version, 'surface': surface}
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=root, delete=False) as stream:
        temporary_manifest = Path(stream.name)
        stream.write(json.dumps(manifest, sort_keys=True) + '\n')
    try:
        os.replace(temporary_manifest, root / 'manifest.json')
    finally:
        temporary_manifest.unlink(missing_ok=True)
    return {'category': category, 'platform': platform, 'surface': surface, 'version': version,
            'path': str(target), 'reused': reused, 'usage': result.usage}
