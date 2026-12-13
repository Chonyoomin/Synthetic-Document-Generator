import pytest

from synthdoc.web_addresses import (
    desktop_address, desktop_address_v2, invented_email_v2, slug, validate_email_v2,
    validate_host, validate_host_v2, validate_path, webpage_address, webpage_address_v2,
)


def test_slug_is_bounded_and_deterministic():
    assert slug('  Reading Room Plans!  ') == 'reading-room-plans'
    assert slug('Café Notes') == 'cafe-notes'
    for value in ('', '☃'):
        with pytest.raises(ValueError):
            slug(value)
    long_slug = slug('A' * 65)
    assert len(long_slug) <= 64 and long_slug == slug('A' * 65)
    assert long_slug != slug('A' * 64 + 'B')
    with pytest.raises(ValueError, match='too small'):
        slug('Some Title', max_length=4)


def test_long_title_and_site_names_keep_distinct_safe_addresses():
    prefix = 'Archive Reading Room ' * 8
    first = webpage_address(prefix + 'North', prefix + 'Plan A', 'article')
    second = webpage_address(prefix + 'North', prefix + 'Plan B', 'article')
    assert first['host'] == second['host']
    assert first['path'] != second['path']
    assert len(first['site_slug']) <= 63
    assert len(first['title_slug']) <= 64
    assert validate_host(first['host']) == first['host']
    assert validate_path(first['path']) == first['path']
    assert webpage_address(prefix + 'North', prefix + 'Plan A', 'article',
                           host=first['host'], path=first['path']) == first
    other_site = webpage_address(prefix + 'South', 'Home', 'landing')
    assert other_site['host'] != first['host']


@pytest.mark.parametrize('host', [
    'example.com', 'https://atrium.example', 'atrium.example:443',
    'atrium.example/path', 'atrium.example?x=1', 'atrium.example#part',
    'bad..example', '-atrium.example', 'atrium-.example',
    'atrium%2eexample', 'atrium.example\n',
])
def test_hosts_reject_unsafe_or_external_forms(host):
    with pytest.raises(ValueError):
        validate_host(host)


def test_reserved_host_is_canonicalized():
    assert validate_host('NOTES.ATRIUM.EXAMPLE') == 'notes.atrium.example'


@pytest.mark.parametrize('path', [
    'https://atrium.example/articles/title', '//other.example/a',
    '/articles/../secret', '/articles/%2e%2e', '/articles/Title',
    '/articles/title?download=1', '/articles/title#top',
    '/articles/title:443', '/articles//title', '/articles/title/',
    '/articles/hello_world', '/articles/title\n',
])
def test_paths_reject_unsafe_forms(path):
    with pytest.raises(ValueError):
        validate_path(path)


def test_webpage_address_matches_visible_site_and_page_kind():
    article = webpage_address('Atrium Notes', 'Reading Room Plans', 'article')
    assert article == dict(url_derivation_version=1, host='atrium-notes.example',
                           path='/articles/reading-room-plans',
                           address='atrium-notes.example/articles/reading-room-plans',
                           site_slug='atrium-notes', title_slug='reading-room-plans', page_kind='article')
    reordered = webpage_address('Atrium Notes', 'Reading Room Plans', 'article',
                                host='notes.atrium.example', path='/articles/reading-room-plans')
    assert reordered['host'] == 'notes.atrium.example'
    assert webpage_address('Atrium Notes', 'Home', 'landing')['path'] == '/'
    assert webpage_address('Atrium Notes', 'Reading Room Plans', 'blog')['path'] == '/posts/reading-room-plans'
    assert webpage_address('Atrium Notes', 'Reading Room Plans', 'forum_thread')['path'] == '/threads/reading-room-plans'
    assert webpage_address('Atrium Notes', 'Reading Room Plans', 'support_page')['path'] == '/help/reading-room-plans'


def test_webpage_address_rejects_mismatched_explicit_values():
    for values in (
        {'host': 'other.example'},
        {'host': 'atriumnotes.example'},
        {'path': '/posts/reading-room-plans'},
        {'path': '/articles/other-title'},
        {'path': 'https://atrium.example/articles/reading-room-plans'},
    ):
        with pytest.raises(ValueError):
            webpage_address('Atrium Notes', 'Reading Room Plans', 'article', **values)


