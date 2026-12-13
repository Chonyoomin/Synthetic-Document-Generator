import hashlib
import shutil
import struct
from pathlib import Path

import pytest
from email_helpers import email_content
from webpage_helpers import webpage_content

from synthdoc.contracts import Content, DESKTOP_PLATFORMS
from synthdoc.forum_addresses import forum_address
from synthdoc.rendering import TemplateRegistry, _browser_render, render_local
from synthdoc.template_authoring import author_template, load_authored_registry
from test_template_authoring import Backend, HTML, spec


DESKTOP_HTML = HTML.replace('<h1>', '<h1 data-required="title">').replace('<p>', '<p data-required="body">')


def test_all_desktop_routes_have_distinct_ids_hashes_and_local_chrome():
    registry = TemplateRegistry()
    identifiers, versions = set(), set()
    content = email_content()
    for (category, surface), platforms in DESKTOP_PLATFORMS.items():
        for platform in platforms:
            selected_content = webpage_content() if category == 'webpage' else content
            if category == 'forum':
                site={'generic_forum':'Cedar Circle','quora':'Quora','yahoo_answers':'Yahoo Answers','yahoo_news_comments':'Yahoo News'}[platform]
                forum=dict(platform=platform,site_name=site,context='Reading rooms',author='Luma Vey',published_at='2018-06-12T14:00:00+00:00')
                if platform=='quora':
                    forum['qa']=dict(answer_credentials={'reply':'Organizes the Cedar Circle shelves'})
                elif platform=='yahoo_answers':
                    forum['yahoo_answers']=dict(best_answer_id='reply',answer_levels={'reply':3})
                elif platform=='yahoo_news_comments':
                    forum['news']=dict(source_name='Alder Vale Ledger')
                selected_content=dict(presentation_policy_version=2,title='Reading room notes',paragraphs=['The reading room opens on Thursday.'],forum=forum,messages=[dict(message_id='reply',sender='Eren Solm',text='Clear labels will help visitors find their folders.',timestamp='2018-06-12T14:01:00+00:00')])
            if category == 'forum':
                selected_content = Content.model_validate(selected_content).model_dump(mode='json')
            html, selected, version = registry.render_html(selected_content, category, platform, surface=surface)
            assert selected.template_id == f'{surface}__{category}__{platform}'
            assert '/' not in selected.template_id
            assert selected.html_file.startswith('desktop_')
            assert 'data-required=' in html and selected_content['title'] in html and selected_content['paragraphs'][0] in html
            assert ('desktop-address' in html) if surface == 'desktop_web' else ('desktop-window-bar' in html)
            assert 'https://' not in html and 'http://' not in html
            if category == 'forum':
                assert forum_address(platform,site,selected_content['title'],'Reading rooms')['address'] in html
                assert '.example' not in html
            else:
                assert '.example' in html if surface == 'desktop_web' else True
            identifiers.add(selected.template_id)
            versions.add(version)
    assert len(identifiers) == len(versions) == sum(map(len, DESKTOP_PLATFORMS.values()))
    assert registry.resolve('email', 'hotmail', 'desktop_web') == registry.resolve('email', 'outlook', 'desktop_web')
    assert registry.render_html(content, 'email', 'hotmail', surface='desktop_web') == registry.render_html(content, 'email', 'outlook', surface='desktop_web')
    assert registry.resolve('video_comments', 'youtube_comments', 'desktop_web') == registry.resolve('video_platform', 'youtube_comments', 'desktop_web')
    assert registry.resolve('messaging', 'discord').template_id == 'messaging'


def test_desktop_hash_covers_shared_css_and_parent_template(tmp_path):
    source = Path(__file__).parents[1] / 'synthdoc' / 'templates'
    root = tmp_path / 'templates'
    shutil.copytree(source, root)
    registry = TemplateRegistry(root)
    initial = registry.fingerprint('email', 'gmail', 'desktop_web')
    mobile = registry.fingerprint('messaging', 'discord')
    with (root / 'desktop.css').open('a') as stream:
        stream.write('\n.desktop-address { border-width: 2px; }\n')
    changed = registry.fingerprint('email', 'gmail', 'desktop_web')
    assert changed != initial
    assert registry.fingerprint('messaging', 'discord') == mobile
    with (root / 'desktop_base.html').open('a') as stream:
        stream.write('\n')
    assert registry.fingerprint('email', 'gmail', 'desktop_web') != changed


