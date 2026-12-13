import re


FORUM_PLATFORMS = ('generic_forum', 'quora', 'yahoo_answers', 'yahoo_news_comments')
FORUM_HOSTS = ('quora.com', 'answers.yahoo.com', 'news.yahoo.com')


def forum_route_instructions(prompt):
    quoted = r""""(?:\\.|[^"\\])*"|(?<!\w)'(?:\\.|[^'\\])*'|`[^`]*`|“[^”]*”|‘[^’]*’"""
    def mask(match):
        prefix = prompt[max(0,match.start()-40):match.start()]
        return match.group()[1:-1] if re.search(r'\b(?:platform|surface)\s*[:=]\s*$',prefix,re.I) else ' ' * len(match.group())
    plain = re.sub(quoted,mask,prompt)
    clauses = []
    for clause in re.split(r'[.;\n]',plain):
        topic = re.search(r'\b(?:about|comparing|compare|discussing|discuss|explaining|describing|whose\s+(?:body|text))\b|\b(?:body|text|paragraph|caption)\s*(?::|(?:says?|reads?|contains?)\b)',clause,re.I)
        clauses.append(clause[:topic.start()] if topic else clause)
    return '. '.join(clauses)


def forum_prompt_route(prompt):
    instructions = forum_route_instructions(prompt)
    selected = []
    presentation = r'(?:questions?|answers?|q\s*&\s*a|forum|posts?|threads?|comments?|screenshots?|captures?|pages?|views?|design|style)'
    for name, platform in [(r'quora','quora'), (r'yahoo\s+answers','yahoo_answers'),
                           (r'yahoo\s+news','yahoo_news_comments'), (r'generic','generic_forum'), (r'yahoo','yahoo')]:
        if platform == 'generic_forum' and not re.search(r'\b(?:forum|thread)\b',instructions,re.I):
            continue
        modifier = r'\b'+name+r'\b(?:[- ]+(?:style|desktop|web|forum|article))*\s+'+presentation+r'\b'
        destination = r'\b(?:on|for|using|as|in|like)\s+(?:(?:a|an|the)\s+)?'+name+r'\b'
        label = r'\b(?:platform|format|design)\s*[:=]\s*'+name+r'\b'
        output_context = bool(re.search(r'\b'+presentation+r'\b',instructions,re.I))
        patterns = modifier+'|'+label+('|' + destination if output_context else '')
        if re.search(patterns,instructions,re.I):
            if platform == 'yahoo' and re.search(r'\byahoo\s+(?:answers|news)\b',instructions,re.I):
                continue
            selected.append(platform)
    if len(selected) > 1:
        raise ValueError('Conflicting forum platforms; select one forum product')
    if selected == ['yahoo']:
        raise ValueError('Clarification required: Yahoo Answers or Yahoo News comments?')
    mobile = bool(re.search(r'\b(?:iphone|android|phone|mobile)\s+(?:forum\s+)?(?:screenshot|capture|view|post|thread|page|layout)\b|\b(?:as|on|for|in)\s+(?:(?:a|an|my|our|the)\s+)?(?:iphone|android|phone|mobile)\b|\b(?:request_version\s*[:=]\s*2|version[- ]2\s+phone)\b', instructions, re.I))
    desktop = bool(re.search(r'\b(?:desktop|browser)\s+(?:forum\s+)?(?:screenshot|capture|view|page|post|thread)\b|\bdesktop_web\b', instructions, re.I))
    if mobile and desktop:
        raise ValueError('Conflicting desktop and mobile forum views')
    return selected[0] if selected else None, 'mobile' if mobile else 'desktop_web' if desktop else None


def materialize_forum_route(data, prompt=None):
    values = dict(data)
    if values.get('category') != 'forum':
        return values
    visual = dict(values.get('visual_parameters') or {})
    if prompt is not None:
        selected, surface = forum_prompt_route(prompt)
        if surface is None:
            phone = values.get('request_version') == 2 or any(visual.get(key) is not None for key in ('device_profile','os_family','device'))
            surface = visual.get('surface') or ('mobile' if phone else 'desktop_web')
        if selected and values.get('platform') not in (None, '', selected):
            raise ValueError('Intent changed the explicitly requested forum platform')
        values['platform'] = selected or values.get('platform') or 'generic_forum'
        visual['surface'] = surface
        if surface == 'desktop_web' and values.get('request_version') == 2:
            values.pop('request_version')
    else:
        phone = values.get('request_version') == 2 or any(visual.get(key) is not None for key in ('device_profile','os_family','device'))
        visual.setdefault('surface', 'mobile' if phone else 'desktop_web')
        values['platform'] = values.get('platform') or 'generic_forum'
    if values['platform'] == 'yahoo':
        raise ValueError('Clarification required: Yahoo Answers or Yahoo News comments?')
    if values['platform'] not in FORUM_PLATFORMS:
        raise ValueError('Unknown forum platform')
    if visual['surface'] == 'mobile' and values['platform'] != 'generic_forum':
        raise ValueError('Named forum platforms require desktop_web; mobile supports generic_forum only')
    if visual['surface'] not in {'mobile','desktop_web'}:
        raise ValueError('Forums support desktop_web or an explicit generic mobile view')
    values['visual_parameters'] = visual
    values.setdefault('output_formats', ['png'])
    values.setdefault('target_words', 120 if visual['surface'] == 'mobile' else 150)
    return values
