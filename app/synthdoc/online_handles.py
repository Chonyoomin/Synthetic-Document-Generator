import copy
import re

from .handles import generate_handle, validate_handle


ONLINE_CATEGORIES={'social_media','video_platform','video_comments','forum','forums','webpage','blog','blogs'}


def online_handles_enabled(request):
    return request.category in ONLINE_CATEGORIES or request.category=='messaging' and (
        request.visual_parameters.surface=='desktop_web' or request.platform in {'discord','telegram','messenger'})


def explicit_handle(value,platform=''):
    if platform=='reddit' and value.startswith('u/'):
        value=value[2:]
    return validate_handle(value)


def assign_online_handles(identities,request,seed,job_id,preserve_legacy=False):
    people=copy.deepcopy(identities)
    overrides={}
    for key,value in request.identity_handles.items():
        matches=[person for index,person in enumerate(people,1)
                 if key in {person['identity_id'],f'speaker_{index}',*(['author'] if index==1 else [])}]
        if len(matches)!=1:
            raise ValueError('Explicit handle target must identify one supplied identity: '+key)
        identity_id=matches[0]['identity_id']
        handle=explicit_handle(value,request.platform)
        if identity_id in overrides and overrides[identity_id]!=handle:
            raise ValueError('Conflicting explicit handles for one identity')
        overrides[identity_id]=handle
    used=set()
    for person in people:
        handle=overrides.get(person['identity_id']) or person.get('handle')
        if handle:
            handle=validate_handle(handle)
            if handle.casefold() in used:
                raise ValueError('Duplicate canonical handle in identity pool')
            used.add(handle.casefold())
            if person['identity_id'] in overrides:
                person.update(handle=handle,handle_recipe_version=1,handle_family='explicit',handle_seed='explicit')
    scope='group:'+request.identity_group if request.reuse_identities else f'job:{job_id}:seed:{seed}'
    for person in people:
        if person.get('handle') or preserve_legacy:
            continue
        recipe=generate_handle(person['identity_id'],scope,used)
        person.update(recipe)
        used.add(person['handle'].casefold())
    return people


def identity_aliases(identities,platform='',display_names=None):
    aliases={str(person[key]):person for person in identities
             for key in ('identity_id','name','username','handle') if person.get(key)}
    by_id={person['identity_id']:person for person in identities}
    for item in display_names or []:
        person=by_id.get(item.get('identity_id'))
        name=item.get('name')
        if person and name:
            if name in aliases and aliases[name]['identity_id']!=person['identity_id']:
                raise ValueError('Display name conflicts with a supplied identity')
            aliases[name]=person
    for person in identities:
        if person.get('handle'):
            aliases['@'+person['handle']]=person
            if platform=='reddit':
                aliases['u/'+person['handle']]=person
    return aliases


def validate_known_authors(content,identities,platform=''):
    if not any(person.get('handle_recipe_version') for person in identities):
        return
    people=identity_aliases(identities,platform,content.get('display_names'))
    authors=[message.get('sender','') for message in content.get('messages',[])]
    authors.extend((content.get(key) or {}).get('author','') for key in ('social','webpage','forum'))
    for author in authors:
        if author and author not in people:
            raise ValueError('New online author must resolve to a supplied identity: '+author)


def model_handle_content(content,identities,platform=''):
    result=copy.deepcopy(content)
    validate_known_authors(result,identities,platform)
    people=identity_aliases(identities,platform,result.get('display_names'))
    versioned=any(person.get('handle_recipe_version') for person in identities)
    if not versioned:
        return result
    for message in result.get('messages',[]):
        person=people.get(message['sender'])
        if person and person.get('handle'):
            message['handle']=person['handle']
            message['sender']=person['identity_id']
    social=result.get('social')
    if social is not None:
        author=social.get('author') or identities[0]['identity_id']
        person=people.get(author)
        if person and person.get('handle'):
            social['handle']=person['handle']
            social['author']=person['identity_id']
    webpage=result.get('webpage')
    if webpage and webpage.get('author'):
        webpage['author']=people[webpage['author']]['identity_id']
    forum=result.get('forum')
    if forum and forum.get('author'):
        forum['author']=people[forum['author']]['identity_id']
    return result


def presentation_identities(content,platform=''):
    people=[*content.get('identities',[])]
    if content.get('identity') and content['identity'] not in people:
        people.insert(0,content['identity'])
    validate_known_authors(content,people,platform)
    aliases=identity_aliases(people,platform,content.get('display_names'))
    used={}
    for person in people:
        if not person.get('handle_recipe_version'):
            continue
        handle=validate_handle(person['handle'])
        if handle in used and used[handle]!=person['identity_id']:
            raise ValueError('Duplicate explicit canonical handles')
        used[handle]=person['identity_id']
    claims=[(message.get('sender',''),message.get('handle','')) for message in content.get('messages',[])]
    social=content.get('social') or {}
    claims.append((social.get('author') or (people[0]['identity_id'] if people else ''),social.get('handle','')))
    for sender,value in claims:
        person=aliases.get(sender)
        if value and person and person.get('handle_recipe_version'):
            if explicit_handle(value,platform)!=person['handle']:
                raise ValueError('Conflicting explicit handle for saved identity')
    return people
