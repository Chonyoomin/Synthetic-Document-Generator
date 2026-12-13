from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from social_helpers import desktop_social_content
from webpage_helpers import webpage_content
from synthdoc.addressing import context_address
from synthdoc.rendering import TemplateRegistry
from synthdoc.web_addresses import webpage_address


ROOT = Path(__file__).parents[1] / 'synthdoc' / 'templates'


def chrome(surface, address, version):
    environment = Environment(loader=FileSystemLoader(ROOT), autoescape=select_autoescape(['html']), undefined=StrictUndefined)
    return environment.get_template('desktop_base.html').render(
        language='en', content={'title': 'Reading Room Plans'}, stylesheet='', theme='light',
        surface=surface, platform='reddit', marker=False,
        desktop={'app_title': 'Reddit', 'address': address, 'address_version': version},
    )


def test_new_browser_address_is_escaped_visible_text_without_navigation():
    html = chrome('desktop_web', 'reddit.example/r/reading-room&notes', 1)
    assert '<span data-required="browser-address">reddit.example/r/reading-room&amp;notes</span>' in html
    assert '<a ' not in html
    assert 'href=' not in html
    assert 'src=' not in html


def test_legacy_browser_and_desktop_app_do_not_get_canonical_address_marker():
    legacy = chrome('desktop_web', 'circle.atrium.example', 0)
    app = chrome('desktop_app', 'reddit.example/r/reading-room', 1)
    assert 'circle.atrium.example' in legacy
    assert 'data-required="browser-address"' not in legacy
    assert 'data-required="browser-address"' not in app
    assert 'desktop-browser-toolbar' not in app


@pytest.mark.parametrize('view', ('article', 'landing_page', 'forum_thread', 'support_page'))
def test_new_webpage_browser_address_matches_saved_page_metadata(view):
    source = webpage_content()
    kind = 'landing' if view == 'landing_page' else view
    address = webpage_address(source['webpage']['site_name'], source['title'], kind, source['webpage']['host'])
    source['webpage'].update(path=address['path'], url_derivation_version=1)
    source['web_address'] = address
    html, _, _ = TemplateRegistry().render_html(source, 'webpage', view, surface='desktop_web')
    assert f'<span data-required="browser-address">{address["address"]}</span>' in html
    assert source['webpage']['host'] in address['address']
    assert address['title_slug'] in address['address'] or view == 'landing_page'


@pytest.mark.parametrize('platform', ('reddit', 'instagram', 'x', 'youtube_comments', 'livestream_chat'))
def test_social_video_browser_address_matches_platform_and_post_context(platform):
    source = desktop_social_content(platform)
    category = 'video_platform' if platform in {'youtube_comments', 'livestream_chat'} else 'social_media'
    source['web_address'] = context_address(source, category, platform)
    html, _, _ = TemplateRegistry().render_html(source, category, platform, surface='desktop_web')
    address = source['web_address']['address']
    assert f'<span data-required="browser-address">{address}</span>' in html
    assert source['web_address']['host'] != 'circle.atrium.example'
    assert source['web_address']['title_slug'] in address
