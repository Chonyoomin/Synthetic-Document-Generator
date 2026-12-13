import re
from datetime import datetime, timedelta

from .online_handles import identity_aliases, presentation_identities
from .time_presentation import format_time, validate_timestamp
from .output_language import language_code, translation_map, ui_text


def chat_presentation(content, platform, time_context=None, language='en'):
    identities = presentation_identities(content,platform)
    aliases = identity_aliases(identities,platform)
    aliases.update({person['email']:person for person in identities if person.get('email')})
    missing = {}

    def display(value):
        if value in aliases:
            return aliases[value]['name']
        def replace(match):
            key = match.group(0)
            if key in aliases:
                return aliases[key]['name']
            if key not in missing:
                missing[key] = f'Participant {len(missing) + 1}'
            return missing[key]
        return re.sub(r'PERSON_[0-9]+', replace, value)

    raw_messages = content.get('messages', [])
    primary = content.get('identity') or (identities[0] if identities else {})
    primary_name = display(primary.get('name') or (raw_messages[0]['sender'] if raw_messages else 'You'))
    primary_keys = {key for key,person in aliases.items() if person.get('identity_id')==primary.get('identity_id')}
    if not primary_keys and raw_messages:
        primary_keys.add(raw_messages[0]['sender'])
    participants = []
    seen = set()
    for value in [*(person['name'] for person in identities), *(message['sender'] for message in raw_messages)]:
        name = display(value)
        if name in seen:
            continue
        seen.add(name)
        person = aliases.get(value, {})
        handle = person.get('handle') or person.get('username') or re.sub(r'[^a-z0-9_]+', '_', name.lower()).strip('_') or 'participant'
        participants.append(dict(name=name, handle='@' + handle.lstrip('@'), initial=name[:1].upper()))
    channel = next((field['value'] for field in content.get('fields', []) if field['label'].lower() == 'channel'), '')
    translations = translation_map(content)
    workspace = display(next((field['value'] for field in content.get('fields', [])
                              if field['label'].casefold() in {'workspace', 'team'}), translations.get('Quiet Waves','Alder Circle')))
    others = [person['name'] for person in participants if person['name'] != primary_name]
    chat_title = content.get('chat_title', '')
    unknown_number_message = platform == 'imessage' and len(raw_messages) == 1 and bool(re.fullmatch(r'\+?1?\s*\(?\d{3}\)?[\s.-]*\d{3}[\s.-]*\d{4}', chat_title))
    generic_titles = {'Group chat', translations.get('Group chat', '')}
    header = display(channel or (chat_title if chat_title not in generic_titles else '')
                     or ', '.join(others) or chat_title or primary_name)
    messages = []
    for index, message in enumerate(raw_messages, 1):
        timestamp = message.get('timestamp', '')
        time = format_time(timestamp, time_context, 'clock') if time_context and timestamp else timestamp.replace('T', ' ', 1) if re.match(r'^\d{4}-\d{2}-\d{2}T', timestamp) else timestamp
        person=aliases.get(message['sender'],{})
        canonical=person.get('handle','') if platform!='imessage' else ''
        handle='@'+canonical if canonical else '' if platform=='imessage' and person.get('handle_recipe_version') else message.get('handle','')
        messages.append(dict(message, sender=display(message['sender']), timestamp=timestamp, time=time,
                             datetime_label=format_time(timestamp, time_context, 'datetime') if time_context and timestamp else timestamp,
                             identity_id=person.get('identity_id','') if person.get('handle_recipe_version') else '',canonical_handle=canonical,handle=handle,
                             outgoing=message['sender'] in primary_keys and not unknown_number_message,
                             message_id=message.get('message_id') or f'message_{index}'))
    preview = messages[-1]['text'] if messages else 'Open conversation'
    if len(preview) > 72:
        preview = preview[:69] + '…'
    timestamp = messages[-1]['timestamp'] if messages else ''
    if time_context:
        latest = validate_timestamp(timestamp or time_context['captured_at'], time_context['time_zone'])
        selected_time = format_time(latest.isoformat(), time_context, 'chat_list')
    else:
        try:
            latest = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
            selected_time = latest.strftime('%H:%M')
        except ValueError:
            latest = datetime(2026, 1, 1, 12)
            selected_time = timestamp if re.fullmatch(r'\d{1,2}:\d{2}', timestamp) else ''
    def earlier(minutes):
        value = latest - timedelta(minutes=minutes)
        return format_time(value.isoformat(), time_context, 'chat_list') if time_context else value.strftime('%H:%M') if value.date() == latest.date() else 'Yesterday'
    adjacent = [dict(name=header, preview=preview, time=selected_time, selected=True, unread=0)]
    candidates = [] if language_code(language) != 'en' else [dict(name='Alder Circle', preview='The update is ready.', time=earlier(15), selected=False, unread=2),
                  dict(name='North Desk', preview='I can check this afternoon.', time=earlier(60), selected=False, unread=0),
                  dict(name='Juniper Notes', preview='Thanks, see you then.', time=earlier(1440), selected=False, unread=1)]
    activity_enabled='adjacent_conversations' in content.get('activity_plan',{}).get('targets',{})
    if activity_enabled:
        candidates=[dict(row,selected=False,time=format_time(row['timestamp'],time_context,'chat_list') if time_context else datetime.fromisoformat(row['timestamp'].replace('Z','+00:00')).strftime('%H:%M')) for row in content.get('conversations') or []]
        adjacent.extend(candidates)
    else:
        adjacent.extend(row for row in candidates if row['name'].casefold() != header.lstrip('#').strip().casefold())
    return dict(header=header, subtitle=ui_text(f'{len(participants)} participants' if len(participants) > 2 else 'Conversation',language,translations),
                messages=messages, adjacent=adjacent, activity_enabled=activity_enabled, server=workspace, workspace=workspace, folders=['All chats', 'Personal', 'Work'],
                identity_name=primary_name, participants=participants, is_channel=bool(channel), platform=platform)
