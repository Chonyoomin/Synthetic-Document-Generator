from datetime import datetime, timezone

from .time_presentation import validate_timestamp


DEFAULT_CAPTURE = '2021-04-19T12:00:00+00:00'
START = datetime(2005, 6, 28, tzinfo=timezone.utc)
POST_END = datetime(2021, 4, 20, 4, tzinfo=timezone.utc)
CAPTURE_END = datetime(2021, 5, 4, 4, tzinfo=timezone.utc)


def validate_historical_instant(value, time_zone='UTC', capture=False):
    instant = validate_timestamp(value, time_zone)
    if not START <= instant < (CAPTURE_END if capture else POST_END):
        raise ValueError('Yahoo Answers requires a historical ' + ('capture before May 4, 2021' if capture else 'post before April 20, 2021'))
    return instant


def validate_historical_content(content, context=None):
    forum = content.get('forum') or {}
    if forum.get('platform') != 'yahoo_answers':
        return
    context = context or content.get('time_presentation')
    zone = context['time_zone'] if context else 'UTC'
    values = [forum['published_at'], *[message['timestamp'] for message in content.get('messages', [])]]
    instants = [validate_historical_instant(value, zone) for value in values]
    previous = {'': instants[0]}
    for message, instant in zip(content.get('messages', []), instants[1:]):
        if instant < previous.get(message.get('parent_id') or '', instants[0]):
            raise ValueError('A Yahoo Answers reply cannot precede its question or parent answer')
        previous[message['message_id']] = instant
    if context:
        capture = validate_historical_instant(context['captured_at'], zone, capture=True)
        if any(value > capture for value in instants):
            raise ValueError('A historical Yahoo Answers post occurs after its capture')
