import re


ONES={'zero':0,'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,
      'ten':10,'eleven':11,'twelve':12,'thirteen':13,'fourteen':14,'fifteen':15,
      'sixteen':16,'seventeen':17,'eighteen':18,'nineteen':19}
TENS={'twenty':20,'thirty':30,'forty':40,'fifty':50,'sixty':60,'seventy':70,'eighty':80,'ninety':90}
ATOM='|'.join(sorted((*ONES,*TENS),key=len,reverse=True))
DIGITS=r'(?:\d{1,3}(?:,\d{3})+|\d+)'
NUMBER=rf'(?:{DIGITS}|(?:{ATOM})(?:[- ](?:{ATOM}|hundred|thousand|and)){{0,7}})'
UNIT=r'(?:(?:visible|total|sent|individual|chat|text|message)\s+){0,2}(?:messages?|texts?|bubbles?|turns?|exchanges?|pairs?)'
PAIR=r'back[- ]and[- ]forth\s+'
NUMERIC_TOKEN=rf'(?:{DIGITS}(?:\.\d+)?|(?<![\w.])\.\d+)'
NUMERIC_RANGE=re.compile(rf'(?P<low>{NUMERIC_TOKEN})\s*(?:to|through|and|[-–—])\s*(?P<high>{NUMERIC_TOKEN})\s+(?:{PAIR})?{UNIT}\b',re.I)
DECIMAL_EXACT=re.compile(rf'(?:\b{DIGITS}\.\d+|(?<![\w.])\.\d+)(?:\s+|-)\s*(?:{PAIR})?{UNIT}\b',re.I)
COMMA_EXACT=re.compile(rf'\b(?P<number>\d[\d,]*)(?:\s+|-)\s*(?:{PAIR})?{UNIT}\b',re.I)
COMMA_RANGE=re.compile(rf'\b(?P<low>\d[\d,]*)\s*(?:to|through|[-–—])\s*(?P<high>\d[\d,]*)\s+(?:{PAIR})?{UNIT}\b',re.I)
RANGE=re.compile(rf'\b(?:(?:from)\s+)?(?P<low>{NUMBER})\s+(?:to|through)\s+(?P<high>{NUMBER})\s+(?P<pair>{PAIR})?(?P<unit>{UNIT})\b|\bbetween\s+(?P<between_low>{NUMBER})\s+and\s+(?P<between_high>{NUMBER})\s+(?P<between_pair>{PAIR})?(?P<between_unit>{UNIT})\b|\b(?P<digit_low>{DIGITS})\s*[-–—]\s*(?P<digit_high>{DIGITS})\s+(?P<digit_pair>{PAIR})?(?P<digit_unit>{UNIT})\b',re.I)
EXACT=re.compile(rf'\b(?P<number>{NUMBER})(?:\s+|-)\s*(?P<pair>{PAIR})?(?P<unit>{UNIT})\b',re.I)
REVISION_CHANGE=re.compile(rf'\b(?:change|increase|decrease|update|revise)\s+from\s+{NUMBER}\s+to\s+(?P<number>{NUMBER})(?:\s+|-)\s*(?P<pair>{PAIR})?(?P<unit>{UNIT})\b',re.I)
NEGATED=re.compile(r"\b(?:(?:do\s+not|don['’]t)\s+(?:make|create|generate|write|send|add|change|use|set|increase|decrease|revise|update)\s+(?:the\s+)?(?:minus\s+|negative\s+)?|(?:not|without|instead\s+of|rather\s+than)\s+(?:the\s+)?)$",re.I)
DISCUSSED=re.compile(r'\b(?:phrase|quote|quotation|wording|titled|called|body\s+says|title\s*(?::|is|of)|about\s+the\s+(?:phrase|words|text))\s+["\'`]?$',re.I)
ONE_SIDED=re.compile(r'\b(?:one[- ]sided|unanswered\b(?!\s+(?:questions?|issues?|problems?)\b)|no\s+replies|without\s+replies|only\s+one\s+sender|single\s+sender)\b',re.I)
GROUP_KIND=re.compile(r'\bgroup\s+(?:chat|conversation|thread|text)\b',re.I)
GROUP_SIZE=re.compile(rf'\b(?:group\s+of\s+(?P<group_size>{NUMBER})|(?P<people_size>{NUMBER})[- ](?:person|people|participants|speakers|senders|friends|members))\b',re.I)
DATE=re.compile(r'\b\d{4}-\d{2}-\d{2}\b')


def _number(value):
    if re.fullmatch(DIGITS,value):
        result=int(value.replace(',',''))
    else:
        result=0
        current=0
        for token in value.lower().replace('-',' ').split():
            if token in ONES:
                current+=ONES[token]
            elif token in TENS:
                current+=TENS[token]
            elif token=='hundred':
                current*=100
            elif token=='thousand':
                result+=current*1000
                current=0
            elif token!='and':
                raise ValueError('Messaging count uses an unsupported number phrase')
        result+=current
    if result<1:
        raise ValueError('Messaging count must be positive')
    return result