def test_desktop_routes_use_platform_host_and_context_path():
    reddit = desktop_address('social_media', 'reddit', 'Archive Circle', 'Reading Room Plans')
    youtube = desktop_address('video_platform', 'youtube_comments', 'Archive Clip', 'Reader Replies')
    discord = desktop_address('messaging', 'discord', 'North Desk', 'Plans')
    assert reddit['host'] == 'reddit.example' and 'archive-circle' in reddit['path']
    assert reddit['path'].endswith('/reading-room-plans')
    assert youtube['host'] == 'youtube.example' and 'archive-clip' in youtube['path']
    assert discord['host'] == 'discord.example' and 'north-desk' in discord['path']
    assert desktop_address('webpage', 'article', 'Atrium Notes', 'Reading Room Plans')['address'] == 'atrium-notes.example/articles/reading-room-plans'
    with pytest.raises(ValueError, match='Unsupported'):
        desktop_address('messaging', 'imessage', 'North Desk', 'Plans')


def test_v2_invented_site_uses_plausible_consistent_public_style_address():
    first = webpage_address_v2('Atrium Notes', 'Reading Room Plans', 'article')
    assert first['url_derivation_version'] == 2
    assert first['host'].startswith('atrium-notes.')
    assert first['host'].endswith(('.com', '.org', '.net'))
    assert first['path'] == '/articles/reading-room-plans'
    assert first['address'] == first['host'] + first['path']
    assert webpage_address_v2('Atrium Notes', 'Reading Room Plans', 'article',
                              host=first['host'], path=first['path']) == first
    assert webpage_address_v2('Atrium Notes', 'Home', 'landing')['path'] == '/'
    assert webpage_address_v2('Atrium Notes', 'Reading Room Plans', 'forum_thread')['path'] == '/threads/reading-room-plans'
    assert webpage_address_v2('Atrium Notes', 'Reading Room Plans', 'support_page')['path'] == '/help/reading-room-plans'
    assert webpage_address('Atrium Notes', 'Reading Room Plans', 'article')['host'] == 'atrium-notes.example'


def test_v2_long_site_and_title_are_bounded_and_distinct():
    prefix = 'Archive Reading Room ' * 8
    first = webpage_address_v2(prefix + 'North', prefix + 'Plan A', 'article')
    second = webpage_address_v2(prefix + 'North', prefix + 'Plan B', 'article')
    assert len(first['site_slug']) <= 40
    assert len(first['title_slug']) <= 64
    assert first['path'] != second['path']
    assert validate_host_v2(first['host']) == first['host']
    assert webpage_address_v2(prefix + 'North', prefix + 'Plan A', 'article',
                              host=first['host'], path=first['path']) == first


@pytest.mark.parametrize('host', [
    'atrium-notes.example', 'atrium-notes.test', 'atrium-notes.invalid',
    'localhost.com', 'synthetic-records.net', 'mytestsite.com',
    'openai-notes.org', 'reddit.com', 'site123456.com',
    'https://atrium-notes.org', 'atrium-notes.org:443',
    'atrium-notes.org/path', 'atrium-notes.org?x=1',
    'atrium-notes.org#part', 'atrium-notes.org\n',
])
def test_v2_invented_hosts_reject_origin_cues_brands_and_unsafe_forms(host):
    with pytest.raises(ValueError):
        validate_host_v2(host)


def test_v2_explicit_site_host_path_must_match_visible_site():
    expected = webpage_address_v2('Atrium Notes', 'Reading Room Plans', 'article')
    suffix = expected['host'].rsplit('.', 1)[1]
    reordered = webpage_address_v2('Atrium Notes', 'Reading Room Plans', 'article',
                                    host=f'notes.atrium.{suffix}', path=expected['path'])
    assert reordered['host'] == f'notes.atrium.{suffix}'
    for values in ({'host': f'other.{suffix}'}, {'path': '/posts/reading-room-plans'},
                   {'path': '/articles/other-title'}, {'host': 'atrium-notes.example'}):
        with pytest.raises(ValueError):
            webpage_address_v2('Atrium Notes', 'Reading Room Plans', 'article', **values)


