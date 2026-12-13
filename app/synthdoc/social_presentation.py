import re
from datetime import datetime

from .contracts import Message, SocialPresentation
from .online_handles import identity_aliases, presentation_identities
from .time_presentation import format_time


def social_presentation(content, platform, time_context=None):
    social = SocialPresentation.model_validate(content.get('social') or {}).model_dump()
    identities = presentation_identities(content,platform)
    people = identity_aliases(identities,platform)

    def display(value, handle='', index=1):
        person = people.get(value, {})
        name = person.get('name') or value or f'Contributor {index}'
        if re.search(r'PERSON_[0-9]+', name):
            name = f'Contributor {index}'
        username = person.get('handle') or handle or person.get('username') or re.sub(r'[^a-z0-9_]+', '_', name.lower()).strip('_')
        if re.search(r'PERSON_[0-9]+', username, re.I):
            username = person.get('username') or f'contributor_{index}'
        return name, '@' + (username.lstrip('@') or f'contributor_{index}')

    def short_time(value):
        if not value:
            return 'Just now'
        try:
            return datetime.fromisoformat(value.replace('Z', '+00:00')).strftime('%H:%M')
        except ValueError:
            return value

    messages = []
    by_id = {}
    for index, raw in enumerate(content.get('messages', []), 1):
        message = Message.model_validate(raw).model_dump()
        message_id = message['message_id'] or f'message_{index}'
        parent = message['parent_id']
        if message_id in by_id or parent and parent not in by_id:
            raise ValueError('Message IDs must be unique and replies must reference earlier messages')
        name, handle = display(message['sender'], message['handle'], index)
        person=people.get(message['sender'],{})
        timestamp = message['timestamp']
        visible_time = format_time(timestamp or time_context['captured_at'], time_context, 'clock' if platform == 'livestream_chat' else 'relative') if time_context else short_time(timestamp)
        item = dict(message, message_id=message_id, sender=name, handle=handle,
                    identity_id=person.get('identity_id','') if person.get('handle_recipe_version') else '',canonical_handle=person.get('handle',''),
                    time=visible_time, datetime_label=format_time(timestamp or time_context['captured_at'], time_context, 'datetime') if time_context else timestamp,
                    children=[],
                    parent_handle=by_id[parent]['handle'] if parent else '',
                    depth=by_id[parent]['depth'] + 1 if parent else 0)
        by_id[message_id] = item
        if parent:
            by_id[parent]['children'].append(item)
        messages.append(item)
    roots = [message for message in messages if not message['parent_id']]
    thread = []
    pending = list(reversed(roots))
    while pending:
        item = pending.pop()
        thread.append(item)
        pending.extend(reversed(item['children']))
    fallback = identities[0].get('name', '') if identities else messages[0]['sender'] if messages else ''
    author_key=social['author'] or fallback
    author, handle = display(author_key, social['handle'])
    timestamp = social['timestamp'] or (messages[0]['timestamp'] if messages else '')
    context = social['context'] or next((field['value'] for field in content.get('fields', [])
                                         if field['label'].lower() in {'context', 'community', 'channel'}), '')
    defaults = {'reddit': 'Community', 'instagram': 'Following', 'x': 'Post', 'dating_profile': 'People',
                'youtube_comments': 'Channel', 'livestream_chat': 'Live stream'}
    return dict(social, context=context or defaults.get(platform, 'Conversation'), author=author,
                handle=handle, canonical_handle=people.get(author_key,{}).get('handle',''),
                identity_id=people.get(author_key,{}).get('identity_id','') if people.get(author_key,{}).get('handle_recipe_version') else '', timestamp=timestamp,
                time=format_time(timestamp or time_context['captured_at'], time_context, 'relative') if time_context else short_time(timestamp),
                datetime_label=format_time(timestamp or time_context['captured_at'], time_context, 'datetime') if time_context else timestamp,
                comments=social['comments'] if social['comments'] is not None else len(messages),
                messages=messages, roots=roots, thread=thread)
