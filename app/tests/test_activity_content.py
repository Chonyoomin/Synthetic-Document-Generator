import copy
import json
from datetime import datetime,timedelta
from pathlib import Path

import pytest

from activity_helpers import TOPICS,PREVIEWS,fill_activity
from helpers import FakeBackend
from synthdoc.activity import plan_activity
from synthdoc.activity_content import activity_findings
from synthdoc.config import Settings
from synthdoc.contracts import Content,Request
from synthdoc.fixtures import generate_identity
from synthdoc.online_handles import assign_online_handles
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.routing import Result
from test_contracts import settings_data
from test_m1_message_counts import route_renderer


def request_for(category='social_media',platform='reddit',**updates):
    return Request(category=category,platform=platform,prompt='Create an invented reading room discussion.',target_words=65,visual_parameters={'surface':'desktop_app' if platform in {'ai_chatbot','imessage','slack','microsoft_teams'} else 'desktop_web'},**updates)


def people_for(request):
    people=[generate_identity(i,seed=0,job_id='JOB_ACTIVITY').model_dump() for i in range(1,4)]
    return assign_online_handles(people,request,0,'JOB_ACTIVITY')


def thread_content(request,plan,people):
    count=plan['targets']['thread_entries'];replies=plan['targets'].get('replies',0)
    historical=request.platform=='yahoo_answers'
    base=datetime(2018 if historical else 2026,11,25,9,30)
    messages=[dict(message_id='entry_'+chr(97+i),sender=people[i%len(people)]['identity_id'],handle=people[i%len(people)]['handle'],text=PREVIEWS[i],timestamp=(base+timedelta(minutes=i+1)).isoformat(),parent_id='entry_a' if i>=count-replies else '',likes=i%4) for i in range(count)]
    data=dict(title='How should the reading room prepare for visitors?',paragraphs=['The room will open after the shelves are checked.'],messages=messages)
    if request.category=='forum':
        platform=request.platform;names={'generic_forum':'Atrium Circle','quora':'Quora','yahoo_answers':'Yahoo Answers','yahoo_news_comments':'Yahoo News'}
        roots=[m['message_id'] for m in messages if not m['parent_id']]
        forum=dict(platform=platform,site_name=names[platform],author=people[0]['identity_id'],published_at=base.isoformat())
        if platform=='quora':forum['qa']=dict(answer_credentials={key:'Reading room coordinator' for key in roots})
        if historical:forum['yahoo_answers']=dict(best_answer_id=roots[0],answer_levels={key:3 for key in roots})
        if platform=='yahoo_news_comments':forum['news']=dict(source_name='Atrium Gazette',article_reactions=7)
        data['forum']=forum
    elif request.category=='webpage':
        data['webpage']=dict(site_name='Atrium Circle',host='atrium-circle.net',navigation=['Discussions'],author=people[0]['identity_id'],published_at=base.isoformat())
    else:data['social']=dict(context='Atrium Circle',author=people[0]['identity_id'],handle=people[0]['handle'],timestamp=base.isoformat(),comments=count,likes=8)
    return Content.model_validate(data)


def email_content(plan):
    sender=dict(name='Luma Vey',address='luma.vey@atrium-circle.net')
    recipient=dict(name='Eren Solm',address='eren.solm@atrium-circle.net')
    base=datetime(2026,11,25,9,30)
    rows=[dict(sender=dict(name=['Navi Orrel','Tessa Brin','Orlo Vale'][i%3],address=['navi.orrel','tessa.brin','orlo.vale'][i%3]+'@atrium-circle.net'),subject=TOPICS[i],summary=PREVIEWS[i],sent_at=(base-timedelta(minutes=i+1)).isoformat(),unread=bool(i%2)) for i in range(plan['targets']['inbox_rows'])]
    return Content(title='Preparing the reading room',paragraphs=['Please check the shelves before visitors arrive.'],email=dict(sender=sender,to=[recipient],sent_at=base.isoformat(),summary='Check the shelves before visitors arrive.',inbox=rows,unread_count=sum(row['unread'] for row in rows)))


@pytest.mark.parametrize('category,platform',[('social_media','reddit'),('social_media','instagram'),('social_media','x'),('video_platform','youtube_comments'),('video_platform','livestream_chat'),('forum','generic_forum'),('forum','quora'),('forum','yahoo_answers'),('forum','yahoo_news_comments'),('webpage','forum_thread')])
def test_default_threads_meet_exact_plan_with_distinct_authors_and_metadata(category,platform):
    request=request_for(category,platform);plan=plan_activity(request,'JOB_ACTIVITY',1,0);people=people_for(request)
    content=thread_content(request,plan,people)
    assert plan['targets']['thread_entries']>=5
    assert activity_findings(content,request,plan,people)==[]
    assert len({m.sender for m in content.messages})==3
    if platform=='yahoo_answers':assert all(m.timestamp.startswith('2018') for m in content.messages)


