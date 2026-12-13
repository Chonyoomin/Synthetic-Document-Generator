import re

import pytest

from synthdoc.addressing import context_address
from synthdoc.chat_presentation import chat_presentation
from synthdoc.email_presentation import email_presentation
from synthdoc.phone_profiles import phone_device
from synthdoc.phone_rendering import phone_html
from synthdoc.rendering import TemplateRegistry
from synthdoc.social_presentation import social_presentation
from synthdoc.time_presentation import make_time_context
from synthdoc.web_addresses import webpage_address_v2
from synthdoc.webpage_presentation import webpage_presentation
from tests.chat_helpers import chat_content
from tests.email_helpers import email_content
from tests.social_helpers import desktop_social_content
from tests.webpage_helpers import webpage_content
from test_record_formats import record_content


def context(locale='en_US', zone='America/Los_Angeles'):
    return make_time_context(locale, zone, '2026-11-25T18:10:00-08:00')


def ready(content, category, platform, surface='desktop_web', locale='en_US', zone='America/Los_Angeles'):
    content = dict(content, presentation_policy_version=2, time_presentation=context(locale, zone))
    if surface == 'desktop_web':
        content['web_address'] = context_address(content, category, platform, 2)
    return content


def assert_no_raw_iso(html):
    assert not re.search(r'\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}', html)


def test_social_presentation_changes_only_with_time_context():
    source = desktop_social_content('reddit')
    old = social_presentation(source, 'reddit')
    new = social_presentation(source, 'reddit', context())
    assert old['messages'][0]['time'] == '18:01'
    assert new['messages'][0]['time'] == '9 min ago'
    assert new['messages'][0]['datetime_label'] == 'Nov 25, 2026 at 6:01 PM'
    assert new['messages'][0]['timestamp'] == source['messages'][0]['timestamp']


def test_missing_social_time_uses_localized_capture_label_without_source_mutation():
    source = {'title': 'Reading circle', 'social': {'author': 'Luma Vey'}, 'messages': []}
    presented = social_presentation(source, 'reddit', context('fr_FR', 'Europe/Paris'))
    assert presented['time'] == 'À l’instant'
    assert presented['timestamp'] == ''


def test_chat_list_uses_local_day_boundary():
    source = chat_content()
    source['messages'][-1]['timestamp'] = '2026-11-25T18:05:00-08:00'
    new = chat_presentation(source, 'discord', context('fr_FR', 'Europe/Paris'))
    assert new['messages'][-1]['time'] == '03:05'
    assert new['adjacent'][0]['time'] == '03:05'
    assert new['adjacent'][-1]['time'] == 'Hier'


def test_email_and_webpage_localize_readable_times():
    email = email_presentation(email_content(), context())
    webpage = webpage_presentation(webpage_content(), context())
    assert email['time'] == 'Nov 25, 2026 at 4:40 PM'
    assert email['selected']['time'] == '4:40 PM'
    assert webpage['published_time'] == 'Nov 25, 2026 at 6:00 PM'
    assert webpage['messages'][0]['time'] == '9 min ago'
    assert webpage['messages'][0]['timestamp'] == '2026-11-25T18:01:00'


@pytest.mark.parametrize('category,platform,fixture', [
    ('social_media', 'reddit', lambda: desktop_social_content('reddit')),
    ('social_media', 'instagram', lambda: desktop_social_content('instagram')),
    ('social_media', 'x', lambda: desktop_social_content('x')),
    ('video_platform', 'youtube_comments', lambda: desktop_social_content('youtube_comments')),
    ('video_platform', 'livestream_chat', lambda: desktop_social_content('livestream_chat')),
    ('messaging', 'discord', chat_content),
])
def test_desktop_new_times_are_readable(category, platform, fixture):
    html, _, _ = TemplateRegistry().render_html(ready(fixture(), category, platform), category, platform, surface='desktop_web')
    assert_no_raw_iso(html)
    assert 'Nov 25, 2026' in html or 'min ago' in html or '6:05 PM' in html


def test_v1_desktop_time_remains_original():
    html, _, _ = TemplateRegistry().render_html(desktop_social_content('reddit'), 'social_media', 'reddit', surface='desktop_web')
    assert '2026-11-25T18:01:00' in html


def test_new_webpage_dates_are_localized_without_iso_attributes():
    source = webpage_content()
    address = webpage_address_v2(source['webpage']['site_name'], source['title'], 'forum_thread')
    source['webpage'].update(host=address['host'], path=address['path'], url_derivation_version=2)
    source.update(web_address=address, presentation_policy_version=2, time_presentation=context())
    html, _, _ = TemplateRegistry().render_html(source, 'webpage', 'forum_thread', surface='desktop_web')
    assert_no_raw_iso(html)
    assert 'Nov 25, 2026 at 6:00 PM' in html
    assert '9 min ago' in html


def test_new_email_inbox_and_detail_times_are_localized():
    source = email_content()
    for party in [source['email']['sender'], *source['email']['to'], *source['email']['cc'],
                  *(row['sender'] for row in source['email']['inbox'])]:
        party['address'] = re.sub(r'example\.(?:com|org|net)$', 'aldercircle.org', party['address'])
    source = ready(source, 'email', 'gmail')
    html, _, _ = TemplateRegistry().render_html(source, 'email', 'gmail', surface='desktop_web')
    assert_no_raw_iso(html)
    assert 'Nov 25, 2026 at 4:40 PM' in html
    assert '4:40 PM' in html


def test_new_phone_uses_capture_clock_and_readable_message_times():
    source = dict(chat_content(), presentation_policy_version=2, time_presentation=context())
    html, moment, _, _ = phone_html(source, 'messaging', 'imessage', phone_device('iphone_island'), 'light', 'en')
    assert_no_raw_iso(html)
    assert moment == '2026-11-25T18:10:00-08:00'
    assert '6:10' in html
    assert '6:05 PM' in html


def test_new_record_dates_and_custody_times_are_readable():
    source = record_content('evidence_log', 'PERSON_000001')
    source.update(presentation_policy_version=2,
                  time_presentation=make_time_context('en_US', 'America/Los_Angeles', '2026-08-15T18:00:00-07:00'))
    html, _, _ = TemplateRegistry().render_html(source, 'investigation', 'evidence_log')
    assert_no_raw_iso(html)
    assert 'Aug 14, 2026' in html
    assert '2:30 AM' in html
