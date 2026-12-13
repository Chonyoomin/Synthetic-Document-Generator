import copy
import hashlib
import json
import re

from .message_count_intent import NUMBER, explicit_message_count


KINDS=('inbox_rows','adjacent_conversations','thread_entries','replies')


def activity_kind(request):
    from .contracts import DESKTOP_PLATFORMS,GENERATION_SCOPES
    category=request.category
    surface=request.visual_parameters.surface
    platform=request.platform or request.artifact_type
    platform={'hotmail':'outlook','teams':'microsoft_teams'}.get(platform,platform)
    if category=='social_media' and platform=='dating_profile':return None
    if surface!='mobile' and platform not in DESKTOP_PLATFORMS.get((category,surface),()):
        return None
    if surface=='mobile' and platform not in GENERATION_SCOPES.get(category,()) and not (category=='forum' and platform in {'','generic_forum','discussion_thread','reply'}):
        return None
    if category=='email':return 'inbox_rows'
    if category=='messaging':return 'adjacent_conversations'
    if category in {'forum','social_media','video_platform'} or category=='webpage' and platform=='forum_thread':return 'thread_entries'
    return None


def explicit_activity_inputs(text):
    text=re.sub(r'"[^"\n]*"|`[^`\n]*`|(?<!\w)\x27[^\x27\n]*\x27(?!\w)|“[^”\n]*”|‘[^’\n]*’',' ',text)
    output={}
    counts={}
    for match in re.finditer(r'\b(?:activity[_ ]level\s*(?::|=|must be|should be|is|to)\s*(auto|quiet|active|busy)|(?:use|set|with)\s+(?:an?\s+)?(auto|quiet|active|busy)\s+activity\b|(?:make|keep)\s+(?:the\s+)?activity\s+(quiet|quieter|active|busy|busier))',text,re.I):
        prefix=text[max(0,match.start()-100):match.start()]
        if re.search(r'\b(?:body\s+(?:says|contains)|literal|discuss(?:ing)?|explain(?:ing)?)\b[^.!?;]*$',prefix,re.I):continue
        if re.search(r"\b(?:not|never|avoid|don['’]t)\s*$",prefix,re.I):continue
        value=next(value for value in match.groups() if value).lower()
        value={'quieter':'quiet','busier':'busy'}.get(value,value)
        if 'activity_level' in output and output['activity_level']!=value:raise ValueError('Conflicting activity levels')
        output['activity_level']=value
    labels=r'inbox rows?|inbox entries|adjacent conversations?|neighboring conversations?|comments?|answers?|thread entries|live[- ]chat (?:entries|messages)|repl(?:y|ies)'
    number=rf'(?:[+-]?[\d.,]+|{NUMBER})'
    amount=rf'(?:between\s+)?{number}(?:\s*(?:to|through|and|[-–—])\s*{number})?'
    item=r'(?:exactly\s+)?('+amount+r')\s+(?:(?:visible|total|reddit|quora|youtube|yahoo answers|yahoo news)\s+)?('+labels+r')\b'
    continuation=re.compile(r'\s*(?:,\s*(?:including|and(?:\s+including)?)?|and(?:\s+including)?|including)\s*'+item,re.I)
    matches=[]
    for match in re.finditer(r'\b(?:with|include|show|use|set|request|create|generate|change to)\s+'+item,text,re.I):
        prefix=text[max(0,match.start()-100):match.start()]
        if re.search(r'\b(?:body\s+(?:says|contains)|literal|discuss(?:ing)?|explain(?:ing)?)\b[^.!?;]*$',prefix,re.I):continue
        if re.search(r"\b(?:not|never|avoid|don['’]t)\s*$",prefix,re.I):continue
        matches.append(match)
        following=continuation.match(text,match.end())
        while following is not None:
            matches.append(following)
            following=continuation.match(text,following.end())
    for match in matches:
        number=match.group(1).strip()
        if not re.match(r'^(?:[\d.,-]|zero\b|one\b|two\b|three\b|four\b|five\b|six\b|seven\b|eight\b|nine\b|ten\b|eleven\b|twelve\b|thirteen\b|fourteen\b|fifteen\b|sixteen\b|seventeen\b|eighteen\b|nineteen\b|twenty\b|thirty\b|forty\b|fifty\b|between\b)',number,re.I):continue
        bounds={'minimum':0,'maximum':0} if number.lower() in {'0','zero'} else explicit_message_count(number+' messages')
        if bounds is None:raise ValueError('Explicit activity count needs a whole number or range')
        label=match.group(2).lower()
        key='inbox_rows' if label.startswith('inbox') else 'adjacent_conversations' if 'conversations' in label or 'conversation' in label else 'replies' if label.startswith('repl') else 'thread_entries'
        if key in counts and counts[key]!=bounds:raise ValueError('Conflicting activity counts')
        counts[key]=bounds
    if counts:output['activity_counts']=counts
    return output


def materialize_activity_request(values,text=None):
    values=dict(values)
    if values.get('category') not in {'email','messaging','social_media','video_platform','forum','webpage'} or values.get('category')=='webpage' and values.get('platform')!='forum_thread':return values
    explicit=explicit_activity_inputs(values.get('prompt','') if text is None else text)
    for key,value in explicit.items():
        existing=values.get(key)
        if key=='activity_counts':
            existing=existing.model_dump(exclude_none=True) if hasattr(existing,'model_dump') else existing or {}
            if any(existing.get(k,v)!=v for k,v in value.items()):raise ValueError('Explicit activity count conflicts with structured settings')
            values[key]=dict(existing,**value)
        elif existing is not None and existing!=value:raise ValueError('Explicit activity level conflicts with structured settings')
        else:values[key]=value
    return values


