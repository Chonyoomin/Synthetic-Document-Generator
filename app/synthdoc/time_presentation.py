import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


LOCALES = {'en': 'en_US', 'en_US': 'en_US', 'fr': 'fr_FR', 'fr_FR': 'fr_FR',
           'es': 'es_ES', 'es_ES': 'es_ES', 'ko': 'ko_KR', 'ko_KR': 'ko_KR'}
MONTHS = {
    'en_US': ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'),
    'fr_FR': ('janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'),
    'es_ES': ('ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'),
    'ko_KR': ('1월', '2월', '3월', '4월', '5월', '6월', '7월', '8월', '9월', '10월', '11월', '12월'),
}
JUST_NOW = {'en_US': 'Just now', 'fr_FR': 'À l’instant', 'es_ES': 'Ahora mismo', 'ko_KR': '방금'}
YESTERDAY = {'en_US': 'Yesterday', 'fr_FR': 'Hier', 'es_ES': 'Ayer', 'ko_KR': '어제'}
ISO_INSTANT = re.compile(r'^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?$')


def _zone(time_zone):
    if not isinstance(time_zone, str) or not time_zone:
        raise ValueError('An IANA time zone is required')
    try:
        return ZoneInfo(time_zone)
    except (ZoneInfoNotFoundError, ValueError, TypeError) as error:
        raise ValueError('Unsupported IANA time zone') from error


def _locale(locale):
    if not isinstance(locale, str) or not re.fullmatch(r'[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*', locale):
        raise ValueError('Invalid output locale')
    known=LOCALES.get(locale.replace('-', '_'))
    if known:
        return known
    if '_' in locale:
        raise ValueError('Supported locales are en_US, ko_KR, fr_FR and es_ES')
    return locale


def validate_timestamp(value: str, time_zone: str) -> datetime:
    zone = _zone(time_zone)
    if not isinstance(value, str) or not ISO_INSTANT.fullmatch(value):
        raise ValueError('Timestamp must be a full ISO 8601 date and time')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError as error:
        raise ValueError('Timestamp is not a valid ISO 8601 instant') from error
    if parsed.tzinfo is not None:
        return parsed
    first = parsed.replace(tzinfo=zone, fold=0)
    second = parsed.replace(tzinfo=zone, fold=1)
    first_roundtrip = first.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)
    second_roundtrip = second.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)
    if first_roundtrip != parsed and second_roundtrip != parsed:
        raise ValueError('Local timestamp does not exist in the selected time zone')
    if first.utcoffset() != second.utcoffset() and first_roundtrip == parsed and second_roundtrip == parsed:
        raise ValueError('Ambiguous local timestamp requires an explicit UTC offset')
    return first if first_roundtrip == parsed else second


def make_time_context(locale: str, time_zone: str, captured_at: str) -> dict:
    selected_locale = _locale(locale)
    zone = _zone(time_zone)
    capture = validate_timestamp(captured_at, time_zone).astimezone(zone)
    return dict(version=1, locale=selected_locale, time_zone=time_zone,
                captured_at=capture.isoformat())


def _clock(moment, locale):
    if locale == 'en_US':
        hour = moment.hour % 12 or 12
        return f'{hour}:{moment.minute:02d} {"AM" if moment.hour < 12 else "PM"}'
    return f'{moment.hour:02d}:{moment.minute:02d}'


def _date(moment, locale):
    if locale not in MONTHS:
        return f'{moment.year:04d}/{moment.month:02d}/{moment.day:02d}'
    if locale == 'ko_KR':
        return f'{moment.year}년 {moment.month}월 {moment.day}일'
    month = MONTHS[locale][moment.month - 1]
    if locale == 'en_US':
        return f'{month} {moment.day}, {moment.year}'
    return f'{moment.day} {month} {moment.year}'


def _relative(moment, capture, locale):
    seconds = (capture.astimezone(timezone.utc) - moment.astimezone(timezone.utc)).total_seconds()
    if seconds < 0:
        raise ValueError('Relative time cannot describe a future timestamp')
    if seconds < 60:
        return JUST_NOW.get(locale, _clock(moment, locale))
    if seconds < 3600:
        count = max(1, int(seconds // 60))
        unit = 'min'
    elif seconds < 86400:
        count = max(1, int(seconds // 3600))
        unit = {'en_US': 'hr', 'fr_FR': 'h', 'es_ES': 'h', 'ko_KR': '시간'}.get(locale, 'h')
    elif seconds < 604800:
        count = max(1, int(seconds // 86400))
        unit = {'en_US': 'day' if count == 1 else 'days', 'fr_FR': 'j', 'es_ES': 'día' if count == 1 else 'días', 'ko_KR': '일'}.get(locale, 'd')
    else:
        return _date(moment, locale)
    if locale == 'en_US':
        return f'{count} {unit} ago'
    if locale == 'fr_FR':
        return f'Il y a {count} {unit}'
    if locale == 'ko_KR':
        return f'{count}{unit} 전'
    if locale not in {'en_US', 'fr_FR', 'es_ES'}:
        return _date(moment, locale)
    return f'Hace {count} {unit}'


def format_time(value: str, context: dict, style: str = 'datetime') -> str:
    if not isinstance(context, dict) or context.get('version') != 1:
        raise ValueError('Timestamp presentation requires a version 1 context')
    locale = _locale(context.get('locale'))
    zone = _zone(context.get('time_zone'))
    capture = validate_timestamp(context.get('captured_at'), context['time_zone']).astimezone(zone)
    moment = validate_timestamp(value, context['time_zone']).astimezone(zone)
    if style == 'clock':
        return _clock(moment, locale)
    if style == 'date':
        return _date(moment, locale)
    if style == 'datetime':
        connector = {'en_US': ' at ', 'fr_FR': ' à ', 'es_ES': ' a las ', 'ko_KR': ' '}.get(locale, ' ')
        return _date(moment, locale) + connector + _clock(moment, locale)
    if style == 'relative':
        return _relative(moment, capture, locale)
    if style == 'chat_list':
        if moment.date() == capture.date():
            return _clock(moment, locale)
        if moment.date() == capture.date() - timedelta(days=1):
            return YESTERDAY.get(locale, _date(moment, locale))
        return _date(moment, locale)
    raise ValueError('Unsupported timestamp presentation style')


def capture_clock(context: dict) -> str:
    if not isinstance(context, dict) or 'captured_at' not in context:
        raise ValueError('Capture context is required')
    locale = _locale(context.get('locale'))
    if locale == 'en_US':
        moment = validate_timestamp(context['captured_at'], context['time_zone']).astimezone(_zone(context['time_zone']))
        return f'{moment.hour % 12 or 12}:{moment.minute:02d}'
    return format_time(context['captured_at'], context, 'clock')
