import re

from .contracts import Content, validate_webpage_text
from .social_presentation import social_presentation
from .online_handles import presentation_identities
from .time_presentation import format_time


def webpage_presentation(content, time_context=None):
    parsed = Content.model_validate({key: value for key, value in content.items()
                                     if key not in {'identity', 'identities', 'scenario', 'chat_title'}})
    if parsed.webpage is None:
        raise ValueError('Webpage content requires typed site metadata')
    webpage = parsed.webpage.model_dump()
    identities = presentation_identities(content)
    versioned=any(person.get('handle_recipe_version') for person in identities)
    known = {person.get('identity_id') for person in identities}
    for value in [webpage['author'], *(message.sender for message in parsed.messages)]:
        if re.fullmatch(r'PERSON_[0-9]+', value) and value not in known:
            if versioned:
                raise ValueError('New webpage author must resolve to a supplied identity')
            known.add(value)
            index = len(identities) + 1
            identities.append(dict(identity_id=value, name=f'Contributor {index}', username=f'contributor_{index}'))
    presentation = social_presentation(dict(content, identities=identities, social={'author': webpage['author']}), 'forum_thread', time_context=time_context)
    by_id = {message['message_id']: message for message in presentation['messages']}
    for message in presentation['messages']:
        message['parent_sender'] = by_id[message['parent_id']]['sender'] if message['parent_id'] else ''
        if not time_context:
            message['time'] = message['timestamp'] or message['time']
        if not message['canonical_handle']:
            message['handle']=''
        if message['parent_id'] and not by_id[message['parent_id']]['canonical_handle']:
            message['parent_handle']=''
    webpage['author'] = presentation['author'] if webpage['author'] else ''
    webpage['published_time'] = format_time(webpage['published_at'], time_context, 'datetime') if time_context and webpage['published_at'] else webpage['published_at']
    webpage['author_handle']=presentation['handle'] if webpage['author'] and presentation['canonical_handle'] else ''
    webpage['messages'] = presentation['messages']
    webpage['thread'] = presentation['thread']
    validate_webpage_text(webpage)
    return webpage