def test_v2_platform_browser_hosts_are_recognizable_but_inert_values():
    cases = [('social_media', 'reddit', 'reddit.com'),
             ('social_media', 'instagram', 'instagram.com'),
             ('social_media', 'x', 'x.com'),
             ('video_platform', 'youtube_comments', 'youtube.com'),
             ('messaging', 'discord', 'discord.com'),
             ('email', 'gmail', 'gmail.com')]
    for category, platform, host in cases:
        result = desktop_address_v2(category, platform, 'Archive Circle', 'Reading Room Plans')
        assert result['host'] == host
        assert result['url_derivation_version'] == 2
        assert 'archive-circle' in result['path']
        assert result['title_slug'] == 'reading-room-plans'
        assert result['address'] == host + result['path']
    assert desktop_address_v2('social_media', 'reddit', 'Archive Circle', 'Reading Room Plans')['path'] == '/r/archive-circle/comments/reading-room-plans'
    assert desktop_address_v2('social_media', 'instagram', 'Archive Circle', 'Reading Room Plans')['path'] == '/p/archive-circle-reading-room-plans'
    assert desktop_address_v2('social_media', 'x', 'Archive Circle', 'Reading Room Plans')['path'].startswith('/archive-circle/status/')
    assert desktop_address_v2('video_platform', 'youtube_comments', 'Archive Circle', 'Reading Room Plans')['path'] == '/videos/archive-circle-reading-room-plans/comments'
    assert desktop_address_v2('video_platform', 'livestream_chat', 'Archive Circle', 'Reading Room Plans')['path'] == '/live/archive-circle-reading-room-plans'
    assert desktop_address('social_media', 'reddit', 'Archive Circle', 'Reading Room Plans')['host'] == 'reddit.example'
    with pytest.raises(ValueError, match='Unsupported'):
        desktop_address_v2('messaging', 'imessage', 'Archive Circle', 'Plans')


def test_v2_email_generation_is_independent_and_rejects_visible_cues():
    first = invented_email_v2('PERSON_000001', 'series-7', 'Atrium Notes')
    second = invented_email_v2('PERSON_000002', 'series-7', 'Atrium Notes')
    assert first == invented_email_v2('PERSON_000001', 'series-7', 'Atrium Notes')
    assert first != second
    assert first.rsplit('@', 1)[1] == second.rsplit('@', 1)[1]
    assert first.rsplit('@', 1)[1].startswith('atrium-notes.')
    assert first == validate_email_v2(first.upper())
    assert invented_email_v2('PERSON_000001', 'series-7').endswith(('.com', '.org', '.net'))
    for value in ('mira@example.com', 'mira@test.org', 'mira@openai.com',
                  'example.person@atrium-notes.org', 'person000001@atrium-notes.org',
                  'https://mira@atrium-notes.org', 'mira@atrium-notes.org?x=1'):
        with pytest.raises(ValueError):
            validate_email_v2(value)


def test_v2_email_uses_saved_name_and_bounded_lexical_collision_retry():
    first = invented_email_v2('PERSON_000001', 'series-7', 'Atrium Notes', display_name='Luma Vey')
    assert first.startswith('luma.vey@')
    occupied = {first}
    second = invented_email_v2('PERSON_000002', 'series-7', 'Atrium Notes',
                               display_name='Luma Vey', used=occupied)
    assert second != first
    assert second.startswith('luma.vey.')
    assert not any(character.isdigit() for character in second.split('@')[0])
    assert occupied == {first}
    assert second == invented_email_v2('PERSON_000002', 'series-7', 'Atrium Notes',
                                      display_name='Luma Vey', used=occupied)
    with pytest.raises(ValueError, match='unique invented email'):
        invented_email_v2('PERSON_000002', 'series-7', 'Atrium Notes',
                          display_name='Luma Vey', used=occupied, attempt_limit=1)
