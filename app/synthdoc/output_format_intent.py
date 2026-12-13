import re


FORMATS=r'\.?(?:html|png|pdf)(?:\s*(?:,\s*(?:and\s+)?|and\s+(?:also\s+)?|plus\s+|\+\s*|/\s*|then\s+|followed by\s+)\.?(?:html|png|pdf))*'


def explicit_html_formats(prompt):
    def unquote(match):
        value=match.group(0)[1:-1].strip()
        return value if re.fullmatch(FORMATS,value,re.I) else ' '
    text=re.sub(r'"[^"\n]*"|`[^`\n]*`|(?<!\w)\x27[^\x27\n]*\x27(?!\w)|“[^”\n]*”|‘[^’\n]*’',unquote,prompt)
    patterns=[
        r'\b(?:output_formats?|output formats?|export formats?|formats?)\s*(?::|=|must be|should be)\s*\[?\s*('+FORMATS+r')\b',
        r'\b(?:export|save|deliver|download|output)\s+(?:(?:it|this|the (?:artifact|result|screenshot|page))\s+)?(?:as\s+|in\s+|to\s+)?(?:a\s+|an\s+)?(?:standalone\s+|self-contained\s+|local\s+|downloadable\s+)?(?:both\s+)?('+FORMATS+r')\b',
        r'\b(?:export|save)\s+(?:(?:a|an|the|this|that|my)\s+)?(?:[a-z][a-z-]*\s+){0,6}(?:artifact|result|screenshot|page|view|post|thread|conversation|inbox|email|document|file)\s+to\s+(?:a\s+|an\s+)?(?:standalone\s+|self-contained\s+|local\s+|downloadable\s+)?(?:both\s+)?('+FORMATS+r')\b',
        r'\b(?:as|in)\s+(?:a\s+|an\s+)?(?:standalone\s+|self-contained\s+|local\s+|downloadable\s+)?(?:both\s+)?('+FORMATS+r')\b',
        r'\b(?:create|generate|produce|want|need)\s+(?:a\s+|an\s+)?(?:standalone\s+|self-contained\s+|local\s+|downloadable\s+)?(?:both\s+)?('+FORMATS+r')\s+(?:files?|artifacts?|exports?|outputs?|versions?|webpages?|pages?|views?)\b',
        r'\b(?:with|using)\s+(?:both\s+)?('+FORMATS+r')\s+(?:output|format|export)s?\b',
        r'\b(?:standalone|self-contained|downloadable)\s+('+FORMATS+r')\b',
    ]
    selections={}
    for pattern in patterns:
        for match in re.finditer(pattern,text,re.I):
            prefix=re.split(r'[.!?;\n]',text[:match.start()])[-1]
            clause=re.split(r'[,;.!?\n]|\band\s*$',text[:match.start()])[-1]
            if re.search(r"\b(?:not|never|avoid|don['’]t)\s*(?:(?:export|save|deliver|download|use|include|provide|output|create|generate|produce)(?:ing)?\b[^,;.!?]*)?$|\b(?:without|no)\s*$",clause,re.I):continue
            if re.search(r'\b(?:about|discuss(?:ing)?|explain(?:ing)?|body\s+(?:says|contains)|literal|text\s+(?:says|contains))\b',prefix,re.I) and not re.search(r'(?:\band|,)\s*$',prefix,re.I):continue
            values=re.findall(r'\b(?:html|png|pdf)\b',match.group(1).lower())
            if 'html' in values:selections[match.start(1)]=values
    if not selections:return None
    ordered=[values for _,values in sorted(selections.items())]
    if any(values!=ordered[0] for values in ordered[1:]):raise ValueError('Conflicting explicit HTML output formats')
    return ordered[0]
