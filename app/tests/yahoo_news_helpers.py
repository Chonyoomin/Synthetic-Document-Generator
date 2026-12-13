import json
from copy import deepcopy

from helpers import FakeBackend
from synthdoc.routing import Result


HEADLINE='Cedar Circle opens a new reading alcove'
ARTICLE=['Cedar Circle has turned an unused corner of its community room into a quiet reading alcove. Volunteers arranged two small shelves beside the window and added a shared table for visitors.',
         'The room will open earlier on Thursday. A short directory at the entrance lists the folder topics, and green labels mark the shelves so new visitors can find their way.']
COMMENTS=['The entrance directory sounds useful. Clear labels will make the room easier to use for anyone visiting for the first time.',
          'Agreed. Keeping the same topic names on the folders and directory should help people find what they need.',
          'I hope they leave enough space around the table for visitors to move comfortably between the shelves.']
SOURCE='Alder Vale Ledger'


class YahooNewsBackend(FakeBackend):
    def __init__(self,update=None):
        super().__init__()
        self.update=update

    def invoke(self,spec,effort,schema,messages,output_tokens):
        if schema.__name__!='Content':
            return super().invoke(spec,effort,schema,messages,output_tokens)
        payload=json.loads(messages[-1]['content'])
        self.calls.append(dict(schema='Content',payload=payload))
        people=payload['identities']
        data=dict(title=payload.get('title_override') or HEADLINE,paragraphs=ARTICLE,fields=[dict(label='Opening',value='Thursday morning')],
                  forum=dict(platform='yahoo_news_comments',site_name='Yahoo News',context='Community',author=people[0]['identity_id'],published_at='2026-11-30T18:00:00+00:00',navigation=['Community spaces','Libraries'],news=dict(source_name=SOURCE,article_reactions=24)),
                  messages=[dict(message_id='comment_one',sender=people[1]['identity_id'],text=COMMENTS[0],timestamp='2026-11-30T18:01:00+00:00',likes=7),
                            dict(message_id='reply_one',parent_id='comment_one',sender=people[0]['identity_id'],text=COMMENTS[1],timestamp='2026-11-30T18:02:00+00:00',likes=3),
                            dict(message_id='comment_two',sender=people[2]['identity_id'],text=COMMENTS[2],timestamp='2026-11-30T18:03:00+00:00',likes=5)])
        if self.update:
            self.update(data)
        return Result(deepcopy(data),self.usage)


def yahoo_news_request(**updates):
    values=dict(category='forum',platform='yahoo_news_comments',prompt='Create Yahoo News comments about a reading alcove opening at Cedar Circle.',participants=dict(minimum=3,maximum=3),
                target_words=sum(len(text.split()) for text in [*ARTICLE,*COMMENTS,'Thursday morning']),captured_at='2026-11-30T18:10:00+00:00',
                speaker_profiles={role:dict(punctuation_style='polished',capitalization_style='standard') for role in ['author','speaker_2','speaker_3']})
    values['activity_counts']=dict(thread_entries=dict(minimum=3,maximum=3),replies=dict(minimum=1,maximum=1))
    values.update(updates)
    values['prompt']+=' Show 3 thread entries, including 1 reply.'
    return values