@pytest.mark.parametrize('platform',['gmail','outlook','yahoo_mail','apple_mail'])
def test_inbox_selected_body_and_unread_count_are_coherent(platform):
    surface='desktop_app' if platform=='apple_mail' else 'desktop_web'
    request=Request(category='email',platform=platform,prompt='An inbox.',visual_parameters={'surface':surface})
    plan=plan_activity(request,'JOB_ACTIVITY',1,0);content=email_content(plan)
    assert activity_findings(content,request,plan,[])==[]
    assert len(content.email.inbox)==plan['targets']['inbox_rows']


@pytest.mark.parametrize('mutation,expected',[
    (lambda d:d['messages'].pop(),'thread entries'),
    (lambda d:d['messages'][1].update(text=d['messages'][0]['text']),'filler'),
    (lambda d:d['messages'][1].update(message_id=d['messages'][0]['message_id']),'IDs'),
    (lambda d:d['messages'][1].update(parent_id='absent'),'earlier'),
    (lambda d:d['messages'][1].update(timestamp='2020-01-01T00:00:00'),'chronological'),
    (lambda d:d['messages'][1].update(handle='wronghandle'),'handle'),
    (lambda d:d['messages'][1].update(sender='Unknown Person'),'identity'),
    (lambda d:d['social'].update(comments=1),'comment total'),
    (lambda d:[row.update(likes=0) for row in d['messages']],'engagement'),
    (lambda d:[row.update(sender=d['messages'][0]['sender'],handle=d['messages'][0]['handle']) for row in d['messages']],'authors'),
])
def test_thread_failures_are_local(mutation,expected):
    request=request_for();plan=plan_activity(request,'JOB_ACTIVITY',1,0);people=people_for(request)
    data=thread_content(request,plan,people).model_dump();mutation(data)
    assert any(expected in f['evidence'] for f in activity_findings(data,request,plan,people))


@pytest.mark.parametrize('mutation,expected',[
    (lambda d:d['email']['inbox'].pop(),'inbox rows'),
    (lambda d:d['email'].update(unread_count=99),'Unread'),
    (lambda d:d['email']['inbox'][1].update(summary=d['email']['inbox'][0]['summary']),'summaries'),
    (lambda d:d['email']['inbox'][1]['sender'].update(address=d['email']['sender']['address']),'conflicting'),
    (lambda d:d['email']['inbox'][0].update(sender=d['email']['sender'],subject=d['title']),'selected email'),
    (lambda d:d['email']['inbox'].reverse(),'chronological'),
])
def test_email_failures_are_local(mutation,expected):
    request=request_for('email','gmail');plan=plan_activity(request,'JOB_ACTIVITY',1,0)
    data=email_content(plan).model_dump();mutation(data)
    assert any(expected in f['evidence'] for f in activity_findings(data,request,plan,[]))


def test_conversation_contract_preserves_legacy_and_selected_messages():
    legacy=Content(title='A chat',messages=[dict(sender='A',text='Hello',timestamp='2026-11-25T18:00:00')])
    assert 'conversations' not in legacy.model_dump()
    request=request_for('messaging','slack');plan=plan_activity(request,'JOB_ACTIVITY',1,0,selected_messages=1)
    content=Content.model_validate(fill_activity(legacy.model_dump(),{'activity_plan':plan}))
    assert content.messages==legacy.messages and len(content.conversations)==plan['targets']['adjacent_conversations']
    assert not activity_findings(content,request,plan,[])
    data=content.model_dump();data['conversations'][1]['preview']=data['conversations'][0]['preview']
    assert any('filler' in row['evidence'] for row in activity_findings(data,request,plan,[]))


class ActivityBackend(FakeBackend):
    def __init__(self,mutation=None,repair=True):
        super().__init__();self.mutation=mutation;self.repair=repair;self.generated=[];self.systems=[]

    def invoke(self,spec,effort,schema,messages,output_tokens):
        payload=json.loads(messages[-1]['content']);self.systems.append(messages[0]['content'])
        if schema.__name__=='Content':
            self.calls.append(dict(schema='Content',payload=payload));self.generated.append(payload)
            request=Request.model_validate(payload['request'])
            if request.category=='email':content=email_content(payload['activity_plan'])
            else:content=thread_content(request,payload['activity_plan'],payload['identities'])
            data=content.model_dump()
            if self.mutation and (len(self.generated)==1 or not self.repair):self.mutation(data)
            return Result(data,self.usage)
        return super().invoke(spec,effort,schema,messages,output_tokens)


