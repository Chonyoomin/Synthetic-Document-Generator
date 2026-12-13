import copy

from .chat_presentation import chat_presentation
from .contracts import WebAddress
from .forum_addresses import forum_address
from .social_presentation import social_presentation
from .web_addresses import desktop_address, webpage_address, desktop_address_v2, webpage_address_v2


def context_address(content,category,platform,version=1):
    if category in {'social_media','video_platform','video_comments'}:
        context=social_presentation(content,platform)['context']
    elif category=='messaging':
        context=chat_presentation(content,platform)['header']
    elif category=='email':
        context=(content.get('email') or {}).get('mailbox') or 'Inbox'
    else:
        raise ValueError('Canonical desktop address requires a supported browser route')
    resolve=desktop_address_v2 if version==2 else desktop_address
    return resolve('video_platform' if category=='video_comments' else category,platform,context,content['title'])


def resolve_web_address(content,category,platform,surface):
    saved=content.get('web_address')
    if category == 'forum' and surface == 'desktop_web':
        forum = content.get('forum')
        if not forum or forum.get('platform','generic_forum') != platform:
            raise ValueError('Desktop forum requires matching typed forum metadata')
        resolved = forum_address(platform,forum['site_name'],content['title'],forum.get('context',''),forum.get('host'),forum.get('path'))
        resolved = WebAddress.model_validate(resolved).model_dump()
        if saved and WebAddress.model_validate(saved).model_dump() != resolved:
            raise ValueError('Saved forum address does not match its visible site, platform and title')
        return resolved
    webpage=content.get('webpage') or {}
    if not saved and not webpage.get('url_derivation_version') and webpage.get('path') is None:
        return None
    if surface!='desktop_web':
        raise ValueError('Canonical browser addresses require desktop_web')
    version=(saved or {}).get('url_derivation_version') or webpage.get('url_derivation_version') or 1
    if content.get('presentation_policy_version')==2 and version!=2:
        raise ValueError('New presentation requires a version-2 browser address')
    if category=='webpage':
        resolve=webpage_address_v2 if version==2 else webpage_address
        resolved=resolve(webpage['site_name'],content['title'],'landing' if platform=='landing_page' else platform,webpage['host'],webpage.get('path'))
    else:
        resolved=context_address(content,category,platform,version)
    resolved=WebAddress.model_validate(resolved).model_dump()
    if saved and WebAddress.model_validate(saved).model_dump()!=resolved:
        raise ValueError('Saved browser address does not match visible site, context or title')
    return resolved


def materialize_web_address(content,request,identities,prior=None,enabled=True):
    result=copy.deepcopy(content)
    result.pop('web_address',None)
    if request.visual_parameters.surface!='desktop_web':
        return result
    webpage=result.get('webpage')
    if not enabled:
        if webpage:
            webpage.pop('path',None)
            webpage.pop('url_derivation_version',None)
        return result
    version=2 if request.presentation_policy_version==2 else 1
    if request.category == 'forum':
        forum = result.get('forum')
        if not forum or forum.get('platform','generic_forum') != request.platform:
            raise ValueError('New desktop forum requires metadata for its selected platform')
        previous = (prior or {}).get('forum') or {}
        name = request.site_name or previous.get('site_name') or forum['site_name']
        host = request.site_host or previous.get('host') or forum.get('host')
        path = request.page_path or forum.get('path')
        resolved = forum_address(request.platform,name,result['title'],forum.get('context',''),host,path)
        forum.update(site_name=name,host=resolved['host'],path=resolved['path'])
    elif request.category=='webpage':
        if not webpage:
            raise ValueError('New webpage requires visible site metadata')
        previous=(prior or {}).get('webpage') or {}
        name=request.site_name or previous.get('site_name') or webpage['site_name']
        host=request.site_host or (previous.get('host') if not request.site_name and previous.get('url_derivation_version',1)==version else None)
        resolve=webpage_address_v2 if version==2 else webpage_address
        resolved=resolve(name,result['title'],'landing' if request.platform=='landing_page' else request.platform,host,request.page_path)
        webpage.update(site_name=name,host=resolved['host'],path=resolved['path'],url_derivation_version=version)
    else:
        resolved=context_address(dict(result,identity=identities[0],identities=identities),request.category,request.platform,version)
    result['web_address']=WebAddress.model_validate(resolved).model_dump()
    return result
