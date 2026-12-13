import re
from datetime import datetime

from .contracts import EmailContent
from .time_presentation import format_time


def email_presentation(content, time_context=None):
    if not content.get('email'):
        raise ValueError('Email content requires a typed email envelope')
    if not content.get('paragraphs') or len(content['title']) > 240:
        raise ValueError('Email requires selected body paragraphs and a subject of at most 240 characters')
    email = EmailContent.model_validate(content['email']).model_dump()
    identities = [*content.get('identities', [])]
    if content.get('identity') and content['identity'] not in identities:
        identities.append(content['identity'])
    names = {person[key]: person['name'] for person in identities
             for key in ('identity_id', 'username', 'email') if person.get(key)}

    def party(value):
        value = dict(value)
        if re.fullmatch(r'PERSON_[0-9]+', value['name']):
            if value['name'] not in names:
                raise ValueError('Email display name references an unknown identity')
            value['name'] = names[value['name']]
        return value

    def clock(value):
        return format_time(value, time_context, 'chat_list') if time_context else datetime.fromisoformat(value.replace('Z', '+00:00')).strftime('%H:%M')

    email['sender'] = party(email['sender'])
    email['to'] = [party(value) for value in email['to']]
    email['cc'] = [party(value) for value in email['cc']]
    names.update({person['address']: person['name'] for person in [email['sender'], *email['to'], *email['cc']]})
    email['subject'] = content['title']
    email['time'] = format_time(email['sent_at'], time_context, 'datetime') if time_context else email['sent_at'].replace('T', ' ')
    email['selected'] = dict(sender=email['sender'], subject=content['title'], summary=email['summary'],
                             sent_at=email['sent_at'], time=clock(email['sent_at']), unread=False)
    email['inbox'] = [dict(row, sender=party(row['sender']), time=clock(row['sent_at'])) for row in email['inbox']]
    email['messages'] = []
    for message in content.get('messages', []):
        sender = message['sender']
        if re.fullmatch(r'PERSON_[0-9]+', sender) and sender not in names:
            raise ValueError('Email thread sender references an unknown identity')
        sender = names.get(sender, sender)
        timestamp = message.get('timestamp', '')
        email['messages'].append(dict(message, sender=sender,
                                      time=format_time(timestamp, time_context, 'datetime') if time_context and timestamp else timestamp))
    return email
