import re
import unicodedata
import hashlib
from collections import Counter


KINDS = {
    'landing': '/',
    'article': '/articles/',
    'blog': '/posts/',
    'forum_thread': '/threads/',
    'support_page': '/help/',
}
DESKTOP_ROUTES = {
    'email': {'gmail': ('gmail', '/mail/'), 'outlook': ('outlook', '/mail/'), 'yahoo_mail': ('yahoo-mail', '/mail/')},
    'messaging': {'discord': ('discord', '/channels/'), 'telegram': ('telegram', '/chats/'),
                  'whatsapp': ('whatsapp', '/chats/'), 'messenger': ('messenger', '/chats/')},
    'social_media': {'reddit': ('reddit', '/r/'), 'instagram': ('instagram', '/p/'), 'x': ('x', '/posts/')},
    'video_platform': {'youtube_comments': ('youtube', '/watch/'), 'livestream_chat': ('youtube', '/live/')},
}
PUBLIC_SUFFIXES = ('com', 'org', 'net')
ORIGIN_CUES = {'example','test','invalid','localhost','fake','synthetic','fictional','sample','demo','fixture','training','generated'}
KNOWN_BRANDS = {'amazon','apple','chatgpt','codex','discord','facebook','gmail','google','instagram','meta','microsoft','openai','outlook','reddit','telegram','tiktok','twitter','whatsapp','x','yahoo','youtube'}
PLATFORM_HOSTS = {
    'gmail': 'gmail.com', 'outlook': 'outlook.com', 'yahoo_mail': 'mail.yahoo.com',
    'discord': 'discord.com', 'telegram': 'web.telegram.org', 'whatsapp': 'web.whatsapp.com',
    'messenger': 'messenger.com', 'reddit': 'reddit.com', 'instagram': 'instagram.com',
    'x': 'x.com', 'youtube_comments': 'youtube.com', 'livestream_chat': 'youtube.com',
}


def slug(value: str, max_length: int = 64) -> str:
    if not isinstance(value, str) or isinstance(max_length, bool) or not isinstance(max_length, int) or max_length < 1:
        raise ValueError('Slug requires text and a positive maximum length')
    ascii_text = unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode('ascii').lower()
    result = re.sub(r'[^a-z0-9]+', '-', ascii_text).strip('-')
    if not result:
        raise ValueError('Slug must contain ASCII letters or digits')
    if len(result) > max_length:
        if max_length < 10:
            raise ValueError('Slug maximum length is too small for a collision-resistant suffix')
        suffix = hashlib.sha256(result.encode()).hexdigest()[:8]
        result = result[:max_length - 9].rstrip('-') + '-' + suffix
    return result


