import re
from datetime import timedelta, timezone
from html.parser import HTMLParser

from .time_presentation import LOCALES, format_time, make_time_context, validate_timestamp


TIMESTAMP_KEYS={'timestamp','sent_at','published_at'}


def explicit_output_locale(prompt):
    token=r'[A-Za-z][A-Za-z0-9_-]{1,29}'
    boundary=r'(?:^|[.;\n,]|\band\s+)\s*'
    instructions=(r'(?:\b(?:with|using)\s+(?:the\s+)?(?:output\s+)?locale\s*(?:set\s+to|:|=)?|'
                  +boundary+r'(?:please\s+)?(?:use|set)\s+(?:the\s+)?(?:output\s+)?locale\s*(?:to|:|=)?|'
                  +boundary+r'(?:the\s+)?(?:output|rendering|display)\s+locale\s*(?:is|must be|should be|:|=)?|'
                  +boundary+r'locale\s*[:=])')
    quoted=[match.span() for match in re.finditer(r"\"(?:\\.|[^\"\\])*\"|(?<!\w)'(?:\\.|[^'\\])*'|`[^`]*`|“[^”]*”|‘[^’]*’",prompt)]
    values=[]
    for match in re.finditer(instructions+r'\s*["\'`]?('+token+r')',prompt,re.I):
        if any(start<=match.start()<end for start,end in quoted):
            continue
        scope_start=max((end for _,end in quoted if end<=match.start()),default=0)
        prefix='' if re.match(r'\s*[.;\n,]',match[0]) else re.split(r'[.;\n,]',prompt[scope_start:match.start()])[-1]
        if re.search(r'\b(?:body|text|paragraph|caption)\s+(?:says?|reads?|states?|contains?|(?:must|should)\s+(?:say|read))\b|\b(?:discussing|explaining|describing)\b',prefix,re.I):
            continue
        value=LOCALES.get(match[1].replace('-','_'))
        if value is None:
            raise ValueError('Explicit output locale is unsupported; use en_US, ko_KR, fr_FR or es_ES')
        values.append(value)
    if len(set(values))>1:
        raise ValueError('Conflicting explicit output locale instructions')
    return values[0] if values else None


def validate_prompt_time(request):
    locale=explicit_output_locale(request.prompt)
    if locale and LOCALES.get(request.faker.locale.replace('-','_'))!=locale:
        raise ValueError('Explicit output locale was omitted or changed')
    zone=re.search(r'\b(?:(?:with|using|use|set)\s+(?:the\s+)?(?:time zone|timezone)\s*(?:to|:|=)?|(?:time zone|timezone|time_zone)\s*[:=])\s*["\'`]?(UTC[^\s,;]*|[A-Za-z_]+/[^\s,;]+)',request.prompt,re.I)
    capture=re.search(r'\b(?:captured_at\s*[:=]|capture(?: time)?\s*(?:at|on|is|:|=)|screenshot[, ]+captured\s+(?:at|on))\s*(\d{4}-[^\s,;]+(?:\s+\d{2}:[^\s,;]+)?)',request.prompt,re.I)
    if zone and request.time_zone!=zone.group(1).rstrip('."\'`'):
        raise ValueError('Explicit screenshot time zone was omitted or changed')
    if capture:
        expected=validate_timestamp(capture.group(1).rstrip('.'),request.time_zone or 'UTC')
        if request.captured_at is None or validate_timestamp(request.captured_at,request.time_zone or 'UTC')!=expected:
            raise ValueError('Explicit capture instant was omitted or changed')


def temporal_values(content, record=False):
    from .record_formats import DATE_FIELDS, field_key
    values=[]
    def visit(node):
        if isinstance(node,dict):
            for key,value in node.items():
                if key=='time_presentation':
                    continue
                if key in TIMESTAMP_KEYS and value:
                    values.append(value)
                elif isinstance(value,(dict,list)):
                    visit(value)
        elif isinstance(node,list):
            for value in node:
                visit(value)
    visit(content)
    if not record:
        return values
    values.extend(field['value'] for field in content.get('fields',[]) if field_key(field.get('label','')) in DATE_FIELDS and field.get('value'))
    for table in content.get('tables',[]):
        for index,column in enumerate(table.get('columns',[])):
            if column.get('key')=='timestamp':
                values.extend(row[index] for row in table.get('rows',[]) if len(row)>index and row[index])
    return values


def event_instant(value, time_zone):
    return validate_timestamp(value+'T00:00:00' if isinstance(value,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}',value) else value,time_zone)


def display_time(value, context, style='datetime'):
    if isinstance(value,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):
        return format_time(value+'T00:00:00',context,'date' if style=='datetime' else style)
    return format_time(value,context,style)


def validate_content_time(content, context, record=False):
    from .historical_forum import validate_historical_content
    validate_historical_content(content,context)
    capture=validate_timestamp(context['captured_at'],context['time_zone'])
    for value in temporal_values(content,record):
        if event_instant(value,context['time_zone'])>capture:
            raise ValueError('A visible event occurs after the selected capture instant')
    return context


def prepare_time_content(content, locale='en_US', time_zone='UTC', captured_at=None, reference_at=None, record=False):
    if content.get('presentation_policy_version')!=2:
        return content
    saved=content.get('time_presentation')
    if saved:
        context=make_time_context(saved['locale'],saved['time_zone'],saved['captured_at'])
        if captured_at is not None and validate_timestamp(captured_at,context['time_zone'])!=validate_timestamp(context['captured_at'],context['time_zone']):
            raise ValueError('Capture instant conflicts with the saved time presentation context')
    else:
        selected=captured_at or reference_at
        if selected is None:
            instants=[event_instant(value,time_zone) for value in temporal_values(content,record)]
            if not instants:
                return content
            selected=(max(instants,key=lambda value:value.astimezone(timezone.utc))+timedelta(minutes=5)).isoformat()
        context=make_time_context(locale,time_zone,selected)
    validate_content_time(content,context,record)
    return dict(content,time_presentation=context)


class TimeText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.values=[]

    def handle_starttag(self,tag,attrs):
        self.values.extend(value for key,value in attrs if value)

    def handle_data(self,value):
        self.values.append(value)


def validate_time_html(html):
    parser=TimeText()
    parser.feed(html)
    if any(re.search(r'\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}',value) for value in parser.values):
        raise ValueError('New screenshot HTML cannot expose a raw ISO timestamp')
