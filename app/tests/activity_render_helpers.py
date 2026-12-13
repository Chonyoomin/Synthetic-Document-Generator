from datetime import datetime,timedelta

from activity_helpers import fill_activity
from test_activity_content import email_content,people_for,thread_content
from synthdoc.activity import plan_activity
from synthdoc.addressing import materialize_web_address
from synthdoc.contracts import Request
from synthdoc.temporal_context import prepare_time_content


ROUTES=[('email','gmail','desktop_web'),('email','hotmail','desktop_web'),('email','yahoo_mail','desktop_web'),('email','apple_mail','desktop_app'),('messaging','discord','desktop_app'),('messaging','slack','desktop_app'),('messaging','microsoft_teams','desktop_app'),('messaging','ai_chatbot','desktop_app'),('social_media','reddit','desktop_web'),('social_media','instagram','desktop_web'),('social_media','x','desktop_web'),('forum','generic_forum','desktop_web'),('forum','quora','desktop_web'),('forum','yahoo_answers','desktop_web'),('forum','yahoo_news_comments','desktop_web'),('video_platform','youtube_comments','desktop_web'),('video_platform','livestream_chat','desktop_web')]


def render_fixture(category,platform,surface='desktop_web',width=1440,height=900,theme='light',count=None):
    options=dict(category=category,platform=platform,prompt='Create a reading room discussion.',visual_parameters=dict(surface=surface,theme=theme,**(dict(width=width,height=height) if surface!='mobile' else {})),presentation_policy_version=2)
    if surface=='mobile':options['request_version']=2
    if category=='messaging':options.update(message_count=dict(minimum=8,maximum=8),speaker_profiles={})
    if count is not None:
        key='inbox_rows' if category=='email' else 'adjacent_conversations' if category=='messaging' else 'thread_entries'
        options['activity_counts']={key:dict(minimum=count,maximum=count)}
        if key=='thread_entries' and platform!='livestream_chat':options['activity_counts']['replies']=dict(minimum=2,maximum=2)
    request=Request.model_validate(options)
    target=8 if platform=='livestream_chat' else 5
    for seed in range(200):
        plan=plan_activity(request,'JOB_ACTIVITY_VISUAL',1,seed,selected_messages=8 if category=='messaging' else None)
        if count is not None or next(iter(plan['targets'].values()))==target and plan['targets'].get('replies',2)==2:break
    else:raise ValueError('No compact default plan found')
    people=people_for(request)
    if category=='messaging':
        people=people[:2]
        if platform=='ai_chatbot':people=[dict(people[0],name='You'),dict(people[1],name='Assistant')]
        messages=[dict(message_id=f'msg_{i+1}',sender=people[i%2]['identity_id'],text=['Can we organize the shelves by subject?','Yes, put the larger guides on the bottom shelf.','Where should the index cards go?','Keep them beside the catalog for easy access.','I will leave space for the new folders.','That should help visitors find the right section.','Could we check the labels before opening?','I can review them with you this afternoon.'][i],timestamp=f'2026-11-25T09:{31+i:02d}:00') for i in range(8)]
        data=fill_activity(dict(title='Reading room plans',messages=messages),{'activity_plan':plan})
        if platform=='ai_chatbot':data['display_names']=[dict(identity_id=p['identity_id'],name=p['name']) for p in people]
    elif category=='email':data=email_content(plan).model_dump()
    else:
        data=thread_content(request,plan,people).model_dump()
        data['title']='Preparing the reading room' if platform=='yahoo_news_comments' else 'How should we prepare the reading room?'
    data=materialize_web_address(data,request,people,None,True)
    data['presentation_policy_version']=2
    data=prepare_time_content(data,locale='en_US',time_zone='UTC',captured_at='2018-11-25T10:00:00+00:00' if platform=='yahoo_answers' else '2026-11-25T10:00:00+00:00')
    data.update(identities=people,identity=people[0],activity_plan=plan)
    if category=='messaging':data['chat_title']=people[1]['name']
    return request,data
