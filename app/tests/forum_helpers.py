from copy import deepcopy
from datetime import datetime, timedelta

from helpers import FakeBackend
from synthdoc.routing import Result


BODY = 'The reading room will open earlier on Thursday. Please leave the green folders beside the window so visitors can find the notes. We can move the small table after the morning group leaves.'
REPLIES = ['I can bring the shelf labels before the doors open. The spare envelopes are already in the cedar drawer.',
           'Thank you. I will leave enough space for the folders and check the lamp before everyone arrives.']


class ForumBackend(FakeBackend):
    def __init__(self, updates=None):
        super().__init__()
        self.updates = updates or {}

    def invoke(self, spec, effort, schema, messages, output_tokens):
        if schema.__name__ != 'Content':
            return super().invoke(spec, effort, schema, messages, output_tokens)
        import json
        payload=json.loads(messages[-1]['content'])
        self.calls.append(dict(schema='Content',payload=payload))
        people=payload['identities']
        data=dict(title=payload.get('title_override') or 'Reading room arrangements',paragraphs=[BODY],
                  messages=[dict(message_id='first',sender=people[0]['identity_id'],text=REPLIES[0],timestamp='2026-11-30T18:01:00+00:00'),
                            dict(message_id='second',parent_id='first',sender=people[-1]['identity_id'],text=REPLIES[1],timestamp='2026-11-30T18:02:00+00:00')])
        if payload['request']['visual_parameters']['surface']=='desktop_web':
            data['forum']=dict(site_name='Cedar Circle',context='Reading room',author=people[0]['identity_id'],published_at='2026-11-30T18:00:00+00:00')
        else:
            data['social']=dict(context='Cedar Circle',author=people[0]['identity_id'],timestamp='2026-11-30T18:00:00+00:00',comments=2)
        shift=timedelta(minutes=3*(payload.get('artifact_index',1)-1))
        for row in data['messages']:
            if payload.get('artifact_index',1)>1:
                row['text']=('The green folders are ready beside the window. We can leave the reading room open after the morning visit.' if row['message_id']=='first' else 'I will check the envelopes and leave a clear space beside the lamp for the next group.') if payload['artifact_index']==2 else ('The labels are now on the shelf beside the small table. The visitors found the room without any trouble.' if row['message_id']=='first' else 'That sounds good. I have put the spare notes in the drawer and switched off the lamp for tonight.')
            row['timestamp']=(datetime.fromisoformat(row['timestamp'])+shift).isoformat()
        data.update(deepcopy(self.updates))
        return Result(data,self.usage)


def forum_request(**updates):
    values=dict(category='forum',prompt='Create a forum post about the reading room.',participants=dict(minimum=2,maximum=2),
                target_words=sum(len(text.split()) for text in [BODY,*REPLIES]),captured_at='2026-11-30T18:10:00+00:00',
                speaker_profiles={role:dict(punctuation_style='polished',capitalization_style='standard') for role in ['author','speaker_2']})
    values['activity_counts']=dict(thread_entries=dict(minimum=2,maximum=2),replies=dict(minimum=1,maximum=1))
    values.update(updates)
    values['prompt']+=' Show 2 thread entries, including 1 reply.'
    return values