def activity_signature(request):
    counts=request.activity_counts.model_dump(exclude_none=True) if request.activity_counts else {}
    visual=request.visual_parameters
    values=dict(category=request.category,platform=request.platform,surface=visual.surface,viewport=[visual.width,visual.height],level=request.activity_level or 'auto',counts=counts,message_count=request.message_count.model_dump() if request.message_count else None)
    return hashlib.sha256(json.dumps(values,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def plan_activity(request,job_id,index,seed,selected_messages=None,saved=None):
    kind=activity_kind(request)
    if kind is None:return None
    signature=activity_signature(request)
    selection=dict(job_id=job_id,artifact_index=index,seed=seed,surface=request.visual_parameters.surface,viewport=[request.visual_parameters.width,request.visual_parameters.height])
    if saved is not None and saved.get('request_signature')==signature and saved.get('selection')==selection:
        result=copy.deepcopy(saved)
        if selected_messages is not None:result['selected_conversation_messages']=selected_messages
        return result
    key=f'{job_id}:{index}:{seed}:{request.platform}:{request.visual_parameters.surface}:{request.visual_parameters.width}:{request.visual_parameters.height}'
    def pick(name,low,high):
        return low+int(hashlib.sha256((key+':'+name).encode()).hexdigest()[:16],16)%(high-low+1)
    level=request.activity_level or 'auto'
    if level=='auto':level=('active','busy')[pick('level',0,1)]
    low,high={'quiet':(2,4),'active':(5,7),'busy':(8,10)}[level]
    if kind=='inbox_rows':high=min(high,8);low=min(low,high)
    if kind=='adjacent_conversations' and request.visual_parameters.surface=='mobile':low=high=0
    if kind=='thread_entries' and request.platform in {'quora','yahoo_answers'}:
        low,high={'quiet':(2,3),'active':(5,6),'busy':(7,8)}[level]
    if kind=='thread_entries' and request.platform=='livestream_chat':low+=3;high+=5
    if request.visual_parameters.surface=='mobile' and kind=='thread_entries':high+=3
    if request.visual_parameters.width<=1280 and request.visual_parameters.surface!='mobile':high=max(low,high-1)
    counts=request.activity_counts.model_dump(exclude_none=True) if request.activity_counts else {}
    explicit=counts.get(kind)
    if kind=='thread_entries' and request.message_count is not None:explicit=request.message_count.model_dump()
    reply=counts.get('replies')
    if explicit:low,high=explicit['minimum'],explicit['maximum']
    if reply and reply['minimum']>high:
        if explicit:raise ValueError('Reply count exceeds the total thread entry count')
        high=reply['maximum']+1
        low=reply['minimum']+1
    if reply:low=max(low,reply['minimum'])
    total=pick(kind,low,high)
    targets={kind:total}
    bounds={kind:dict(minimum=low,maximum=high)}
    if kind=='thread_entries' and request.platform!='livestream_chat':
        rlow,rhigh=(reply['minimum'],min(reply['maximum'],total)) if reply else (0,min(total//2,3))
        targets['replies']=pick('replies',rlow,rhigh)
        bounds['replies']=dict(minimum=rlow,maximum=rhigh)
    result=dict(version=1,request_signature=signature,selection=selection,level=level,targets=targets,bounds=bounds,composition_seed=hashlib.sha256((key+':composition').encode()).hexdigest()[:16],explicit_targets=sorted(set(counts)|({'thread_entries'} if kind=='thread_entries' and request.message_count else set())))
    if selected_messages is not None:result['selected_conversation_messages']=selected_messages
    return result


def validate_activity_plan(plan,request):
    if plan is None:
        if activity_kind(request) is not None:raise ValueError('Interactive artifact is missing its activity plan')
        return
    kind=activity_kind(request)
    allowed={kind,'replies'} if kind=='thread_entries' and request.platform!='livestream_chat' else {kind}
    if plan.get('version')!=1 or plan.get('request_signature')!=activity_signature(request) or set(plan.get('targets',{}))-allowed or kind not in plan.get('targets',{}):
        raise ValueError('Activity plan does not match the saved request')
    for key,value in plan['targets'].items():
        bounds=plan.get('bounds',{}).get(key,{})
        if type(value) is not int or not 0<=bounds.get('minimum',-1)<=value<=bounds.get('maximum',-1):raise ValueError('Activity plan target is outside its saved bounds')
    if plan['targets'].get('replies',0)>plan['targets'].get('thread_entries',0):raise ValueError('Activity reply target exceeds total entries')


def revise_activity_request(request_data,feedback,activity_level=None,activity_counts=None):
    request_data=copy.deepcopy(request_data)
    activity_edit=explicit_activity_inputs(feedback)
    if activity_level is not None:
        if activity_edit.get('activity_level',activity_level)!=activity_level:raise ValueError('Revision activity level conflicts with feedback')
        activity_edit['activity_level']=activity_level
    if activity_counts is not None:
        supplied=activity_counts.model_dump(exclude_none=True) if hasattr(activity_counts,'model_dump') else activity_counts
        if any(supplied.get(key)!=value for key,value in activity_edit.get('activity_counts',{}).items()):raise ValueError('Revision activity counts conflict with feedback')
        activity_edit['activity_counts']=supplied
    if activity_edit:
        if 'activity_counts' in activity_edit:
            counts=dict(request_data.get('activity_counts') or {},**activity_edit['activity_counts'])
            activity_edit['activity_counts']=counts
            if request_data.get('category')!='messaging' and request_data.get('message_count') and 'thread_entries' in counts:
                request_data['message_count']=dict(counts['thread_entries'])
        request_data.update(activity_edit)
    return request_data
