from datetime import datetime,timedelta

from synthdoc.contracts import Content
from test_message_counts import people


def assistant_content(count=8,longer=False):
    identities=people()
    identities[0]['name']='You';identities[1]['name']='Orin'
    topics='amber birch cedar fern iris juniper maple oak pine willow elm violet'.split()
    messages=[]
    for index in range(count):
        topic=topics[index//2%len(topics)]
        text=(f'How should I sort the {topic} folders on the reading room desk?' if index%2==0 else
              f'Group the {topic} folders by topic first, then arrange each group alphabetically so later searches remain predictable.')
        if longer and index%2:
            text+=' Keep a short index beside the cabinet so another reader can return each folder to the same place.'
        messages.append(dict(sender=identities[index%2]['identity_id'],text=text,message_id=f'm{index+1}',timestamp=(datetime(2026,11,25,18)+timedelta(minutes=index)).isoformat()))
    content=Content.model_validate(dict(title='Organizing the reading room',messages=messages,presentation_policy_version=2,
                                        display_names=[dict(identity_id=person['identity_id'],name=person['name']) for person in identities])).model_dump()
    return dict(content,identity=identities[0],identities=identities,chat_title='Orin')
