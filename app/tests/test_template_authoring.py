from pathlib import Path
from types import SimpleNamespace

import pytest

from synthdoc.routing import Result
from synthdoc.template_authoring import author_template, load_authored_registry, validate_template


HTML = '<!doctype html><html><head><style>{{ stylesheet | safe }}</style></head><body class="theme-{{ theme }}"><h1>{{ content.title }}</h1><p>{{ content.get("paragraphs", [""])[0] }}</p>{% if marker %}<footer>SYNTHETIC FICTIONAL DOCUMENT</footer>{% endif %}</body></html>'
CSS = 'body { color: #123; }'


class Backend:
    def __init__(self, html=HTML, css=CSS):
        self.html = html
        self.css = css
        self.calls = []

    def invoke(self, spec, effort, schema, messages, output_tokens):
        self.calls.append((spec.model, schema.__name__, messages, output_tokens))
        return Result({'html': self.html, 'css': self.css}, {'input_tokens': 100, 'output_tokens': 50})


def spec(model='codex:test'):
    return SimpleNamespace(model=model)


def test_author_and_reuse_versioned_template(tmp_path):
    backend = Backend()
    first = author_template(spec(), 'messaging', 'discord', 'Fictional local chat', tmp_path, backend=backend)
    assert first['reused'] is False
    assert first['usage']['input_tokens'] == 100
    registry = load_authored_registry(tmp_path, 'messaging', 'discord')
    html, template, version = registry.render_html({'title': '<Fictional>', 'paragraphs': ['Sample text']}, 'messaging', 'discord', marker=True)
    assert '&lt;Fictional&gt;' in html
    assert 'Sample text' in html
    assert 'SYNTHETIC FICTIONAL DOCUMENT' in html
    assert template.template_id.endswith(first['version'])
    assert len(version) == 16
    ordinary, _, _ = registry.render_html({'title': 'Book swap', 'paragraphs': ['Arrive at noon']},
                                          'messaging', 'discord', marker=False)
    assert 'SYNTHETIC FICTIONAL DOCUMENT' not in ordinary
    second = author_template(spec(), 'messaging', 'discord', 'Same request', tmp_path, backend=backend)
    assert second['reused'] is True
    assert second['version'] == first['version']
    backend.css = 'body { color: #456; }'
    third = author_template(spec(), 'messaging', 'discord', 'Updated theme', tmp_path, backend=backend)
    assert third['version'] != first['version']
    assert Path(first['path']).is_dir()
    assert load_authored_registry(tmp_path, 'messaging', 'discord', first['version']).version == first['version']


@pytest.mark.parametrize('html,css', [
    ('<script>bad()</script>' + HTML, CSS),
    ('<img src="https://bad.invalid/pixel">' + HTML, CSS),
    (HTML, 'body { background: url(https://bad.invalid/pixel); }'),
    ('{% include "secret.html" %}' + HTML, CSS),
    (HTML.replace('{{ content.title }}', '{{ content.title | safe }}'), CSS),
])
def test_rejects_hostile_templates_before_storage(tmp_path, html, css):
    backend = Backend(html, css)
    with pytest.raises(ValueError):
        author_template(spec(), 'messaging', 'discord', 'Brief', tmp_path, backend=backend)
    assert not (tmp_path / 'messaging').exists()


def test_authoring_requires_codex_and_safe_paths(tmp_path):
    backend = Backend()
    with pytest.raises(ValueError, match='Codex'):
        author_template(spec('openai:test'), 'messaging', 'discord', 'Brief', tmp_path, backend=backend)
    with pytest.raises(ValueError, match='safe identifiers'):
        author_template(spec(), '../outside', 'discord', 'Brief', tmp_path, backend=backend)
    assert backend.calls == []


def test_tampered_version_cannot_be_loaded(tmp_path):
    result = author_template(spec(), 'messaging', 'discord', 'Brief', tmp_path, backend=Backend())
    Path(result['path'], 'template.css').write_text('body { color: red; }')
    with pytest.raises(ValueError, match='recorded version'):
        load_authored_registry(tmp_path, 'messaging', 'discord')


def test_fixture_validation_requires_safe_title_and_marker():
    with pytest.raises(ValueError, match='visible synthetic marker'):
        validate_template({'html': HTML.replace('SYNTHETIC FICTIONAL DOCUMENT', ''), 'css': CSS})


def test_unmarked_template_rejects_static_origin_label():
    labeled = HTML.replace('<h1>{{ content.title }}</h1>', '<div>Fictional Office</div><h1>{{ content.title }}</h1>')
    with pytest.raises(ValueError, match='fabrication-origin label'):
        validate_template({'html': labeled, 'css': CSS})


def test_generation_uses_authored_template_when_catalog_has_version(tmp_path):
    import hashlib

    from helpers import FakeBackend
    from synthdoc.config import Settings
    from synthdoc.contracts import Request
    from synthdoc.fixtures import generate_identity
    from synthdoc.new_workflow import ArtifactWorkflow
    from test_contracts import settings_data

    settings = Settings.model_validate(settings_data(tmp_path))
    catalog = Path(settings.data_dir) / 'templates'
    authored = author_template(spec(), 'messaging', 'discord', 'Fictional chat', catalog, backend=Backend())

    def renderer(content, category, path, **options):
        path.write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 24)
        selected = options['registry'].resolve(category, options['platform'])
        return dict(path=str(path), format='png', synthetic=True,
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    template_id=selected.template_id, template_version=authored['version'])

    backend = FakeBackend()
    backend.responses['Content'].append(dict(title='Archive chat', paragraphs=[], messages=[dict(
        sender=generate_identity(1, job_id='JOB_AUTHORED_CHAT').identity_id, timestamp='2026-11-25T18:00:00',
        text=' '.join(f'word{index}' for index in range(80)))]))
    result = ArtifactWorkflow(settings, backend, renderer).run(
        Request(job_id='JOB_AUTHORED_CHAT', category='messaging', platform='discord', artifact_type='discord',
                message_count={'minimum': 1, 'maximum': 1}, output_formats=['png'], topic='Fictional chat', target_words=80),
    )

    assert result['status'] == 'approved'
    assert result['artifacts'][0]['template_id'].endswith(authored['version'])
