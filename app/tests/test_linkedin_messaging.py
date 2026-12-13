import pytest

from synthdoc.contracts import CategoryRequest
from synthdoc.messaging_confirmation import select_message_count
from synthdoc.personas import is_one_sided
from synthdoc.phone_profiles import phone_device
from synthdoc.phone_rendering import phone_html


def request(**changes):
    values = {
        'prompt': 'An invented recruiter writes a LinkedIn message',
        'category': 'messaging',
        'platform': 'linkedin',
        'request_version': 2,
        'visual_parameters': {'device_profile': 'iphone_island'},
    }
    values.update(changes)
    return CategoryRequest.model_validate(values)


def test_linkedin_route_defaults_and_explicit_count():
    selected = request(participants={'minimum': 2, 'maximum': 2})
    assert selected.message_count.minimum == selected.message_count.maximum == 1
    assert selected.target_words == 220
    assert is_one_sided(selected)
    assert select_message_count(selected, one_sided=is_one_sided(selected)) == 1
    assert request(message_count={'minimum': 3, 'maximum': 3}).message_count.maximum == 3
    with pytest.raises(ValueError, match='version-2'):
        request(request_version=1, visual_parameters={})
    with pytest.raises(ValueError, match='in-scope mobile'):
        request(visual_parameters={'surface': 'desktop_web'})


def test_linkedin_phone_html_keeps_subject_sender_and_body():
    content = {
        'title': 'A role at Marrowpeak',
        'messages': [{'sender': 'Nora Vale', 'text': 'Hello Imani,\n\nCould we speak this week?',
                      'timestamp': '2026-12-10T10:45:00-08:00', 'message_id': 'm1'}],
    }
    html, _, template_id, _ = phone_html(content, 'messaging', 'linkedin', phone_device('iphone_island'), 'dark', 'en')
    assert template_id.startswith('phone-v2:messaging:linkedin:iphone_island')
    assert 'phone-linkedin-message' in html
    assert 'A role at Marrowpeak' in html
    assert 'Nora Vale' in html
    assert 'Could we speak this week?' in html
    assert 'Write a message...' in html
    assert 'theme-dark' in html
