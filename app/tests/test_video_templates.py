from pathlib import Path

import pytest
from pypdf import PdfReader

from synthdoc.contracts import Content
from synthdoc.rendering import TemplateRegistry, render_local


def video_content():
    return Content.model_validate({
        'title': 'Evening archive notes',
        'paragraphs': ['A short update from the reading room.'],
        'social': {'context': 'Atrium pages', 'author': 'Luma Vey', 'handle': 'luma_vey',
                   'comments': 3, 'views': 42, 'chat_mode': 'Live chat'},
        'messages': [
            {'message_id': 'first', 'sender': 'Luma Vey', 'text': 'First note <east>.', 'timestamp': '2026-11-25T09:40:00'},
            {'message_id': 'second', 'sender': 'Eren Solm', 'text': 'Second note & update.', 'timestamp': '2026-11-25T09:41:00'},
            {'parent_id': 'first', 'sender': 'Luma Vey', 'text': 'Third note answers the first.', 'timestamp': '2026-11-25T09:42:00'},
        ],
        'fields': [{'label': 'Meeting place <east>', 'value': 'North reading alcove & desk'},
                   {'label': 'Channel', 'value': 'West study wing'}],
    }).model_dump()


@pytest.mark.parametrize('platform', ['youtube_comments', 'livestream_chat'])
def test_video_aliases_keep_text_escaping_order_and_distinct_templates(platform):
    content = video_content()
    registry = TemplateRegistry()
    html, spec, version = registry.render_html(content, 'video_platform', platform)
    aliased, alias_spec, alias_version = registry.render_html(content, 'video_comments', platform)
    assert spec.template_id == alias_spec.template_id == platform
    assert version == alias_version
    assert spec.html_file == f'{platform}.html'
    for value in ['Evening archive notes', 'A short update from the reading room.', 'Atrium pages',
                  'First note &lt;east&gt;.', 'Second note &amp; update.', 'Third note answers the first.',
                  'Meeting place &lt;east&gt;', 'North reading alcove &amp; desk', 'West study wing']:
        assert value in html and value in aliased
    expected = ['First note', 'Third note', 'Second note'] if platform == 'youtube_comments' else ['First note', 'Second note', 'Third note']
    assert [html.index(value) for value in expected] == sorted(html.index(value) for value in expected)
    assert 'SYNTHETIC FICTIONAL DOCUMENT' not in html
    assert 'PERSON_' not in html
    other = 'livestream_chat' if platform == 'youtube_comments' else 'youtube_comments'
    assert version != registry.render_html(content, 'video_platform', other)[2]
    assert registry.resolve('video_comments').template_id == 'video_comments'


@pytest.mark.parametrize('platform', ['youtube_comments', 'livestream_chat'])
def test_video_browser_pdf_keeps_every_source_field_and_message(tmp_path, platform):
    content = video_content()
    result = render_local(content, 'video_comments', tmp_path / f'{platform}.pdf',
                          output_format='pdf', platform=platform, viewport=(390, 900))
    text = ''.join(page.extract_text() or '' for page in PdfReader(result['path']).pages)
    assert 'North reading alcove & desk' in text
    assert 'West study wing' in text
    assert 'Third note answers the first.' in text


@pytest.mark.parametrize('category', ['video_platform', 'video_comments'])
@pytest.mark.parametrize('platform', ['youtube_comments', 'livestream_chat'])
def test_authored_video_template_precedes_builtin_for_both_category_names(tmp_path, category, platform):
    from helpers import FakeBackend
    from synthdoc.config import Settings
    from synthdoc.new_workflow import ArtifactWorkflow
    from synthdoc.template_authoring import author_template
    from test_contracts import settings_data
    from test_template_authoring import Backend, spec

    settings = Settings.model_validate(settings_data(tmp_path))
    catalog = Path(settings.data_dir) / 'templates'
    authored = author_template(spec(), category, platform, 'Local archive conversation', catalog, backend=Backend())
    workflow = ArtifactWorkflow(settings, FakeBackend())
    registry = workflow._template_registry('video_comments', platform)
    html, selected, _ = registry.render_html(video_content(), 'video_comments', platform)
    assert selected.template_id == f'{category}/{platform}/{authored["version"]}'
    assert 'Evening archive notes' in html
