def email_content():
    return {
        'title': 'Evening update',
        'paragraphs': ['Bring the blue notebooks to the reading room at six.',
                       'We will compare the shelf notes and agree on next week’s catalogue changes.'],
        'fields': [{'label': 'Meeting place', 'value': 'North reading alcove'}],
        'email': {
            'sender': {'name': 'Luma Vey', 'address': 'luma.vey@example.com'},
            'to': [{'name': 'Eren Solm', 'address': 'eren.solm@example.org'}],
            'cc': [{'name': 'Navi Orrel', 'address': 'navi.orrel@example.net'}],
            'sent_at': '2026-11-25T16:40:00',
            'mailbox': 'Inbox', 'unread_count': 2,
            'summary': 'Reading room plans and the catalogue agenda for this evening.',
            'inbox': [
                {'sender': {'name': 'Navi Orrel', 'address': 'navi.orrel@example.net'},
                 'subject': 'Index card update', 'summary': 'The new cards are ready to collect.',
                 'sent_at': '2026-11-25T15:10:00', 'unread': True},
                {'sender': {'name': 'Eren Solm', 'address': 'eren.solm@example.org'},
                 'subject': 'Room booking', 'summary': 'The north alcove is reserved for six.',
                 'sent_at': '2026-11-25T14:30:00', 'unread': True},
            ],
        },
    }
