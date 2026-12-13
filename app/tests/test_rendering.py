import shutil
import struct
import sys
import types
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

from synthdoc.rendering import TemplateRegistry, _validate_pdf_content, render_local


def test_registry_covers_formats_and_escapes_content():
    registry = TemplateRegistry()
    html, spec, version = registry.render_html(
        {'title': '<script>alert(1)</script>', 'messages': [{'sender': 'A', 'text': '<img src="https://bad.invalid">'}]},
        'messaging', platform='discord')
    assert spec.default_format == 'png'
    assert len(version) == 16
    assert '&lt;script&gt;' in html
    assert '&lt;img src=' in html
    assert 'SYNTHETIC FICTIONAL DOCUMENT' not in html
    assert registry.resolve('medical_record').default_format == 'pdf'
    official_html, _, _ = registry.render_html({'title': 'Invented clinical note'}, 'medical_record', marker=False)
    assert 'SYNTHETIC FICTIONAL DOCUMENT' not in official_html
    with pytest.raises(ValueError, match='No template'):
        registry.resolve('unknown')


def test_registry_blocks_external_template_resources(tmp_path):
    root = tmp_path / 'templates'
    shutil.copytree(Path(__file__).parents[1] / 'synthdoc' / 'templates', root)
    (root / 'artifact.css').write_text('body { background: url(https://bad.invalid/pixel); }')
    with pytest.raises(ValueError, match='external resource'):
        TemplateRegistry(root).render_html({'title': 'Test'}, 'medical')
    (root / 'artifact.css').write_text('body { color: black; }')
    (root / 'messaging.html').write_text('<script src="https://bad.invalid/code.js"></script>')
    with pytest.raises(ValueError, match='unsupported resource'):
        TemplateRegistry(root).render_html({'title': 'Test'}, 'messaging')


def test_mvp_categories_have_distinct_templates_and_rendered_text():
    registry = TemplateRegistry()
    content = {
        'title': 'Fictional Example',
        'fields': [{'label': 'Record ID', 'value': 'SYN-123'}],
        'paragraphs': ['All details in this example are invented.'],
        'messages': [{'sender': 'Person A', 'text': 'Hello from a fictional chat.', 'timestamp': '10:00'}],
    }
    layouts = {}
    for category in ('messaging', 'medical', 'insurance'):
        html, spec, version = registry.render_html(content, category, marker=False)
        layouts[category] = (spec.html_file, spec.css_file, version)
        assert 'Fictional Example' in html
        assert 'SYN-123' in html if category != 'messaging' else 'Hello from a fictional chat.' in html
        assert 'All details in this example are invented.' in html
    assert len(set(layouts.values())) == 3
    assert 'SYNTHETIC FICTIONAL DOCUMENT' not in registry.render_html(content, 'medical', marker=False)[0]
    assert 'SYNTHETIC FICTIONAL DOCUMENT' not in registry.render_html(content, 'insurance', marker=False)[0]
    assert 'Clinical narrative' in registry.render_html(content, 'medical')[0]
    assert 'Policy and claim details' in registry.render_html(content, 'insurance')[0]


