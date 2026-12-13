from datetime import datetime

import pytest

from synthdoc.time_presentation import capture_clock, format_time, make_time_context, validate_timestamp


def test_context_preserves_capture_instant_and_local_offset():
    context = make_time_context('en-US', 'America/Los_Angeles', '2026-11-25T08:05:00Z')
    assert context == dict(version=1, locale='en_US', time_zone='America/Los_Angeles',
                           captured_at='2026-11-25T00:05:00-08:00')
    assert capture_clock(context) == '12:05'


def test_day_boundary_relative_age_and_chat_list_agree():
    context = make_time_context('en_US', 'America/Los_Angeles', '2026-11-25T00:05:00-08:00')
    prior = '2026-11-24T23:55:00-08:00'
    assert format_time(prior, context, 'relative') == '10 min ago'
    assert format_time(prior, context, 'clock') == '11:55 PM'
    assert format_time(prior, context, 'chat_list') == 'Yesterday'
    assert format_time('2026-11-25T00:00:00-08:00', context, 'chat_list') == '12:00 AM'
    assert format_time('2026-11-20T12:00:00-08:00', context, 'chat_list') == 'Nov 20, 2026'


def test_french_and_spanish_localized_offset_conversion():
    french = make_time_context('fr_FR', 'Europe/Paris', '2026-11-25T14:00:00Z')
    value = '2026-11-25T09:00:00-05:00'
    assert format_time(value, french, 'clock') == '15:00'
    assert format_time(value, french, 'date') == '25 nov. 2026'
    assert format_time(value, french, 'datetime') == '25 nov. 2026 à 15:00'
    assert format_time('2026-11-25T13:55:00Z', french, 'relative') == 'Il y a 5 min'
    spanish = make_time_context('es', 'Europe/Madrid', '2026-11-25T15:00:00+01:00')
    assert format_time(value, spanish, 'datetime') == '25 nov 2026 a las 15:00'
    assert format_time('2026-11-24T15:00:00+01:00', spanish, 'chat_list') == 'Ayer'


def test_future_relative_rejected_but_explicit_future_date_is_readable():
    context = make_time_context('en', 'UTC', '2026-11-25T12:00:00Z')
    future = '2026-11-25T12:01:00Z'
    with pytest.raises(ValueError, match='future'):
        format_time(future, context, 'relative')
    assert format_time(future, context, 'datetime') == 'Nov 25, 2026 at 12:01 PM'


def test_naive_dst_gap_and_ambiguity_require_explicit_offset():
    with pytest.raises(ValueError, match='does not exist'):
        validate_timestamp('2026-03-08T02:30:00', 'America/Los_Angeles')
    with pytest.raises(ValueError, match='Ambiguous'):
        validate_timestamp('2026-11-01T01:30:00', 'America/Los_Angeles')
    selected = validate_timestamp('2026-11-01T01:30:00-07:00', 'America/Los_Angeles')
    assert selected.utcoffset().total_seconds() == -7 * 3600
    assert isinstance(selected, datetime)


@pytest.mark.parametrize('value', ['', '2026-11-25', '2026-11-25T25:00:00',
                                   '2026-11-25T12:00:00+25:00', 'next Friday'])
def test_invalid_timestamp_does_not_leak_as_visible_text(value):
    with pytest.raises(ValueError):
        validate_timestamp(value, 'UTC')


def test_unsupported_locale_zone_and_style_fail_clearly():
    with pytest.raises(ValueError, match='Supported locales'):
        make_time_context('xx_XX', 'UTC', '2026-11-25T12:00:00Z')
    with pytest.raises(ValueError, match='IANA'):
        make_time_context('en_US', 'Mars/Olympus', '2026-11-25T12:00:00Z')
    context = make_time_context('en_US', 'UTC', '2026-11-25T12:00:00Z')
    with pytest.raises(ValueError, match='style'):
        format_time('2026-11-25T12:00:00Z', context, 'unknown')