def validate_host(host: str) -> str:
    if not isinstance(host, str) or not host.isascii() or len(host) > 253:
        raise ValueError('Host must be an ASCII .example name')
    normalized = host.lower()
    if not normalized.endswith('.example'):
        raise ValueError('Host must use the reserved .example domain')
    labels = normalized.split('.')
    if len(labels) < 2 or any(len(label) > 63 or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', label) for label in labels):
        raise ValueError('Host contains an unsafe label')
    return normalized


def validate_path(path: str) -> str:
    if not isinstance(path, str) or not path.isascii() or len(path) > 512 or not path.startswith('/'):
        raise ValueError('Path must be a bounded absolute ASCII path')
    if path == '/':
        return path
    segments = path[1:].split('/')
    if any(len(segment) > 64 or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', segment) for segment in segments):
        raise ValueError('Path contains unsafe segments')
    return path


def webpage_address(site_name: str, title: str, kind: str, host: str | None = None,
                    path: str | None = None) -> dict:
    site_slug = slug(site_name, max_length=63)
    title_slug = slug(title)
    if kind not in KINDS:
        raise ValueError('Unsupported webpage kind')
    expected_path = '/' if kind == 'landing' else KINDS[kind] + title_slug
    resolved_host = validate_host(host) if host is not None else validate_host(site_slug + '.example')
    if host is not None and resolved_host != site_slug + '.example':
        full_site_slug = slug(site_name, max_length=max(64, len(site_name) * 2))
        site_tokens = Counter(full_site_slug.split('-'))
        host_tokens = Counter(token for label in resolved_host[:-len('.example')].split('.')
                              if label not in {'www','web','site','app'} for token in label.split('-'))
        if any(host_tokens[token] < count for token, count in site_tokens.items()):
            raise ValueError('Explicit host does not match the visible site name')
    resolved_path = validate_path(path) if path is not None else expected_path
    if resolved_path != expected_path:
        raise ValueError('Explicit path does not match the page kind and title')
    return dict(url_derivation_version=1, host=resolved_host, path=resolved_path,
                address=resolved_host + resolved_path, site_slug=site_slug,
                title_slug=title_slug, page_kind=kind)


def desktop_address(category: str, platform: str, context: str, title: str) -> dict:
    if category == 'video_comments':
        category = 'video_platform'
    if category == 'webpage':
        kind = {'landing_page': 'landing', 'article': 'article', 'forum_thread': 'forum_thread',
                'support_page': 'support_page'}.get(platform)
        if kind is None:
            raise ValueError('Unsupported desktop webpage route')
        return webpage_address(context, title, kind)
    route = DESKTOP_ROUTES.get(category, {}).get(platform)
    if route is None:
        raise ValueError('Unsupported desktop web route')
    host_label, prefix = route
    context_slug = slug(context)
    title_slug = slug(title)
    path = validate_path(prefix + context_slug + '/' + title_slug)
    host = validate_host(host_label + '.example')
    return dict(url_derivation_version=1, host=host, path=path, address=host + path,
                site_slug=host_label, title_slug=title_slug, page_kind=category)


def _public_host(host: str) -> str:
    if not isinstance(host, str) or not host.isascii() or len(host) > 253:
        raise ValueError('Host must be a bounded ASCII public-style name')
    normalized = host.lower()
    labels = normalized.split('.')
    if len(labels) < 2 or labels[-1] not in PUBLIC_SUFFIXES or any(
        len(label) > 63 or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', label)
        for label in labels
    ):
        raise ValueError('Host must have safe labels and a .com, .org or .net suffix')
    return normalized


def validate_host_v2(host: str) -> str:
    normalized = _public_host(host)
    labels = normalized.split('.')[:-1]
    tokens = [token for label in labels for token in label.split('-')]
    if any(token in ORIGIN_CUES or token in KNOWN_BRANDS or re.search(r'\d{4,}', token)
           for token in tokens):
        raise ValueError('Invented host contains a reserved brand, placeholder or origin cue')
    if any(cue in label for label in labels for cue in ORIGIN_CUES):
        raise ValueError('Invented host contains an origin cue')
    if any(brand in label for label in labels for brand in KNOWN_BRANDS if len(brand) >= 4):
        raise ValueError('Invented host contains a known brand')
    return normalized


def validate_path_v2(path: str) -> str:
    normalized=validate_path(path)
    tokens=re.split(r'[/._-]+',normalized.casefold())
    if any(token in ORIGIN_CUES or any(re.fullmatch(re.escape(cue)+r'\d+',token) for cue in ORIGIN_CUES) or re.fullmatch(r'(?:0\d{3,}|\d{5,}|(?:person|user|account|item|record|post)\d{3,})',token) for token in tokens):
        raise ValueError('Address path contains a reserved cue or serial placeholder')
    return normalized


def webpage_address_v2(site_name: str, title: str, kind: str, host: str | None = None,
                       path: str | None = None) -> dict:
    site_slug = slug(site_name, max_length=40)
    title_slug = slug(title)
    if kind not in KINDS:
        raise ValueError('Unsupported webpage kind')
    suffix = PUBLIC_SUFFIXES[int.from_bytes(hashlib.sha256(site_slug.encode()).digest()[:2], 'big') % len(PUBLIC_SUFFIXES)]
    derived_host = site_slug + '.' + suffix
    validate_host_v2(derived_host)
    resolved_host = validate_host_v2(host) if host is not None else derived_host
    if host is not None and resolved_host != derived_host:
        full_site_slug = slug(site_name, max_length=max(64, len(site_name) * 2))
        site_tokens = Counter(full_site_slug.split('-'))
        host_tokens = Counter(token for label in resolved_host.rsplit('.', 1)[0].split('.')
                              if label not in {'www','web','site','app'} for token in label.split('-'))
        if any(host_tokens[token] < count for token, count in site_tokens.items()):
            raise ValueError('Explicit host does not match the visible site name')
    expected_path = '/' if kind == 'landing' else KINDS[kind] + title_slug
    resolved_path = validate_path_v2(path if path is not None else expected_path)
    if resolved_path != expected_path:
        raise ValueError('Explicit path does not match the page kind and title')
    return dict(url_derivation_version=2, host=resolved_host, path=resolved_path,
                address=resolved_host + resolved_path, site_slug=site_slug,
                title_slug=title_slug, page_kind=kind)


def desktop_address_v2(category: str, platform: str, context: str, title: str) -> dict:
    if category == 'video_comments':
        category = 'video_platform'
    if category == 'webpage':
        kind = {'landing_page': 'landing', 'article': 'article', 'forum_thread': 'forum_thread',
                'support_page': 'support_page'}.get(platform)
        if kind is None:
            raise ValueError('Unsupported desktop webpage route')
        return webpage_address_v2(context, title, kind)
    if platform not in DESKTOP_ROUTES.get(category, {}):
        raise ValueError('Unsupported desktop web route')
    host = _public_host(PLATFORM_HOSTS[platform])
    prefix = DESKTOP_ROUTES[category][platform][1]
    context_slug = slug(context)
    title_slug = slug(title)
    validate_path_v2('/'+context_slug+'/'+title_slug)
    if platform == 'reddit':
        path = '/r/' + context_slug + '/comments/' + title_slug
    elif platform == 'instagram':
        path = '/p/' + slug(context + ' ' + title)
    elif platform == 'x':
        digest = hashlib.sha256(f'{context_slug}:{title_slug}'.encode()).hexdigest()[:16]
        path = '/' + context_slug + '/status/' + digest
    elif platform == 'youtube_comments':
        path = '/videos/' + slug(context + ' ' + title) + '/comments'
    elif platform == 'livestream_chat':
        path = '/live/' + slug(context + ' ' + title)
    else:
        path = prefix + context_slug + '/' + title_slug
    path = validate_path_v2(path)
    return dict(url_derivation_version=2, host=host, path=path, address=host + path,
                site_slug=host.split('.')[-2], title_slug=title_slug, page_kind=category)


def validate_email_v2(address: str) -> str:
    if not isinstance(address, str) or not address.isascii() or len(address) > 254 or address.count('@') != 1:
        raise ValueError('Email must be a bounded ASCII mailbox')
    local, domain = address.lower().split('@', 1)
    if len(local) > 64 or not re.fullmatch(r'[a-z][a-z0-9]*(?:[._+-][a-z0-9]+)*', local):
        raise ValueError('Email local part is unsafe')
    if re.search(r'\d{4,}', local) or any(cue in local for cue in ORIGIN_CUES) or any(
        brand in local for brand in KNOWN_BRANDS if len(brand) >= 4
    ):
        raise ValueError('Email local part contains a placeholder or origin cue')
    validate_host_v2(domain)
    return local + '@' + domain


def invented_email_v2(identity_id: str, seed: str, organization_name: str = '',
                      display_name: str = '', used: set[str] | None = None,
                      attempt_limit: int = 64) -> str:
    if not isinstance(identity_id, str) or not re.fullmatch(r'PERSON_[0-9]+', identity_id):
        raise ValueError('A synthetic identity ID is required')
    if not isinstance(seed, str) or not seed:
        raise ValueError('A stable email seed is required')
    if used is not None and not isinstance(used, set):
        raise ValueError('Used email addresses must be a set')
    if isinstance(attempt_limit, bool) or not isinstance(attempt_limit, int) or attempt_limit < 1:
        raise ValueError('Email attempt limit must be positive')
    if organization_name:
        host_label = slug(organization_name, max_length=40)
    else:
        words = ('amberpost','cedarletter','harborinbox','meadowpost','northletter','willowmail')
        host_label = words[int.from_bytes(hashlib.sha256(seed.encode()).digest()[:2], 'big') % len(words)]
    suffix = PUBLIC_SUFFIXES[int.from_bytes(hashlib.sha256(host_label.encode()).digest()[:2], 'big') % len(PUBLIC_SUFFIXES)]
    digest = hashlib.sha256(f'{seed}|{identity_id}|mailbox'.encode()).digest()
    normalized_name = unicodedata.normalize('NFKD', display_name).encode('ascii', 'ignore').decode('ascii').lower()
    parts = re.findall(r'[a-z]+', normalized_name)
    given = parts[0][:20] if parts else ('mira','oren','sela','tavi','luma','nira','kellan','veda')[digest[0] % 8]
    family = parts[-1][:20] if len(parts) > 1 else ('vale','morrow','pell','solm','vane','loden','saren','vellan')[digest[1] % 8]
    domain = host_label + '.' + suffix
    occupied = {validate_email_v2(value) for value in (used or set())}
    words = ('amber','brook','cedar','fern','glade','harbor','lantern','meadow','moss','orchard','pebble','ribbon','sparrow','willow','woven','north','quiet')
    for attempt in range(attempt_limit):
        local = given + '.' + family
        if attempt:
            first_word = words[(digest[2] + attempt - 1) % len(words)]
            second_word = words[(digest[3] + attempt - 1) % len(words)]
            local += '.' + first_word + second_word
        address = validate_email_v2(local + '@' + domain)
        if address not in occupied:
            return address
    raise ValueError(f'Could not generate a unique invented email within {attempt_limit} attempts')