def test_authored_surface_storage_and_lookup_preserve_mobile_versions(tmp_path):
    from helpers import FakeBackend
    from synthdoc.config import Settings
    from synthdoc.new_workflow import ArtifactWorkflow
    from test_contracts import settings_data

    settings = Settings.model_validate(settings_data(tmp_path))
    catalog = Path(settings.data_dir) / 'templates'
    mobile = author_template(spec(), 'messaging', 'discord', 'Conversation', catalog, backend=Backend())
    desktop = author_template(spec(), 'messaging', 'discord', 'Desktop conversation', catalog,
                              backend=Backend(DESKTOP_HTML), surface='desktop_web')
    assert Path(mobile['path']).parent == catalog / 'messaging' / 'discord'
    assert Path(desktop['path']).parent == catalog / 'messaging' / 'discord' / 'desktop_web'
    workflow = ArtifactWorkflow(settings, FakeBackend())
    mobile_registry = workflow._template_registry('messaging', 'discord')
    desktop_registry = workflow._template_registry('messaging', 'discord', surface='desktop_web')
    assert mobile_registry.resolve('messaging', 'discord').template_id == f'messaging/discord/{mobile["version"]}'
    assert desktop_registry.resolve('messaging', 'discord', 'desktop_web').template_id == f'messaging/discord/desktop_web/{desktop["version"]}'
    assert workflow._template_registry('messaging', 'discord', surface='desktop_app') is None
    with pytest.raises(ValueError, match='surface'):
        desktop_registry.resolve('messaging', 'discord')
    with pytest.raises(ValueError, match='surface'):
        mobile_registry.resolve('messaging', 'discord', 'desktop_web')
    assert load_authored_registry(catalog, 'messaging', 'discord', mobile['version']).version == mobile['version']


def test_authored_desktop_shared_css_is_pinned_and_integrity_checked(tmp_path, monkeypatch):
    import synthdoc.template_authoring as authoring

    package = tmp_path / 'package'
    shutil.copytree(Path(authoring.__file__).parent / 'templates', package / 'templates')
    monkeypatch.setattr(authoring, '__file__', str(package / 'template_authoring.py'))
    catalog = tmp_path / 'catalog'
    first = author_template(spec(), 'email', 'gmail', 'Inbox', catalog, backend=Backend(DESKTOP_HTML), surface='desktop_web')
    with (package / 'templates' / 'desktop.css').open('a') as stream:
        stream.write('\nbody { letter-spacing: .01px; }\n')
    second = author_template(spec(), 'email', 'gmail', 'Inbox', catalog, backend=Backend(DESKTOP_HTML), surface='desktop_web')
    assert first['version'] != second['version']
    old = load_authored_registry(catalog, 'email', 'gmail', first['version'], 'desktop_web')
    assert old.version == first['version']
    with (Path(first['path']) / 'desktop.css').open('a') as stream:
        stream.write('\nbody { color: red; }\n')
    with pytest.raises(ValueError, match='recorded version'):
        load_authored_registry(catalog, 'email', 'gmail', first['version'], 'desktop_web')


def test_desktop_artifact_id_and_version_validation_do_not_use_authored_parser(tmp_path, monkeypatch):
    from helpers import FakeBackend
    from synthdoc.config import Settings
    from synthdoc.new_workflow import ArtifactWorkflow
    from test_contracts import settings_data

    def browser(html, destination, output_format, width, height):
        destination.write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 8 + struct.pack('>II', width, height))

    monkeypatch.setattr('synthdoc.rendering._browser_render', browser)
    artifact = render_local(email_content(), 'email', tmp_path / 'desktop.png',
                            platform='hotmail', surface='desktop_web')
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), FakeBackend())
    arguments = (tmp_path / 'desktop.png', 'png', 'email', 'outlook', 'desktop_web', 'hotmail', {'width': 1440, 'height': 900})
    workflow._validate_render(artifact, *arguments)
    with pytest.raises(ValueError, match='version'):
        workflow._validate_render(dict(artifact, template_version='0' * 16), *arguments)
    with pytest.raises(ValueError, match='surface'):
        workflow._validate_render(dict(artifact, surface='mobile'), *arguments)


