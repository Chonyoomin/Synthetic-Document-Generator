import re

import pytest

from chat_helpers import chat_content
from social_helpers import desktop_social_content
from webpage_helpers import webpage_content
from synthdoc.phone_profiles import phone_device
from synthdoc.phone_rendering import phone_html
from synthdoc.rendering import TemplateRegistry
from synthdoc.social_presentation import social_presentation


HANDLES = ('papercomet', 'mossbound', 'luma_afterlight', 'bluebranch')


def versioned(people):
    for person, handle in zip(people, HANDLES):
        person.update(handle=handle, handle_recipe_version=1, handle_family='explicit', handle_seed='explicit')


@pytest.mark.parametrize('platform', ('reddit', 'instagram', 'x', 'youtube_comments', 'livestream_chat'))
def test_desktop_social_video_uses_four_canonical_accounts_and_parent(platform):
    source = desktop_social_content(platform)
    source['identities'].extend([
        dict(identity_id='PERSON_000003', name='Neri Voss', username='neri_voss'),
        dict(identity_id='PERSON_000004', name='Tavi Orrel', username='tavi_orrel'),
    ])
    versioned(source['identities'])
    source['social']['handle'] = HANDLES[0]
    source['messages'].extend([
        dict(message_id='fifth', parent_id='first', sender='PERSON_000003', text='The side room has space.', timestamp='2026-11-25T18:05:00'),
        dict(message_id='sixth', parent_id='fifth', sender='PERSON_000004', text='I can bring the cards there.', timestamp='2026-11-25T18:06:00'),
    ])
    category = 'video_platform' if platform in {'youtube_comments', 'livestream_chat'} else 'social_media'
    html, _, _ = TemplateRegistry().render_html(source, category, platform, surface='desktop_web')
    for handle in HANDLES:
        label = 'u/' + handle if platform == 'reddit' else handle if platform == 'instagram' else '@' + handle
        assert label in html
    assert 'PERSON_' not in html
    assert 'contributor_' not in html.casefold()
    assert 'data-message-id="fifth"' in html
    assert 'data-parent-id="first"' in html
    if platform != 'livestream_chat':
        assert HANDLES[0] in html


@pytest.mark.parametrize('view', ('article', 'landing_page', 'forum_thread', 'support_page'))
def test_desktop_webpage_author_discussion_and_reply_use_canonical_handles(view):
    source = webpage_content()
    versioned(source['identities'])
    html, _, _ = TemplateRegistry().render_html(source, 'webpage', view, surface='desktop_web')
    assert 'data-required="author-handle">@papercomet' in html
    assert 'data-required="message-handle-1">@papercomet' in html
    assert 'data-required="message-handle-2">@mossbound' in html
    assert 'Reply to @papercomet' in html
    assert 'PERSON_' not in html


@pytest.mark.parametrize('category,platform', (('forum', ''), ('video_platform', 'youtube_comments')))
def test_phone_forum_and_video_show_saved_post_and_comment_handles(category, platform):
    source = desktop_social_content('youtube_comments')
    versioned(source['identities'])
    source['social']['handle'] = HANDLES[0]
    html, _, _, _ = phone_html(source, category, platform, phone_device(), 'light', 'en')
    assert 'data-required="post-handle"' in html
    assert '@papercomet' in html
    assert '@mossbound' in html
    normalized = social_presentation(source, 'reddit' if category == 'forum' else platform)
    assert normalized['identity_id'] == 'PERSON_000001'
    assert normalized['messages'][1]['identity_id'] == 'PERSON_000002'


def test_desktop_web_chat_shows_handles_without_replacing_display_names():
    source = chat_content()
    versioned(source['identities'])
    source['identity'] = source['identities'][0]
    html, _, _ = TemplateRegistry().render_html(source, 'messaging', 'discord', surface='desktop_web')
    assert 'data-required="message-handle-1">@papercomet' in html
    assert 'data-required="message-handle-2">@mossbound' in html
    assert re.search(r'data-required="message-sender-1">Luma Vey', html)
    native, _, _ = TemplateRegistry().render_html(source, 'messaging', 'imessage', surface='desktop_app')
    assert 'data-required="message-handle-' not in native
    assert 'Luma Vey' in native


def test_imessage_phone_omits_internal_handles_and_empty_pinned_note():
    source = chat_content()
    versioned(source['identities'])
    source['paragraphs'] = []
    source['fields'] = []
    html, _, _, _ = phone_html(source, 'messaging', 'imessage', phone_device(), 'light', 'en')
    assert 'class="phone-topic"' not in html
    assert 'data-required="message-handle-' not in html
    assert 'Luma Vey' in html
    assert source['messages'][0]['text'] in html


def test_legacy_webpage_discussion_has_no_added_handle_labels():
    html, _, _ = TemplateRegistry().render_html(webpage_content(), 'webpage', 'forum_thread', surface='desktop_web')
    assert 'data-required="author-handle"' not in html
    assert 'data-required="message-handle-' not in html


@pytest.mark.parametrize('category,platform', (('blog', 'comment'), ('forum', 'thread')))
def test_generic_blog_and_forum_comments_use_saved_handles_only_for_new_identities(category, platform):
    source = desktop_social_content('reddit')
    versioned(source['identities'])
    source['social']['handle'] = HANDLES[0]
    html, _, _ = TemplateRegistry().render_html(source, category, platform)
    assert '@papercomet' in html
    assert '@mossbound' in html
    assert 'Reply to @papercomet' in html
    legacy = desktop_social_content('reddit')
    old, _, _ = TemplateRegistry().render_html(legacy, category, platform)
    assert '<div class="sender">PERSON_000001</div>' in old
