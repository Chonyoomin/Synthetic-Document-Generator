import json
from copy import deepcopy

import pytest

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Content, parse_category_request
from synthdoc.forum_addresses import forum_address
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.phone_profiles import materialize_request_version
from test_contracts import settings_data


@pytest.mark.parametrize('fields', [{}, {'artifact_type':'reply'}, {'output_formats':['png']}, {'visual_parameters':{'surface':'desktop_web'}}])
def test_new_structured_forum_defaults_to_generic_web(fields):
    request=parse_category_request(dict(category='forum',prompt='Forum post',**fields))
    assert (request.category,request.platform,request.visual_parameters.surface,request.output_formats)==('forum','generic_forum','desktop_web',['png'])
    assert request.artifact_type==fields.get('artifact_type','')
    assert request.request_version==1


@pytest.mark.parametrize('prompt,slots,surface', [
    ('Generate a forum post.',{'category':'forum'},'desktop_web'),
    ('Generate a forum post as a PNG.',{'category':'forum','output_formats':['png']},'desktop_web'),
    ('Make it an iPhone forum screenshot.',{'category':'forum','visual_parameters':{'device_profile':'iphone_island'}},'mobile'),
    ('Make a forum reply in a browser screenshot.',{'category':'forum','artifact_type':'reply'},'desktop_web'),
])
def test_intent_first_forum_route_matches_structured_request(tmp_path,prompt,slots,surface):
    settings=Settings.model_validate(settings_data(tmp_path));backend=FakeBackend();backend.responses['IntentSlots'].append(slots)
    plan=IntentAgent(settings,backend).plan(prompt)
    request=plan['request']
    assert backend.calls[0]['schema']=='IntentSlots'
    assert request['visual_parameters']['surface']==surface
    assert request['platform']=='generic_forum'
    assert request['artifact_type']==slots.get('artifact_type','')
    typed=parse_category_request(materialize_request_version(dict(category='forum',prompt=prompt,artifact_type=slots.get('artifact_type',''),visual_parameters={'surface':surface})))
    assert (typed.platform,typed.request_version,typed.visual_parameters.surface)==(request['platform'],request['request_version'],surface)


@pytest.mark.parametrize('platform',['quora','yahoo_answers','yahoo_news_comments'])
def test_named_platform_routes_are_separate_from_content_intent(platform):
    request=parse_category_request(dict(category='forum',prompt='Forum reply',platform=platform,artifact_type='reply'))
    assert request.platform==platform and request.artifact_type=='reply' and request.visual_parameters.surface=='desktop_web'
    with pytest.raises(ValueError,match='desktop_web'):
        parse_category_request(dict(category='forum',prompt='Phone forum',platform=platform,visual_parameters={'surface':'mobile'}))


@pytest.mark.parametrize('fields', [dict(platform='yahoo'),dict(platform='unknown'),dict(platform='quora',artifact_type='quora'),
 dict(platform='quora',site_host='news.yahoo.com'),dict(visual_parameters={'surface':'desktop_web','device_profile':'iphone_island'}),
 dict(request_version=2,visual_parameters={'surface':'desktop_web'})])
def test_conflicting_forum_route_fails_before_generation(tmp_path,fields):
    backend=FakeBackend();workflow=ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)),backend)
    with pytest.raises(ValueError):
        workflow.run(dict(category='forum',prompt='Forum post',**fields))
    assert not backend.calls


def test_bare_yahoo_intent_requests_clarification(tmp_path):
    backend=FakeBackend();backend.responses['IntentSlots'].extend([dict(category='forum',platform='yahoo')]*2)
    with pytest.raises(ValueError,match='Yahoo Answers or Yahoo News'):
        IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan('Generate a Yahoo forum post.')
    assert all(call['schema']=='IntentSlots' for call in backend.calls)


def test_saved_explicit_mobile_contract_keeps_legacy_serialization():
    request=parse_category_request(dict(category='forum',prompt='Saved forum',request_version=1,artifact_type='discussion_thread',visual_parameters={'surface':'mobile','width':390,'height':844}))
    saved=request.model_dump()
    assert saved==parse_category_request(deepcopy(saved)).model_dump()
    assert request.platform=='' and request.request_version==1
    assert 'forum' not in Content(title='Archive discussion',paragraphs=['The reading room opens at noon.']).model_dump()


@pytest.mark.parametrize('prompt,category,platform',[
    ('Write a PDF memo comparing Quora with a local reading club.','document',''),
    ('Write a PDF memo on Quora.','document',''),
    ('Write a PDF memo discussing Yahoo Answers questions.','document',''),
    ('Create a generic forum post whose body says "I read a discussion about Yahoo yesterday.".','forum','generic_forum'),
    ('Create a generic forum post about Quora questions and Yahoo News comments.','forum','generic_forum'),
    ('Create a generic forum post. Body: A Yahoo forum was mentioned in the reading notes.','forum','generic_forum'),
    ('Create a generic forum post whose text describes Yahoo Answers threads.','forum','generic_forum'),
])
def test_platform_topic_and_body_mentions_do_not_select_output_route(tmp_path,prompt,category,platform):
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category=category,**({'output_formats':['pdf']} if category=='document' else {})))
    plan=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    assert plan['request']['category']==category
    assert plan['request']['platform']==platform
    assert plan['route']==('pdf' if category=='document' else 'artifact')
    assert plan['request']['output_formats']==(['pdf'] if category=='document' else ['png'])
    assert [call['schema'] for call in backend.calls]==['IntentSlots']


@pytest.mark.parametrize('prompt,platform',[
    ('Create a Quora Q&A page.','quora'),
    ('Generate a Yahoo Answers thread.','yahoo_answers'),
    ('Create Yahoo News article comments.','yahoo_news_comments'),
    ('Create a forum screenshot on Quora.','quora'),
    ('Create a forum screenshot. Platform: "Quora".','quora'),
])
def test_named_output_directives_remain_canonical(tmp_path,prompt,platform):
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='document'))
    plan=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    assert plan['request']['platform']==platform
    assert plan['request']['visual_parameters']['surface']=='desktop_web'


@pytest.mark.parametrize('prompt',[
    'Create a Yahoo forum post.',
    'Create a Quora page and a Yahoo Answers thread.',
    'Create a Quora screenshot on my iPhone.',
    'Create a mobile forum post in a desktop screenshot.',
])
def test_explicit_ambiguous_or_unsupported_routes_fail_before_generation(tmp_path,prompt):
    backend=FakeBackend()
    backend.responses['IntentSlots'].extend([dict(category='forum')]*2)
    with pytest.raises(ValueError):
        IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    assert all(call['schema']=='IntentSlots' for call in backend.calls)


@pytest.mark.parametrize('prompt',[
    'Create a generic forum post about the reading room.',
    'Create a generic thread page about the reading room.',
])
def test_generic_forum_selector_requires_forum_or_thread_context(tmp_path,prompt):
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='forum'))
    request=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)['request']
    assert request['category']=='forum'
    assert request['platform']=='generic_forum'
    assert request['visual_parameters']['surface']=='desktop_web'