@pytest.mark.parametrize('body', [
    '<div style="height:20px;overflow:auto"><p data-required="body">Line one<br>Line two<br>Line three</p></div>',
    '<p data-required="body" style="position:absolute;top:80px;left:20px">Required message</p><div style="position:fixed;top:80px;left:0;width:500px;height:80px;background:white;z-index:9">Toolbar</div>',
    '<p data-required="body" style="position:absolute;top:80px;left:20px">Required message</p><div style="position:fixed;top:80px;left:0;width:500px;height:80px;background:white;pointer-events:none">Toolbar</div>',
    '<p data-required="body" style="display:none">Required message</p>',
])
def test_real_chromium_rejects_inner_clipping_fixed_cover_and_hidden_text(tmp_path, body):
    output = tmp_path / 'clipped.png'
    with pytest.raises(ValueError, match='Required text is clipped or covered'):
        _browser_render('<html><body style="margin:0">' + body + '</body></html>', output, 'png', 1440, 900)
    assert not output.exists()


@pytest.mark.parametrize('pointer_events', ['auto', 'none'])
def test_real_chromium_rejects_partial_line_cover_between_previous_probe_points(tmp_path, pointer_events):
    output = tmp_path / 'partial-cover.png'
    html = ('<html><body style="margin:0">'
            '<p data-required="body" style="position:absolute;top:80px;left:20px;margin:0;font:20px monospace">'
            'Required message contains important details across this line.</p>'
            '<div style="position:fixed;top:80px;left:100px;width:70px;height:30px;'
            f'background:white;z-index:9;pointer-events:{pointer_events}"></div></body></html>')
    with pytest.raises(ValueError, match='Required text is clipped or covered'):
        _browser_render(html, output, 'png', 1440, 900)
    assert not output.exists()


@pytest.mark.parametrize('pointer_events', ['auto', 'none'])
def test_real_chromium_allows_intersection_when_required_text_paints_above_fixed_box(tmp_path, pointer_events):
    output = tmp_path / 'uncovered.png'
    html = ('<html><body style="margin:0">'
            '<p data-required="body" style="position:absolute;z-index:10;top:80px;left:20px;margin:0;font:20px monospace">'
            'Required message contains important details across this line.</p>'
            '<div style="position:fixed;top:80px;left:100px;width:70px;height:30px;'
            f'background:white;z-index:9;pointer-events:{pointer_events}"></div></body></html>')
    _browser_render(html, output, 'png', 1440, 900)
    assert output.exists()


def test_real_chromium_network_guard_still_blocks_remote_assets(tmp_path):
    output = tmp_path / 'remote.png'
    with pytest.raises(ValueError, match='network request'):
        _browser_render('<html><body><img src="https://blocked.invalid/pixel"></body></html>', output, 'png', 1440, 900)
    assert not output.exists()


@pytest.mark.parametrize('surface', ['desktop_web', 'desktop_app'])
@pytest.mark.parametrize('width,height', [(1440, 900), (1280, 800)])
def test_real_chromium_desktop_chrome_is_local_and_required_text_fits(tmp_path, surface, width, height):
    content = {'title': 'Evening update', 'paragraphs': ['Bring the notebooks to the reading room.'],
               'fields': [{'label': 'Meeting place', 'value': 'North reading alcove'}],
               'messages': [{'sender': 'Luma Vey', 'text': 'I will arrive at six.', 'timestamp': '18:00'}]}
    result = render_local(content, 'messaging', tmp_path / 'desktop.png', platform='discord',
                          surface=surface, viewport=(width, height))
    raw = Path(result['path']).read_bytes()
    assert struct.unpack('>II', raw[16:24]) == (width, height)
    assert result['sha256'] == hashlib.sha256(raw).hexdigest()


def test_template_cli_passes_desktop_surface(tmp_path, monkeypatch, capsys):
    import synthdoc.__main__ as cli
    import synthdoc.template_authoring as authoring

    seen = {}

    def author(spec, category, platform, brief, catalog_root, **options):
        seen.update(category=category, platform=platform, surface=options['surface'])
        return {'version': 'abc123'}

    monkeypatch.setattr(authoring, 'author_template', author)
    code = cli.main(['template-v2', '--category', 'email', '--platform', 'gmail', '--surface', 'desktop_web',
                     '--brief', 'Open-message layout', '--catalog-root', str(tmp_path)])
    assert code == 0
    assert seen == {'category': 'email', 'platform': 'gmail', 'surface': 'desktop_web'}
    assert 'abc123' in capsys.readouterr().out
