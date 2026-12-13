import re
from typing import Any,Literal

from .contracts import Contract,HtmlOptions,parse_category_request


class HtmlBrief(Contract):
    version: Literal[1] = 1
    route: Literal['html'] = 'html'
    prompt: str
    topic: str
    purpose: str
    page_type: str
    design_reference: Literal['broadcast','network','world','journal','neutral']
    category: str
    platform: str
    viewport: dict[str,Any]
    tone: str
    language: str
    content_constraints: list[str]
    visual_priorities: list[str]
    format_order: list[Literal['html','png','pdf']]
    request_snapshot: dict[str,Any]


def explicit_news_reference(prompt):
    brand=r'(?:broadcast|network|world|journal|neutral)'
    quotes=r'`[^`]*`|"[^"]*"|“[^”]*”|(?<!\w)\x27[^\x27]*\x27(?!\w)|‘[^’]*’'
    def quoted(match):
        value=match.group()[1:-1].strip()
        return value if re.fullmatch(brand+r'(?:[ -]+(?:style|inspired))?',value,re.I) else ' '
    text=re.sub(quotes,quoted,prompt).casefold()
    patterns=[r'\b('+brand+r')[ -]+(?:style|inspired)\b',
              r'\b(?:publisher|design|style)\s+reference\s*(?::|=|is|must be)?\s*('+brand+r')\b',
              r'\b(?:in|using|with)\s+(?:the\s+)?(?:style|design|layout)\s+of\s+(?:the\s+)?('+brand+r')\b',
              r'\b(?:use|using|with|follow|match)\s+(?:(?:the|a)\s+)?('+brand+r')(?:[\x27’]s)?(?:\s+(?:article|news))?\s+(?:style|design|layout)\b',
              r'\buse\s+(?:the\s+)?('+brand+r')\s+as\s+(?:the\s+|a\s+)?(?:(?:publisher|design|style)\s+)?reference\b',
              r'\binspired\s+by\s+(?:the\s+)?('+brand+r')\b']
    found=set()
    for pattern in patterns:
        for match in re.finditer(pattern,text):
            prefix=text[max(0,match.start()-90):match.start()]
            if re.search(r"\b(?:not|never|avoid|without|don['’]t)\s+(?:(?:use|using|follow|following|match|matching|adopt|adopting|choose|choosing|include|including|be|being|inspired|by|in|with|the|a|an|any)\s+)*$",prefix):continue
            if not re.search(r'\b(?:with|using|in)\s+(?:the\s+)?$',prefix) and re.search(r'\b(?:about|discussing|explaining|describing)\s+(?:\w+\s+){0,3}$',prefix):continue
            if re.search(r'\b(?:body|title|text)\s+(?:says|contains|mentions|reads)\s*$',prefix):continue
            name=' '.join(match.group(1).split())
            found.add(name)
    if len(found)>1:raise ValueError('Choose one explicit HTML design reference')
    return next(iter(found),None)


def html_brief(request):
    request=parse_category_request(request)
    if 'html' not in request.output_formats:raise ValueError('HtmlWorkflow requires explicit HTML output')
    options=request.html_options or HtmlOptions(design_reference=explicit_news_reference(request.prompt))
    visual=request.visual_parameters
    viewport=dict(surface=visual.surface,width=visual.width,height=visual.height,theme=visual.theme)
    if visual.device is not None:viewport['device']=visual.device.model_dump()
    return HtmlBrief(prompt=request.prompt,topic=request.topic or request.prompt,purpose=options.purpose,
                     page_type=options.page_type or (request.platform if request.category=='webpage' and request.platform else request.category),design_reference=options.design_reference or 'neutral',
                     category=request.category,platform=request.platform,viewport=viewport,tone=request.tone,
                     language=request.language,content_constraints=list(options.content_constraints),
                     visual_priorities=list(options.visual_priorities),format_order=list(request.output_formats),request_snapshot=request.model_dump())