def test_playwright_render_uses_local_content_and_blocks_requests(tmp_path, monkeypatch):
    calls = []
    trigger = [False]
    class Route:
        request = types.SimpleNamespace(url='https://bad.invalid/pixel')
        def abort(self):
            calls.append('aborted')
    class Page:
        def __init__(self, context):
            self.context = context
        def set_content(self, html, wait_until):
            calls.append(('content', html, wait_until))
            if trigger[0]:
                self.context.handler(Route())
        def evaluate(self, script):
            return {'width': False, 'height': False}
        def screenshot(self, path, full_page):
            Path(path).write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 8 + struct.pack('>II', 390, 844))
    class Context:
        def route(self, pattern, handler):
            calls.append(('route', pattern))
            self.handler = handler
        def new_page(self):
            return Page(self)
    class Browser:
        def new_context(self, **kwargs):
            calls.append(('viewport', kwargs['viewport']))
            return Context()
        def close(self):
            calls.append('closed')
    class Playwright:
        chromium = types.SimpleNamespace(launch=lambda **kwargs: Browser())
    class Session:
        def __enter__(self):
            return Playwright()
        def __exit__(self, *args):
            pass
    package = types.ModuleType('playwright')
    module = types.ModuleType('playwright.sync_api')
    module.sync_playwright = Session
    monkeypatch.setitem(sys.modules, 'playwright', package)
    monkeypatch.setitem(sys.modules, 'playwright.sync_api', module)
    output = tmp_path / 'screen.png'
    result = render_local({'title': 'Fictional chat'}, 'messaging', output)
    assert result['format'] == 'png'
    assert result['template_id'] == 'messaging'
    assert output.exists()
    assert ('route', '**/*') in calls
    assert 'closed' in calls
    trigger[0] = True
    blocked_output = tmp_path / 'blocked.png'
    with pytest.raises(ValueError, match='network request'):
        render_local({'title': 'Fictional chat'}, 'messaging', blocked_output)
    assert 'aborted' in calls
    assert not blocked_output.exists()


def test_renderer_rejects_overflow_without_output(tmp_path, monkeypatch):
    def overflow(*args):
        raise ValueError('Template content overflows the requested viewport')
    monkeypatch.setattr('synthdoc.rendering._browser_render', overflow)
    output = tmp_path / 'screen.png'
    with pytest.raises(ValueError, match='overflows'):
        render_local({'title': 'Test'}, 'messaging', output)
    assert not output.exists()


def test_pdf_rejects_missing_content_before_publish(tmp_path, monkeypatch):
    def empty_pdf(html, destination, native_library_dir=None):
        writer = PdfWriter()
        writer.add_blank_page(width=612, height=792)
        with Path(destination).open('wb') as stream:
            writer.write(stream)
    monkeypatch.setattr('synthdoc.rendering._native_pdf', empty_pdf)
    output = tmp_path / 'medical.pdf'
    with pytest.raises(ValueError, match='no extractable text'):
        render_local({'title': 'Expected clinical title'}, 'medical', output)
    assert not output.exists()


def test_pdf_validation_checks_title_and_key_text():
    reader = types.SimpleNamespace(pages=[types.SimpleNamespace(extract_text=lambda: 'Clinical title\nVisible paragraph')])
    _validate_pdf_content(reader, {'title': 'Clinical title', 'paragraphs': ['Visible paragraph']})
    with pytest.raises(ValueError, match='missing expected content'):
        _validate_pdf_content(reader, {'title': 'Clinical title', 'paragraphs': ['Missing paragraph']})


def test_financial_rows_totals_and_theme(tmp_path):
    content = {
        'title': 'Fictional receipt',
        'line_items': [
            {'description': 'Sample service', 'quantity': 2, 'unit_price': 12.50, 'total': 25.00},
            {'description': 'Sample fee', 'quantity': 1, 'unit_price': 3.00, 'total': 3.00},
        ],
    }
    registry = TemplateRegistry()
    html, spec, _ = registry.render_html(content, 'financial', marker=False, theme='dark')
    assert spec.html_file == 'financial.html'
    assert spec.css_file == 'financial.css'
    assert 'theme-dark' in html
    for value in ('Sample service', 'Sample fee', '12.50', '25.00', '3.00', '28.00'):
        assert value in html
    assert 'SYNTHETIC FICTIONAL DOCUMENT' not in html
    with pytest.raises(ValueError, match='theme'):
        registry.render_html(content, 'financial', theme='unknown')
    library = Path(__file__).parents[2] / '.runtime' / 'pdf' / 'lib'
    if not library.is_dir():
        pytest.skip('Native WeasyPrint libraries are unavailable')
    output = tmp_path / 'receipt.pdf'
    render_local(content, 'financial', output, theme='dark', native_library_dir=library)
    text = ''.join(page.extract_text() for page in PdfReader(output).pages)
    assert 'Sample service' in text
    assert 'Sample fee' in text
    assert '28.00' in text
    assert 'SYNTHETIC FICTIONAL DOCUMENT' not in text
