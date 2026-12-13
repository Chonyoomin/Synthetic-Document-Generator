import re


SHORTHAND_CATALOG_VERSION = 3
EXPRESSION_FAMILIES = ('uncertainty', 'candor', 'coordination', 'agreement', 'reaction', 'humor')
SHORTHAND_CATALOG = {
    'idk': dict(meaning='I do not know', family='uncertainty', kind='abbreviation', contexts=('general', 'serious'), ambiguous=False, sensitive=False),
    'not sure': dict(meaning='uncertain', family='uncertainty', kind='slang', contexts=('general', 'serious'), ambiguous=True, sensitive=False),
    'tbh': dict(meaning='to be honest', family='candor', kind='abbreviation', contexts=('general', 'serious'), ambiguous=False, sensitive=False),
    'ngl': dict(meaning='not going to lie', family='candor', kind='abbreviation', contexts=('general', 'serious'), ambiguous=False, sensitive=False),
    'rn': dict(meaning='right now', family='coordination', kind='abbreviation', contexts=('general', 'serious'), ambiguous=False, sensitive=True),
    'brb': dict(meaning='be right back', family='coordination', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=True),
    'lmk': dict(meaning='let me know', family='coordination', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=True),
    'btw': dict(meaning='by the way', family='coordination', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=False),
    'fyi': dict(meaning='for your information', family='coordination', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=False),
    'asap': dict(meaning='as soon as possible', family='coordination', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=True),
    'ikr': dict(meaning='I know, right', family='agreement', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=False),
    'yep': dict(meaning='yes', family='agreement', kind='slang', contexts=('general', 'serious'), ambiguous=False, sensitive=False),
    'gotcha': dict(meaning='I understand', family='agreement', kind='slang', contexts=('general', 'serious'), ambiguous=False, sensitive=False),
    'fair': dict(meaning='reasonable point', family='agreement', kind='slang', contexts=('general', 'serious'), ambiguous=True, sensitive=False),
    'omg': dict(meaning='strong surprise', family='reaction', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=True),
    'smh': dict(meaning='disapproval or frustration', family='reaction', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=True),
    'lol': dict(meaning='genuine laughter or lightness', family='humor', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=True),
    'haha': dict(meaning='genuine laughter', family='humor', kind='slang', contexts=('general',), ambiguous=False, sensitive=True),
    'gonna': dict(meaning='going to', family='coordination', kind='slang', contexts=('general', 'serious'), ambiguous=False, sensitive=False),
    'wanna': dict(meaning='want to', family='coordination', kind='slang', contexts=('general', 'serious'), ambiguous=False, sensitive=False),
    'ty': dict(meaning='thank you', family='agreement', kind='abbreviation', contexts=('general',), ambiguous=True, sensitive=False),
    'thx': dict(meaning='thanks', family='agreement', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=False),
    'np': dict(meaning='no problem', family='agreement', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=False),
    'low-key': dict(meaning='somewhat or quietly', family='reaction', kind='slang', contexts=('general',), ambiguous=False, sensitive=False),
    'bro': dict(meaning='familiar direct address to someone close, regardless of gender', family='reaction', kind='slang', contexts=('general', 'serious'), ambiguous=False, sensitive=False),
    'bruh': dict(meaning='informal surprise, disbelief, or frustration', family='reaction', kind='slang', contexts=('general',), ambiguous=False, sensitive=True),
    'bruhhh': dict(meaning='drawn-out surprise, disbelief, or frustration', family='reaction', kind='slang', contexts=('general',), ambiguous=False, sensitive=True),
    'girllll': dict(meaning='playful emphatic address to someone familiar, without assuming their gender', family='reaction', kind='slang', contexts=('general',), ambiguous=False, sensitive=True),
    'ttyl': dict(meaning='talk to you later when ending a conversation', family='coordination', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=True),
    'lmao': dict(meaning='strong genuine laughter at something funny', family='humor', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=True),
    'imo': dict(meaning='in my opinion when offering a personal view', family='candor', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=False),
    'imho': dict(meaning='in my humble opinion when offering a personal view', family='candor', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=False),
    'tbf': dict(meaning='to be fair when weighing context before a judgment', family='candor', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=False),
    'wdym': dict(meaning='what do you mean when asking for clarification', family='uncertainty', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=True),
    'iykyk': dict(meaning='if you know you know for shared knowledge or an inside joke', family='humor', kind='abbreviation', contexts=('general',), ambiguous=False, sensitive=True),
    'fr': dict(meaning='for real as sincere agreement or disbelief', family='agreement', kind='abbreviation', contexts=('general', 'serious'), ambiguous=False, sensitive=False),
}


