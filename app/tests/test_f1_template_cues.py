from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from email_helpers import email_content
from webpage_helpers import webpage_content
from synthdoc.rendering import TemplateRegistry
from synthdoc.web_addresses import desktop_address_v2, webpage_address_v2


ROOT = Path(__file__).parents[1] / 'synthdoc' / 'templates'
ORIGIN = ('SYNTHETIC FICTIONAL DOCUMENT', 'FICTIONAL SAMPLE', 'Fictional synthetic document', 'Synthetic Document System')


def render(name, version, marker=True):
    environment = Environment(loader=FileSystemLoader(ROOT), autoescape=select_autoescape(['html']), undefined=StrictUndefined)
    return environment.get_template(name).render(
        language='en', content={'title': 'Evening notes', 'paragraphs': ['The sample arrived at dawn.'],
                                'fields': [{'label': 'Place', 'value': 'North alcove'}], 'messages': []},
        stylesheet='', theme='light', category='document', platform='article', surface='desktop_web',
        desktop={'app_title': 'Atrium Notes', 'address': 'atrium-notes.org/articles/evening-notes',
                 'address_version': 2}, presentation=None, marker=marker,
        time_context=None, phone_clock='', format_time=lambda value, style='datetime': value,
        presentation_policy_version=version, document={'document_id': 'DOC_1', 'version': 1},
    )


@pytest.mark.parametrize('name', ('base.html', 'medical.html', 'insurance.html', 'financial.html',
                                  'report.html', 'screen.html', 'messaging.html', 'desktop_base.html'))
def test_new_policy_suppresses_system_origin_cues_even_when_marker_is_requested(name):
    html = render(name, 2)
    assert not any(cue in html for cue in ORIGIN)
    assert '<meta name="author"' not in html
    assert '<meta name="description"' not in html
    assert 'The sample arrived at dawn.' in html or name in {'base.html', 'desktop_base.html'}


@pytest.mark.parametrize('name', ('base.html', 'medical.html', 'insurance.html', 'financial.html',
                                  'report.html', 'screen.html', 'messaging.html', 'desktop_base.html'))
def test_legacy_marker_branch_remains_available_for_saved_versions(name):
    assert any(cue in render(name, 1) for cue in ORIGIN)


def test_new_browser_address_is_inert_escaped_text_and_metadata_free():
    html = render('desktop_base.html', 2)
    assert '<span data-required="browser-address">atrium-notes.org/articles/evening-notes</span>' in html
    assert 'example' not in html.casefold()
    assert '<a ' not in html and 'href=' not in html


def test_registry_passes_new_policy_to_normal_document_template():
    content = {'title': 'Evening archive notes', 'paragraphs': ['The reading circle met by the north shelf.'],
               'presentation_policy_version': 2}
    html, _, _ = TemplateRegistry().render_html(content, 'document', marker=True)
    assert 'Evening archive notes' in html
    assert not any(cue in html for cue in ORIGIN)


def test_registry_keeps_new_forum_address_visible_without_origin_metadata():
    content = webpage_content()
    address = webpage_address_v2('Atrium Notes', content['title'], 'forum_thread')
    content['webpage'].update(host=address['host'], path=address['path'], url_derivation_version=2)
    content.update(web_address=address, presentation_policy_version=2)
    html, _, _ = TemplateRegistry().render_html(content, 'webpage', 'forum_thread', marker=True, surface='desktop_web')
    assert f'<span data-required="browser-address">{address["address"]}</span>' in html
    assert 'example' not in html.casefold()
    assert not any(cue in html for cue in ORIGIN)


def test_registry_displays_public_style_email_as_inert_text():
    content = email_content()
    names = {'Luma Vey': 'luma.vey@atrium-notes.net',
             'Eren Solm': 'eren.solm@atrium-notes.net',
             'Navi Orrel': 'navi.orrel@atrium-notes.net'}
    for party in [content['email']['sender'], *content['email']['to'], *content['email']['cc']]:
        party['address'] = names[party['name']]
    for row in content['email']['inbox']:
        row['sender']['address'] = names[row['sender']['name']]
    content['web_address'] = desktop_address_v2('email', 'gmail', 'Inbox', content['title'])
    content['presentation_policy_version'] = 2
    html, _, _ = TemplateRegistry().render_html(content, 'email', 'gmail', marker=True, surface='desktop_web')
    assert 'luma.vey@atrium-notes.net' in html
    assert 'gmail.com/mail/inbox/evening-update' in html
    assert 'example' not in html.casefold()
    assert not any(cue in html for cue in ORIGIN)
    assert 'mailto:' not in html and 'href=' not in html
