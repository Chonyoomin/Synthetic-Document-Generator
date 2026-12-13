from synthdoc.contracts import Content


def webpage_content():
    content = Content.model_validate({
        'title': 'Evening archive plans',
        'paragraphs': ['The reading circle will compare the new catalogue notes after six.'],
        'fields': [{'label': 'Meeting place', 'value': 'North reading alcove'}],
        'webpage': {
            'site_name': 'Atrium Notes', 'host': 'notes.atrium.example',
            'navigation': ['Home', 'Journal', 'Help'], 'section': 'Community',
            'author': 'PERSON_000001', 'published_at': '2026-11-25T18:00:00',
            'sections': [{'heading': 'Evening schedule', 'paragraphs': ['Bring the blue cards for the first discussion.']}],
            'cards': [{'title': 'Prepare', 'text': 'Set aside a notebook for the session.'},
                      {'title': 'Afterward', 'text': 'Return the index cards to the front desk.'}],
        },
        'messages': [
            {'message_id': 'first', 'sender': 'PERSON_000001', 'text': 'The reading table is ready.',
             'timestamp': '2026-11-25T18:01:00'},
            {'message_id': 'second', 'parent_id': 'first', 'sender': 'PERSON_000002',
             'text': 'I will bring the catalogue notes.', 'timestamp': '2026-11-25T18:02:00'},
        ],
    }).model_dump()
    content['identities'] = [dict(identity_id='PERSON_000001', name='Luma Vey', username='luma_vey'),
                             dict(identity_id='PERSON_000002', name='Eren Solm', username='eren_solm')]
    return content
