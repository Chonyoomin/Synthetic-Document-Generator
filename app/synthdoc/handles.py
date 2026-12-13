import hashlib
import re


ADJECTIVES = ('amber','brisk','calm','clear','dusky','gentle','hollow','lively','mellow','quiet','silver','soft','steady','tender','warm','wild','wistful')
NOUNS = ('brook','cedar','cloud','fern','glade','harbor','lantern','meadow','moss','orchard','pebble','ribbon','sparrow')
VERBS = ('drifts','finds','gathers','holds','keeps','marks','plants','seeks','turns','wanders','weaves')
FAMILIES = ('blend','underscore','trail','relay')
RESERVED = {'admin','administrator','api','bot','codex','contributor','example','fixture','generated','help','mod','moderator','official','person','root','sample','staff','support','synthetic','system','test','unknown','user','verified'}
BRANDS = {'amazon','apple','chatgpt','discord','facebook','google','instagram','meta','microsoft','netflix','nike','openai','reddit','starbucks','telegram','tiktok','twitter','whatsapp','youtube'}
UNSAFE = {'asshole','bitch','cunt','fuck','nazi','shit'}


def validate_handle(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError('Handle must be a string')
    raw = value[1:] if value.startswith('@') else value
    if not raw.isascii():
        raise ValueError('Handle must use ASCII letters, digits and underscores')
    handle = raw.casefold()
    if not 3 <= len(handle) <= 24 or not re.fullmatch(r'[a-z][a-z0-9_]*[a-z0-9]', handle) or '__' in handle:
        raise ValueError('Handle must be 3–24 ASCII characters, begin with a letter and avoid edge or repeated underscores')
    if sum(character.isdigit() for character in handle) > 2:
        raise ValueError('Explicit handles may contain at most two digits')
    parts = handle.split('_')
    if any(part in RESERVED for part in parts) or any(word in handle for word in BRANDS | UNSAFE) or re.search(r'(?:person|contributor|fixture|sample|synthetic|generated|official|admin|support|moderator|verified)', handle):
        raise ValueError('Handle is reserved or impersonates an account')
    return handle


def _choice(values, seed, identity_id, label, attempt):
    digest = hashlib.sha256(f'{seed}|{identity_id}|{label}'.encode()).digest()
    return values[(int.from_bytes(digest[:8], 'big') + attempt) % len(values)]


def generate_handle(identity_id: str, seed: str, used: set[str], attempt_limit: int = 64) -> dict:
    if not isinstance(identity_id, str) or not re.fullmatch(r'PERSON_[0-9]+', identity_id):
        raise ValueError('A synthetic identity ID is required')
    if not isinstance(seed, str) or not seed:
        raise ValueError('A stable handle seed is required')
    if not isinstance(used, set) or isinstance(attempt_limit, bool) or not isinstance(attempt_limit, int) or attempt_limit < 1:
        raise ValueError('Used handles must be a set and attempt limit must be positive')
    occupied = {validate_handle(value) for value in used}
    offset = int.from_bytes(hashlib.sha256(seed.encode()).digest()[:2], 'big') % len(FAMILIES)
    family = FAMILIES[(int(identity_id.rsplit('_', 1)[1]) + offset) % len(FAMILIES)]
    for attempt in range(attempt_limit):
        adjective = _choice(ADJECTIVES, seed, identity_id, 'adjective', attempt)
        noun = _choice(NOUNS, seed, identity_id, 'noun', attempt)
        second = _choice(NOUNS, seed, identity_id, 'second', attempt)
        verb = _choice(VERBS, seed, identity_id, 'verb', attempt)
        if family == 'blend':
            candidate = adjective + noun
        elif family == 'underscore':
            candidate = noun + '_' + adjective
        elif family == 'trail':
            candidate = noun + verb + second
        else:
            candidate = adjective + noun + '_' + verb
        handle = validate_handle(candidate)
        if handle not in occupied:
            return dict(handle=handle, handle_recipe_version=1, handle_family=family, handle_seed=seed)
    raise ValueError(f'Could not generate a unique handle within {attempt_limit} attempts')
