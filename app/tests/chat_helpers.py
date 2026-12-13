def chat_content():
    people = [
        {'identity_id': 'PERSON_000001', 'name': 'Luma Vey', 'username': 'luma.vey', 'email': 'luma.vey@example.com'},
        {'identity_id': 'PERSON_000002', 'name': 'Eren Solm', 'username': 'eren.solm', 'email': 'eren.solm@example.org'},
    ]
    texts = ['Can we compare the shelf list at six?', 'Yes, the reading room is free then.',
             'I will bring the blue index cards.', 'Great. I have the updated catalogue notes.',
             'We can start with the north alcove.', 'Agreed. See you by the front desk.']
    return {'title': 'Reading room plans', 'paragraphs': ['The evening session covers the latest shelf updates.'],
            'fields': [{'label': 'Meeting place', 'value': 'North reading alcove'}],
            'identity': people[0], 'identities': people,
            'messages': [{'message_id': f'message_{index + 1}', 'sender': people[index % 2]['identity_id'],
                          'text': text, 'timestamp': f'2026-11-25T18:{index:02d}:00'} for index, text in enumerate(texts)]}