def catalog_matches(value):
    matches = []
    for form, entry in SHORTHAND_CATALOG.items():
        if entry['ambiguous']:
            continue
        pattern = r'(?<!\w)' + re.escape(form) + r'(?!\w)'
        matches.extend((form, match.start(), match.end()) for match in re.finditer(pattern, value, re.I))
    return sorted(matches, key=lambda item: item[1])


def serious_context(*values):
    return bool(re.search(r'\b(?:suicid\w*|self[ -]harm|addiction|relapse|overdose|abuse|griev\w*|grief|bereav\w*|death|died|mourning|crisis)\b',
                          ' '.join(str(value or '') for value in values), re.I))


def shorthand_guide(personas):
    preferred = {form for profile in personas.values() for form in profile.get('preferred_short_forms', [])}
    chosen = list(dict.fromkeys([*sorted(preferred), *SHORTHAND_CATALOG]))
    return dict(version=SHORTHAND_CATALOG_VERSION,
                forms={form: SHORTHAND_CATALOG[form] for form in chosen[:40]})


def shorthand_findings(messages, personas, serious=False):
    findings = []
    by_speaker = {}
    for identity_id, value in messages:
        profile = personas.get(identity_id)
        if not profile or profile.get('profile_version') != 4:
            continue
        matches = catalog_matches(value)
        for form, _, _ in matches:
            kind = SHORTHAND_CATALOG[form]['kind']
            if profile[kind + '_frequency'] == 'none':
                findings.append(dict(criterion='persona_shorthand',
                                     evidence=f'{identity_id} used forbidden {kind} {form} in: {value[:100]}',
                                     fix=f'Remove {form} from {identity_id} messages'))
            if serious and SHORTHAND_CATALOG[form]['sensitive'] and 'serious' not in SHORTHAND_CATALOG[form]['contexts']:
                label = 'flippant' if form in {'lol', 'lmao', 'haha'} else 'contextually risky'
                findings.append(dict(criterion='persona_shorthand',
                                     evidence=f'{identity_id} used {label} {form} in a serious exchange: {value[:100]}',
                                     fix=f'Use clear, context-appropriate wording for {identity_id} instead of {form}'))
        abbreviations = [form for form, _, _ in matches if SHORTHAND_CATALOG[form]['kind'] == 'abbreviation']
        if len(abbreviations) >= 3:
            findings.append(dict(criterion='persona_shorthand',
                                 evidence=f'{identity_id} crowded one bubble with abbreviations {abbreviations}: {value[:100]}',
                                 fix=f'Use plain wording for some of {identity_id} message'))
        unsupported = re.search(r'\b(?:rofl|wtf|kms)\b', value, re.I)
        if unsupported:
            findings.append(dict(criterion='persona_shorthand',
                                 evidence=f'{identity_id} used unsupported shorthand {unsupported.group()}: {value[:100]}',
                                 fix=f'Replace unsupported shorthand in {identity_id} message'))
        for form, _, _ in matches:
            by_speaker.setdefault((identity_id, form), []).append(value)
    for (identity_id, form), samples in by_speaker.items():
        if len(samples) >= 3:
            findings.append(dict(criterion='persona_shorthand',
                                 evidence=f'{identity_id} repeats {form} in {len(samples)} bubbles: {samples[0][:70]} / {samples[1][:70]}',
                                 fix=f'Vary {identity_id} wording and use {form} only when its meaning fits'))
    return findings