@pytest.mark.parametrize('category,platform',[('social_media','reddit'),('email','gmail'),('forum','quora'),('forum','yahoo_answers'),('forum','yahoo_news_comments'),('video_platform','youtube_comments')])
def test_actual_workflow_generates_and_reviews_saved_activity(tmp_path,category,platform):
    settings=Settings.model_validate(settings_data(tmp_path));settings.evaluation.semantic_sample_rate=0
    backend=ActivityBackend();captured=[]
    def renderer(content,*args,**kwargs):
        captured.append(content);return route_renderer(content,*args,**kwargs)
    request=request_for(category,platform,job_id='JOB_ACTIVITY')
    plan=plan_activity(request,'JOB_ACTIVITY',1,0)
    expected=email_content(plan) if category=='email' else thread_content(request,plan,people_for(request))
    request=request.model_copy(update={'target_words':sum(len(value.split()) for value in [*expected.paragraphs,*[m.text for m in expected.messages]])})
    result=ArtifactWorkflow(settings,backend,renderer).run(request,require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
    assert len(captured)==1
    assert all(call['payload']['activity_plan']==result['activity_plan'] for call in backend.calls if call['schema'] in {'Content','QualityReport'})
    assert any('Meet every activity_plan.targets value exactly' in role for role in backend.systems)
    assert not activity_findings(result['content'],request,result['activity_plan'],result['identities'])
    assert 'activity_plan' not in result['content'] and not list(Path(settings.accepted_dir).rglob('*.png'))


@pytest.mark.parametrize('repair',[False,True])
def test_missing_activity_repairs_same_target_or_quarantines_without_render(tmp_path,repair):
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=2
    backend=ActivityBackend(mutation=lambda data:data['messages'].pop(),repair=repair);renders=[]
    def renderer(content,*args,**kwargs):
        renders.append(content);return route_renderer(content,*args,**kwargs)
    request=request_for(job_id='JOB_ACTIVITY')
    expected=thread_content(request,plan_activity(request,'JOB_ACTIVITY',1,0),people_for(request))
    request=request.model_copy(update={'target_words':sum(len(value.split()) for value in [*expected.paragraphs,*[m.text for m in expected.messages]])})
    result=ArtifactWorkflow(settings,backend,renderer).run(request,require_human_review=True)
    assert result['status']==('pending_human_review' if repair else 'quarantined'),result
    assert len(renders)==int(repair) and len(backend.generated)==2
    assert backend.generated[0]['activity_plan']==backend.generated[1]['activity_plan']
    reviews=[call for call in backend.calls if call['schema']=='QualityReport']
    assert any(item['criterion']=='activity_content' for item in reviews[0]['payload']['deterministic_findings'])


@pytest.mark.parametrize('platform',['imessage','slack','microsoft_teams','discord','telegram','whatsapp','messenger','ai_chatbot'])
def test_supported_desktop_sidebars_use_same_typed_population_without_extra_messages(platform):
    surface='desktop_web' if platform=='messenger' else 'desktop_app'
    request=Request(category='messaging',platform=platform,prompt='A conversation.',visual_parameters={'surface':surface})
    plan=plan_activity(request,'JOB_SIDEBAR',1,0,selected_messages=1)
    original=dict(title='A conversation',messages=[dict(sender='A',text='Please bring the folders.',timestamp='2026-11-25T18:00:00')])
    content=Content.model_validate(fill_activity(original,{'activity_plan':plan}))
    assert len(content.messages)==1 and len(content.conversations)==plan['targets']['adjacent_conversations']
    assert activity_findings(content,request,plan,[])==[]


@pytest.mark.parametrize('mutation,expected',[
    (lambda d:d['conversations'].pop(),'Expected'),
    (lambda d:d['conversations'][1].update(conversation_id=d['conversations'][0]['conversation_id']),'conversation_id'),
    (lambda d:d['conversations'][1].update(name=d['conversations'][0]['name']),'name'),
    (lambda d:d['conversations'][0].update(timestamp='2099-01-01T00:00:00'),'after capture'),
    (lambda d:[row.update(unread=0) for row in d['conversations']],'unread'),
    (lambda d:d['conversations'][0].update(name='Reading circle'),'selected conversation'),
])
def test_sidebar_failures_are_local(mutation,expected):
    request=Request(category='messaging',platform='slack',prompt='A conversation.',chat_title='Reading circle',captured_at='2026-11-25T18:00:00',visual_parameters={'surface':'desktop_app'})
    plan=plan_activity(request,'JOB_SIDEBAR',1,0,selected_messages=1)
    content=fill_activity(dict(title='Topic',messages=[dict(sender='A',text='Hello',timestamp='2026-11-25T18:00:00')]),{'activity_plan':plan})
    mutation(content)
    assert any(expected in f['evidence'] for f in activity_findings(content,request,plan,[]))


def test_numeric_conversation_ids_are_unique_not_filler():
    request=request_for('messaging','slack');plan=plan_activity(request,'JOB_SIDEBAR',1,0)
    data=fill_activity(dict(title='Topic',messages=[dict(sender='A',text='Hello',timestamp='2026-11-25T18:00:00')]),{'activity_plan':plan})
    for i,row in enumerate(data['conversations']):row['conversation_id']=f'conversation_{i}'
    assert not activity_findings(Content.model_validate(data),request,plan,[])


@pytest.mark.parametrize('platform',['quora','yahoo_answers'])
def test_typed_qa_metadata_must_follow_complete_root_set(platform):
    request=request_for('forum',platform);plan=plan_activity(request,'JOB_QA',1,0);people=people_for(request)
    data=thread_content(request,plan,people).model_dump()
    if platform=='quora':data['forum']['qa']['answer_credentials']={}
    else:data['forum']['yahoo_answers']['best_answer_id']='absent'
    with pytest.raises(ValueError):Content.model_validate(data)


def test_historical_thread_rejects_current_dates_and_other_routes_ignore_activity():
    request=request_for('forum','yahoo_answers');plan=plan_activity(request,'JOB_QA',1,0);people=people_for(request)
    data=thread_content(request,plan,people).model_dump();data['messages'][-1]['timestamp']='2026-11-25T09:40:00'
    with pytest.raises(ValueError):Content.model_validate(data)
    document=Request(category='document',prompt='An archive note.')
    assert activity_findings(Content(title='Note',paragraphs=['The reading room opens at noon.']),document,None,[])==[]


def test_mobile_chat_has_no_surrounding_population_or_selected_count_change():
    request=Request(category='messaging',platform='imessage',prompt='A chat.',visual_parameters={'surface':'mobile'})
    plan=plan_activity(request,'JOB_MOBILE',1,0,selected_messages=1)
    content=Content(title='Topic',messages=[dict(sender='A',text='Hello',timestamp='2026-11-25T18:00:00')])
    assert plan['targets']=={'adjacent_conversations':0} and not activity_findings(content,request,plan,[])
    bad=content.model_dump();bad['conversations']=[dict(conversation_id='row_a',name='Library circle',preview='The shelves are ready.',timestamp='2026-11-25T17:00:00',unread=0)]
    assert any('Expected 0' in f['evidence'] for f in activity_findings(bad,request,plan,[]))


def test_repeated_filler_cannot_hide_behind_punctuation_or_serial_numbers():
    request=request_for();plan=plan_activity(request,'JOB_REPEAT',1,0);people=people_for(request)
    data=thread_content(request,plan,people).model_dump()
    data['messages'][0]['text']='The shelves are ready, update 1.'
    data['messages'][1]['text']='The shelves are ready! Update 2.'
    assert any('filler' in f['evidence'] for f in activity_findings(data,request,plan,people))


@pytest.mark.parametrize('category,platform',[('social_media','reddit'),('forum','generic_forum'),('video_platform','youtube_comments')])
def test_phone_threads_use_same_content_targets_without_changing_capture_count(category,platform):
    request=Request(category=category,platform=platform,prompt='A discussion.',request_version=2,capture_count=3,visual_parameters={'surface':'mobile'})
    before=request.model_dump();plan=plan_activity(request,'JOB_PHONE_CONTENT',1,0);people=people_for(request)
    content=thread_content(request,plan,people)
    assert not activity_findings(content,request,plan,people)
    assert request.model_dump()==before and request.capture_count==3


def test_semantic_review_can_reject_selected_email_summary_without_render(tmp_path):
    from helpers import report
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=1;settings.evaluation.semantic_sample_rate=0
    backend=ActivityBackend();review=report();review['criteria'][0].update(passed=False,evidence='Selected summary contradicts the message body',issue='Summarize the selected body accurately')
    backend.responses['QualityReport'].append(review);renders=[]
    request=request_for('email','gmail').model_copy(update={'target_words':8})
    result=ArtifactWorkflow(settings,backend,lambda *args,**kwargs:renders.append(args)).run(request,require_human_review=True)
    assert result['status']=='quarantined' and not renders
    assert any('summary contradicts' in item['evidence'] for item in result['findings'])
    assert any(call['schema']=='QualityReport' and call['payload']['activity_plan']['targets']['inbox_rows']>=5 for call in backend.calls)