def _pair_bounds(bounds,participants,one_sided,text):
    if not bounds[2]:
        if bounds[3].lower().endswith(('pair','pairs')):
            raise ValueError('Ambiguous message pairs require an explicit back-and-forth structure')
        return dict(minimum=bounds[0],maximum=bounds[1])
    if not bounds[3].lower().endswith(('pair','pairs')):
        return dict(minimum=bounds[0],maximum=bounds[1])
    if one_sided or ONE_SIDED.search(text) or _group_ambiguous(text):
        raise ValueError('Back-and-forth pairs require a two-sided chat, not a one-sided or group chat')
    if participants is not None:
        minimum=getattr(participants,'minimum',None)
        maximum=getattr(participants,'maximum',None)
        if isinstance(participants,dict):
            minimum=participants.get('minimum')
            maximum=participants.get('maximum')
        if minimum!=2 or maximum!=2:
            raise ValueError('Back-and-forth pairs require exactly two participants')
    return dict(minimum=2*bounds[0],maximum=2*bounds[1])


def _group_ambiguous(text):
    sizes=[_number(match.group('group_size') or match.group('people_size')) for match in GROUP_SIZE.finditer(text)]
    return any(size!=2 for size in sizes) or bool(GROUP_KIND.search(text) and not sizes)


def _negated(text,start,revision):
    return bool(NEGATED.search(text[max(0,start-65):start]))


def _discussed(text,start):
    return bool(DISCUSSED.search(text[max(0,start-80):start]))


def _negative_number(text,start):
    return bool(re.search(r'\b(?:minus|negative)\s+$',text[max(0,start-30):start],re.I))


def explicit_message_count(text: str, participants=None, one_sided: bool=False, revision: bool=False) -> dict[str,int] | None:
    if not isinstance(text,str):
        raise ValueError('Messaging count text must be a string')
    decimals=[*DECIMAL_EXACT.finditer(text),*(match for match in NUMERIC_RANGE.finditer(text)
                                               if '.' in match.group('low') or '.' in match.group('high'))]
    malformed=[*(match for match in COMMA_EXACT.finditer(text) if ',' in match.group('number') and not re.fullmatch(DIGITS,match.group('number'))),
               *(match for match in COMMA_RANGE.finditer(text) if any(',' in match.group(key) and not re.fullmatch(DIGITS,match.group(key)) for key in ('low','high')))]
    for match in decimals:
        if not _negated(text,match.start(),revision) and not _discussed(text,match.start()):
            raise ValueError('Messaging count must be a positive whole number')
    for match in malformed:
        if not _negated(text,match.start(),revision) and not _discussed(text,match.start()):
            raise ValueError('Messaging count has malformed comma grouping')
    selections=[]
    occupied=[match.span() for match in [*decimals,*malformed,*DATE.finditer(text)]]
    if revision:
        for match in REVISION_CHANGE.finditer(text):
            if _negated(text,match.start(),revision) or _discussed(text,match.start()):
                continue
            count=_number(match.group('number'))
            selections.append(_pair_bounds((count,count,bool(match.group('pair')),match.group('unit')),participants,one_sided,text))
            occupied.append(match.span())
    for match in RANGE.finditer(text):
        if any(start<=match.start()<end for start,end in occupied) or _negated(text,match.start(),revision) or _discussed(text,match.start()):
            continue
        if _negative_number(text,match.start()):
            raise ValueError('Messaging count must be positive')
        if match.start()>0 and text[match.start()-1]=='-':
            raise ValueError('Messaging count must be positive')
        low=match.group('low') or match.group('between_low') or match.group('digit_low')
        high=match.group('high') or match.group('between_high') or match.group('digit_high')
        pair=match.group('pair') or match.group('between_pair') or match.group('digit_pair')
        unit=match.group('unit') or match.group('between_unit') or match.group('digit_unit')
        lower,upper=_number(low),_number(high)
        if lower>upper:
            raise ValueError('Messaging count range maximum must be at least minimum')
        selections.append(_pair_bounds((lower,upper,bool(pair),unit),participants,one_sided,text))
        occupied.append(match.span())
    for match in EXACT.finditer(text):
        if any(start<=match.start()<end for start,end in occupied) or _negated(text,match.start(),revision) or _discussed(text,match.start()):
            continue
        if _negative_number(text,match.start()):
            raise ValueError('Messaging count must be positive')
        if match.start()>0 and text[match.start()-1]=='-':
            raise ValueError('Messaging count must be positive')
        count=_number(match.group('number'))
        selections.append(_pair_bounds((count,count,bool(match.group('pair')),match.group('unit')),participants,one_sided,text))
    if not selections:
        return None
    first=selections[0]
    if any(value!=first for value in selections[1:]):
        raise ValueError('Conflicting explicit messaging counts')
    return first
