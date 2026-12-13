import pytest
from pypdf import PdfReader

from synthdoc.contracts import Content
from synthdoc.rendering import TemplateRegistry, render_local


@pytest.mark.parametrize('platform', ['reddit', 'instagram', 'x'])
def test_social_legacy_fields_survive_html_and_browser_pdf(tmp_path, platform):
    content = Content.model_validate({
        'title': 'Book exchange',
        'paragraphs': ['Bring a notebook for the evening exchange.'],
        'messages': [{'sender': 'Luma Vey', 'text': 'I will bring the blue notebook.'}],
        'fields': [
            {'label': 'Meeting place <east>', 'value': 'North reading alcove & desk'},
            {'label': 'Context', 'value': 'Archive circle'},
            {'label': 'Community', 'value': 'East reading table'},
        ],
    }).model_dump()
    html, _, _ = TemplateRegistry().render_html(content, 'social_media', platform)
    assert 'Meeting place &lt;east&gt;' in html
    assert 'North reading alcove &amp; desk' in html
    assert 'Archive circle' in html
    assert 'East reading table' in html
    assert content['title'] in html
    assert content['paragraphs'][0] in html
    assert content['messages'][0]['text'] in html
    result = render_local(content, 'social_media', tmp_path / f'{platform}.pdf',
                          output_format='pdf', platform=platform, viewport=(390, 900))
    text = ''.join(page.extract_text() or '' for page in PdfReader(result['path']).pages)
    assert 'North reading alcove & desk' in text


@pytest.mark.parametrize('platform', ['reddit', 'instagram', 'x'])
def test_explicit_social_context_does_not_hide_legacy_context_fields(platform):
    content = {'title': 'Evening notes', 'paragraphs': ['Bring a journal.'],
               'social': {'context': 'Atrium pages'},
               'fields': [{'label': 'Channel', 'value': 'West study wing'}]}
    html, _, _ = TemplateRegistry().render_html(content, 'social_media', platform)
    assert 'Atrium pages' in html
    assert 'West study wing' in html
