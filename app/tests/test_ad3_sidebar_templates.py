from copy import deepcopy

import pytest

from chat_helpers import chat_content
from workplace_helpers import workplace_content
from synthdoc.rendering import TemplateRegistry


ROUTES = [
    ('discord', 'desktop_app'),
    ('telegram', 'desktop_web'),
    ('whatsapp', 'desktop_web'),
    ('messenger', 'desktop_web'),
    ('imessage', 'desktop_app'),
    ('ai_chatbot', 'desktop_app'),
    ('slack', 'desktop_app'),
    ('microsoft_teams', 'desktop_app'),
]


def content_for(platform, channel=False):
    content = workplace_content(channel) if platform in {'slack', 'microsoft_teams'} else chat_content()
    content['activity_plan'] = {'targets': {'adjacent_conversations': 6}}
    content['conversations'] = [
        dict(conversation_id=f'near_{index}', name=f'Neighbor {index} & Circle',
             preview=f'The note for table {index} is ready.',
             timestamp=f'2026-11-25T17:{index:02d}:00+00:00', unread=index % 3)
        for index in range(1, 7)
    ]
    return content


@pytest.mark.parametrize('platform,surface', ROUTES)
def test_saved_neighbors_keep_every_row_and_required_leaf(platform, surface):
    content = content_for(platform)
    original = deepcopy(content)
    html, _, _ = TemplateRegistry().render_html(content, 'messaging', platform, surface=surface)
    assert content == original
    assert html.count('data-activity-kind="adjacent_conversations"') == 6
    for index in range(1, 7):
        key = f'near_{index}'
        assert f'data-activity-id="{key}"' in html
        assert f'data-required="adjacent-name-{key}"' in html
        assert f'data-required="adjacent-preview-{key}"' in html
        assert f'data-required="adjacent-time-{key}"' in html
        assert f'Neighbor {index} &amp; Circle' in html
        if index % 3:
            assert f'data-required="adjacent-unread-{key}"' in html
    assert 'data-required="selected-conversation"' in html


@pytest.mark.parametrize('platform', ['slack', 'microsoft_teams'])
def test_channel_selection_is_separate_from_saved_neighbor_rows(platform):
    html, _, _ = TemplateRegistry().render_html(content_for(platform, True), 'messaging', platform, surface='desktop_app')
    assert html.count('data-required="selected-channel"') == 1
    assert html.count('data-activity-kind="adjacent_conversations"') == 6
    assert 'data-required="selected-conversation"' not in html


@pytest.mark.parametrize('platform,surface', ROUTES)
def test_legacy_no_activity_keeps_existing_sidebar(platform, surface):
    content = workplace_content() if platform in {'slack', 'microsoft_teams'} else chat_content()
    html, _, _ = TemplateRegistry().render_html(content, 'messaging', platform, surface=surface)
    assert 'data-activity-kind="adjacent_conversations"' not in html
    if platform == 'ai_chatbot':
        assert 'Reading list ideas' in html and 'Planning the week' in html
