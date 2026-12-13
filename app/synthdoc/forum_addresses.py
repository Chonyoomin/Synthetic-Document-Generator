from .web_addresses import _public_host, slug, validate_path_v2, webpage_address_v2


_NAMED = {
    'quora': ('Quora', 'quora.com'),
    'yahoo_answers': ('Yahoo Answers', 'answers.yahoo.com'),
    'yahoo_news_comments': ('Yahoo News', 'news.yahoo.com'),
}


def forum_address(platform, site_name, title, context='', host=None, path=None):
    if platform == 'yahoo':
        raise ValueError('Yahoo forum platform is ambiguous; choose yahoo_answers or yahoo_news_comments')
    if platform == 'generic_forum':
        return webpage_address_v2(site_name, title, 'forum_thread', host=host, path=path)
    if platform not in _NAMED:
        raise ValueError('Unsupported forum platform')
    if not isinstance(context, str):
        raise ValueError('Forum context must be text')
    canonical_site, canonical_host = _NAMED[platform]
    if slug(site_name) != slug(canonical_site):
        raise ValueError('Forum site name does not match the selected platform')
    title_slug = slug(title)
    context_title_slug = slug(' '.join(item for item in (context, title) if item))
    if platform == 'quora':
        expected_path = '/' + title_slug
    elif platform == 'yahoo_answers':
        expected_path = '/question/' + context_title_slug
    else:
        expected_path = '/' + title_slug + '/comments'
    validate_path_v2(expected_path)
    resolved_host = _public_host(host) if host is not None else canonical_host
    if resolved_host != canonical_host:
        raise ValueError('Explicit host does not match the selected forum platform')
    resolved_path = validate_path_v2(path) if path is not None else expected_path
    if resolved_path != expected_path:
        raise ValueError('Explicit path does not match the selected forum platform and title')
    return dict(url_derivation_version=2, host=resolved_host, path=resolved_path,
                address=resolved_host + resolved_path, site_slug=slug(canonical_site),
                title_slug=title_slug, page_kind=platform)
