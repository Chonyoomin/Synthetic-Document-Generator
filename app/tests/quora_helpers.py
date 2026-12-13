import json
from copy import deepcopy

from helpers import FakeBackend
from synthdoc.routing import Result


QUESTION = 'How can we make the reading-room folders easier to find?'
DETAIL = 'New volunteers often miss the folders near the window. What simple arrangement would help during the morning opening?'
ANSWER_ONE = 'Group the folders by topic and put a clear label on each shelf. Keep the frequently used folders at eye level beside the doorway.'
ANSWER_TWO = 'Place a short directory on the entrance table. Use the same topic names on the directory and folder tabs so visitors can match them quickly.'
REPLY = 'That should help. I can label the shelves before the next opening.'


class QuoraBackend(FakeBackend):
    def __init__(self, update=None):
        super().__init__()
        self.update = update

    def invoke(self, spec, effort, schema, messages, output_tokens):
        if schema.__name__ != 'Content':
            return super().invoke(spec,effort,schema,messages,output_tokens)
        payload=json.loads(messages[-1]['content'])
        self.calls.append(dict(schema='Content',payload=payload))
        people=payload['identities']
        data=dict(title=payload.get('title_override') or QUESTION,paragraphs=[DETAIL],fields=[dict(label='Opening',value='Thursday morning')],
                  forum=dict(platform='quora',site_name='Quora',context='Reading rooms',author=people[0]['identity_id'],published_at='2026-11-30T18:00:00+00:00',navigation=['Reading rooms','Community libraries'],
                             qa=dict(question_credential='Coordinates the Cedar Circle reading room',answer_credentials={'answer_one':'Organizes volunteer shelves at Cedar Circle','answer_two':'Maintains the Willow Nook reading index'},followers=14,views=238)),
                  messages=[dict(message_id='answer_one',sender=people[1]['identity_id'],text=ANSWER_ONE,timestamp='2026-11-30T18:01:00+00:00',likes=12),
                            dict(message_id='comment_one',parent_id='answer_one',sender=people[0]['identity_id'],text=REPLY,timestamp='2026-11-30T18:02:00+00:00',likes=2),
                            dict(message_id='answer_two',sender=people[2]['identity_id'],text=ANSWER_TWO,timestamp='2026-11-30T18:03:00+00:00',likes=7)])
        if self.update:
            self.update(data)
        return Result(deepcopy(data),self.usage)


def quora_request(**updates):
    values=dict(category='forum',platform='quora',prompt='Create a Quora question and answers page about arranging the reading-room folders.',participants=dict(minimum=3,maximum=3),
                target_words=sum(len(text.split()) for text in [DETAIL,ANSWER_ONE,ANSWER_TWO,REPLY,'Thursday morning']),captured_at='2026-11-30T18:10:00+00:00',
                speaker_profiles={role:dict(punctuation_style='polished',capitalization_style='standard') for role in ['author','speaker_2','speaker_3']})
    values['activity_counts']=dict(thread_entries=dict(minimum=3,maximum=3),replies=dict(minimum=1,maximum=1))
    values.update(updates)
    values['prompt']+=' Show 3 thread entries, including 1 reply.'
    return values
