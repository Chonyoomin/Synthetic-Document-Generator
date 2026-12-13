import pytest

from synthdoc.forum_addresses import forum_address
from synthdoc.web_addresses import webpage_address, webpage_address_v2


@pytest.mark.parametrize('platform,site,context,host,path,site_slug', [
    ('quora', 'Quora', 'Reading Circle', 'quora.com', '/how-does-the-cedar-archive-work', 'quora'),
    ('yahoo_answers', 'Yahoo Answers', 'Cedar Archive', 'answers.yahoo.com',
     '/question/cedar-archive-how-does-the-cedar-archive-work', 'yahoo-answers'),
    ('yahoo_news_comments', 'Yahoo News', 'Cedar Archive', 'news.yahoo.com',
     '/how-does-the-cedar-archive-work/comments', 'yahoo-news'),
])
def test_named_forum_addresses_are_inert_and_platform_specific(platform, site, context, host, path, site_slug):
    title = 'How does the cedar archive work?'
    expected = dict(url_derivation_version=2, host=host, path=path, address=host + path,
                    site_slug=site_slug, title_slug='how-does-the-cedar-archive-work', page_kind=platform)
    assert forum_address(platform, site, title, context) == expected
    assert forum_address(platform, site, title, context, host=host.upper(), path=path) == expected
    assert '://' not in expected['address'] and '.example' not in expected['address']


def test_generic_forum_delegates_v2_invented_site_derivation():
    expected = webpage_address_v2('Cedar Forum', 'Reading Room Plans', 'forum_thread')
    assert forum_address('generic_forum', 'Cedar Forum', 'Reading Room Plans') == expected
    assert forum_address('generic_forum', 'Cedar Forum', 'Reading Room Plans',
                         host=expected['host'], path=expected['path']) == expected
    assert expected['host'] not in {'quora.com', 'answers.yahoo.com', 'news.yahoo.com'}


@pytest.mark.parametrize('platform,site,wrong_host', [
    ('quora', 'Quora', 'answers.yahoo.com'),
    ('yahoo_answers', 'Yahoo Answers', 'news.yahoo.com'),
    ('yahoo_news_comments', 'Yahoo News', 'quora.com'),
])
def test_named_routes_reject_cross_platform_hosts(platform, site, wrong_host):
    with pytest.raises(ValueError, match='selected forum platform'):
        forum_address(platform, site, 'Cedar archive question', host=wrong_host)


@pytest.mark.parametrize('platform,site,path', [
    ('quora', 'Quora', '/question/cedar-archive-question'),
    ('yahoo_answers', 'Yahoo Answers', '/cedar-archive-question'),
    ('yahoo_news_comments', 'Yahoo News', '/cedar-archive-question'),
    ('quora', 'Quora', '/cedar-archive-question?tracking=1'),
    ('quora', 'Quora', '/cedar-archive-question%2fcomments'),
    ('quora', 'Quora', '/a/../cedar-archive-question'),
])
def test_named_routes_reject_wrong_or_unsafe_explicit_paths(platform, site, path):
    with pytest.raises(ValueError, match='path|Path'):
        forum_address(platform, site, 'Cedar archive question', path=path)


@pytest.mark.parametrize('platform,site,host', [
    ('quora', 'Quora', 'https://quora.com'),
    ('quora', 'Quora', 'quora.com:443'),
    ('quora', 'Quora', 'quora.com.example'),
    ('quora', 'Quora', 'www.quora.com'),
    ('yahoo_answers', 'Yahoo Answers', 'answers.yahoo.com/'),
])
def test_named_routes_reject_unsafe_or_noncanonical_explicit_hosts(platform, site, host):
    with pytest.raises(ValueError, match='Host|host'):
        forum_address(platform, site, 'Cedar archive question', host=host)


def test_ambiguous_unknown_and_mismatched_site_fail_before_address_creation():
    with pytest.raises(ValueError, match='ambiguous'):
        forum_address('yahoo', 'Yahoo', 'Cedar archive question')
    with pytest.raises(ValueError, match='Unsupported'):
        forum_address('reddit', 'Reddit', 'Cedar archive question')
    with pytest.raises(ValueError, match='site name'):
        forum_address('quora', 'Yahoo News', 'Cedar archive question')
    with pytest.raises(ValueError, match='site name'):
        forum_address('yahoo_news_comments', 'Quora', 'Cedar archive question')
    with pytest.raises(ValueError, match='reserved cue'):
        forum_address('quora', 'Quora', 'Synthetic sample question')


def test_context_and_long_title_derivation_are_bounded_and_distinct():
    first = forum_address('yahoo_answers', 'Yahoo Answers', 'Cedar plans ' * 20 + 'north', context='Archive Room')
    second = forum_address('yahoo_answers', 'Yahoo Answers', 'Cedar plans ' * 20 + 'south', context='Archive Room')
    assert first['path'] != second['path']
    assert all(len(segment) <= 64 for segment in first['path'][1:].split('/'))
    assert first['path'].startswith('/question/archive-room-')
    assert first['address'] == first['host'] + first['path']


def test_legacy_webpage_address_remains_reserved_and_byte_stable():
    legacy = webpage_address('Cedar Forum', 'Reading Room Plans', 'forum_thread')
    assert legacy == dict(url_derivation_version=1, host='cedar-forum.example',
                          path='/threads/reading-room-plans', address='cedar-forum.example/threads/reading-room-plans',
                          site_slug='cedar-forum', title_slug='reading-room-plans', page_kind='forum_thread')
