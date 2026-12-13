from datetime import datetime, timedelta

from test_message_counts import CountBackend


CHAT_TEXTS = [
    'The reading room is ready for our afternoon gathering.',
    'I left the green folders beside the front desk.',
    'Thanks, I will bring the new shelf labels along.',
    'Please keep the small table free near the window.',
    'The blue basket now holds all the returned cards.',
    'I found the missing ribbon inside the cedar drawer.',
    'We can sort those papers after the visitors leave.',
    'That works for me. The courtyard should be quiet.',
    'Would you leave the side door open for us?',
    'Yes, the latch will stay loose until we arrive.',
    'I have packed the pencils and the spare envelopes.',
    'The little wooden box belongs on the upper shelf.',
    'I will carry it upstairs with the linen covers.',
    'Could we move the reading chairs closer together today?',
    'Certainly. There is plenty of space beside the lamp.',
    'The afternoon light should reach both tables quite well.',
    'I wrote a short welcome note for the entrance.',
    'Please place it next to the bowl of bookmarks.',
    'Everything else can wait until the room is empty.',
    'I will check the windows before we leave tonight.',
    'Thank you. I look forward to seeing everyone there.',
]


def message_text(index, oversized=False):
    if oversized:
        return ' '.join(CHAT_TEXTS[index % len(CHAT_TEXTS)] for index in range(48))
    return CHAT_TEXTS[index % len(CHAT_TEXTS)]


class NativeChatBackend(CountBackend):
    def __init__(self, oversized=False):
        super().__init__()
        self.oversized = oversized

    def invoke(self, spec, effort, schema, messages, output_tokens):
        result = super().invoke(spec, effort, schema, messages, output_tokens)
        if schema.__name__ == 'Content':
            result.data['title'] = 'Reading room arrangements'
            for index, message in enumerate(result.data['messages']):
                message.update(message_id=f'chat_{index + 1}', text=message_text(index, self.oversized),
                               timestamp=(datetime(2026, 11, 30, 18) + timedelta(minutes=index)).isoformat() + '+00:00')
        return result


def phone_values(count=8, profile='iphone_island', theme='light', oversized=False, default=False, **changes):
    values = dict(request_version=2, category='messaging', platform='imessage' if profile.startswith('iphone') else 'whatsapp',
                  prompt='Reading room chat', output_formats=['png'],
                  speaker_profiles={role: dict(punctuation_style='polished', capitalization_style='standard') for role in ('sender', 'responder_1')},
                  target_words=sum(len(message_text(index, oversized).split()) for index in range(count)),
                  captured_at='2026-11-30T18:50:00+00:00',
                  visual_parameters=dict(device_profile=profile, theme=theme))
    if not default:
        values['message_count'] = dict(minimum=count, maximum=count)
    values.update(changes)
    return values
