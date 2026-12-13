from synthdoc.contracts import Content


def desktop_social_content(platform='reddit'):
    content = Content.model_validate({
        'title': 'Evening archive plans',
        'paragraphs': ['The reading circle will compare the new catalogue notes after six.'],
        'fields': [{'label': 'Meeting place', 'value': 'North reading alcove'},
                   {'label': 'Channel', 'value': 'West study wing'}],
        'social': {'context': 'Atrium pages', 'author': 'PERSON_000001', 'handle': 'luma_vey',
                   'timestamp': '2026-11-25T18:00:00', 'likes': 31, 'comments': 4, 'shares': 2,
                   'views': 240, 'chat_mode': 'Live chat'},
        'messages': [
            {'message_id': 'first', 'sender': 'PERSON_000001', 'text': 'I will bring the blue index cards.',
             'timestamp': '2026-11-25T18:01:00', 'likes': 7},
            {'message_id': 'second', 'sender': 'PERSON_000002', 'text': 'The reading table is ready.',
             'timestamp': '2026-11-25T18:02:00', 'likes': 3},
            {'message_id': 'third', 'parent_id': '' if platform == 'livestream_chat' else 'first',
             'sender': 'PERSON_000002', 'text': 'Those cards will help with the shelf list.',
             'timestamp': '2026-11-25T18:03:00', 'likes': 2},
            {'message_id': 'fourth', 'parent_id': '' if platform == 'livestream_chat' else 'third',
             'sender': 'PERSON_000001', 'text': 'I have enough for everyone at the table.',
             'timestamp': '2026-11-25T18:04:00', 'likes': 1},
        ],
    }).model_dump()
    content['identities'] = [dict(identity_id='PERSON_000001', name='Luma Vey', username='luma_vey'),
                             dict(identity_id='PERSON_000002', name='Eren Solm', username='eren_solm')]
    return content
