import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest

from forum_helpers import ForumBackend, forum_request
from synthdoc.config import Settings
from synthdoc.contracts import Content, ForumContent, parse_category_request
from synthdoc.forum_presentation import forum_presentation
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.rendering import TemplateRegistry
from test_contracts import settings_data


def workflow(root, backend=None):
    return ArtifactWorkflow(Settings.model_validate(settings_data(root)), backend or ForumBackend())


@pytest.mark.parametrize('mobile',[False,True])
def test_actual_forum_route_native_render_and_internal_provenance(tmp_path,mobile):
    runner=workflow(tmp_path)
    fields=dict(visual_parameters=dict(surface='mobile',device_profile='iphone_island')) if mobile else {}
    result=runner.run(forum_request(**fields),require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
    assert result['request']['category']=='forum' and result['request']['platform']=='generic_forum'
    if mobile:
        assert result['generation_audit']['network_requests']==0
    assert len(result['content']['messages'])==2
    assert result['content']['messages'][1]['parent_id']=='first'
    assert all(person['handle_recipe_version']==1 for person in result['identities'])
    assert not list(Path(runner.settings.accepted_dir).rglob('*.png'))
    if mobile:
        assert result['request']['request_version']==2
        assert result['capture_manifest']['manifest']['viewport']==dict(width=393,height=852)
    else:
        assert result['request']['visual_parameters']['surface']=='desktop_web'
        assert result['artifacts'][0]['template_id']=='desktop_web__forum__generic_forum'
        assert result['content']['web_address']['address'].endswith('/threads/reading-room-arrangements')
        assert '.example' not in result['content']['web_address']['address']
        source=dict(result['content'],identity=result['identity'],identities=result['identities'])
        html,_,_=TemplateRegistry().render_html(source,'forum','generic_forum',surface='desktop_web')
        for forbidden in ['PERSON_','2026-11-30T','.example','synthetic','data-timestamp','href=']:
            assert forbidden not in html
        assert result['content']['web_address']['address'] in html
        assert 'Reply to @' in html
        assert result['identities'][0]['handle'] in html


@pytest.mark.parametrize('updates',[dict(host='news.yahoo.com'),dict(path='/threads/unrelated'),dict(author='PERSON_999999'),
 dict(site_name='Example Forum'),dict(context='<script>alert(1)</script>')])
def test_forum_metadata_cannot_reassign_identity_address_or_inject_content(tmp_path,updates):
    base=dict(site_name='Cedar Circle',context='Reading room',author='PERSON_000001',published_at='2026-11-30T18:00:00+00:00')
    base.update(updates)
    runner=workflow(tmp_path,ForumBackend(dict(forum=base)))
    result=runner.run(forum_request())
    assert result['status']!='pending_human_review'
    assert not result.get('artifacts')
    assert not list(Path(runner.settings.accepted_dir).rglob('*.png'))


def test_generic_forum_revision_preserves_prior_version_bytes_and_site(tmp_path):
    runner=workflow(tmp_path)
    first=runner.run(forum_request(),require_human_review=True)
    assert first['status']=='pending_human_review',first.get('error') or first.get('findings')
    paths=[Path(first['ground_truth_path']),*[Path(item['path']) for item in first['artifacts']]]
    hashes={str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    revised=runner.revise_artifact(first['job_id'],first['artifact_id'],'Use a calmer tone.')
    assert revised['status']=='pending_human_review',revised.get('error') or revised.get('findings')
    assert revised['content']['forum']['site_name']==first['content']['forum']['site_name']
    assert revised['content']['web_address']==first['content']['web_address']
    assert revised['identities']==first['identities']
    assert all(hashlib.sha256(Path(path).read_bytes()).hexdigest()==value for path,value in hashes.items())


def test_connected_forum_pages_keep_site_identities_and_advancing_replies(tmp_path):
    runner=workflow(tmp_path)
    results=runner.run_batch(forum_request(quantity=3,prompt='Create three connected forum discussions.'),require_human_review=True)
    assert len(results)==3
    assert all(result['status']=='pending_human_review' for result in results),[(r['status'],r.get('error'),r.get('findings')) for r in results]
    assert all(result['identities']==results[0]['identities'] for result in results)
    assert len({result['web_address']['host'] for result in results})==1
    assert [result['content']['messages'][0]['timestamp'] for result in results]==sorted({result['content']['messages'][0]['timestamp'] for result in results})


def test_actual_prompt_and_structured_forum_site_address_parity(tmp_path):
    from synthdoc.intent_agent import IntentAgent, IntentSlots
    prompt='Create a desktop forum screenshot for Cedar Circle with browser address cedar-circle.net/threads/reading-room-arrangements.'
    slots=forum_request(prompt=prompt,site_name='Cedar Circle',site_host='cedar-circle.net',page_path='/threads/reading-room-arrangements')
    backend=ForumBackend()
    backend.responses['IntentSlots'].append({key:value for key,value in slots.items() if key in IntentSlots.model_fields})
    planned=IntentAgent(Settings.model_validate(settings_data(tmp_path/'intent')),backend).plan(slots['prompt'])['request']
    assert backend.calls[0]['schema']=='IntentSlots'
    results=[]
    for label,request in [('prompt',planned),('structured',slots)]:
        result=workflow(tmp_path/label).run(dict(request,job_id='JOB_FORUM_PARITY'),seed=7,require_human_review=True)
        assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
        results.append(result)
    assert results[0]['web_address']==results[1]['web_address']
    assert results[0]['identities']==results[1]['identities']
    assert results[0]['artifacts'][0]['sha256']==results[1]['artifacts'][0]['sha256']


def test_generic_forum_browser_makes_no_requests(tmp_path):
    from playwright.sync_api import sync_playwright
    result=workflow(tmp_path).run(forum_request(),require_human_review=True)
    assert result['status']=='pending_human_review'
    content=dict(result['content'],identity=result['identity'],identities=result['identities'])
    html,_,_=TemplateRegistry().render_html(content,'forum','generic_forum',surface='desktop_web')
    requests=[]
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch()
        context=browser.new_context()
        context.route('**/*',lambda route:(requests.append(route.request.url),route.abort()))
        page=context.new_page()
        page.set_content(html,wait_until='networkidle')
        assert page.locator('a[href],form[action],script,img[src]').count()==0
        browser.close()
    assert requests==[]


@pytest.mark.parametrize('prompt,visual',[
    ('Create a mobile forum post about the reading room.',{'surface':'mobile'}),
    ('Create a forum post as a screenshot on my iPhone.',{'surface':'mobile','device_profile':'iphone_island'}),
    ('Create a forum post with a mobile-friendly view.',{'surface':'mobile','device_profile':'iphone_island'}),
    ('Create a forum post about the reading room, shown on my iPhone.',{'surface':'mobile','device_profile':'iphone_island'}),
])
def test_explicit_phone_intent_and_structured_workflow_keep_native_capture(tmp_path,prompt,visual):
    from synthdoc.intent_agent import IntentAgent, IntentSlots
    requested=forum_request(prompt=prompt,visual_parameters=visual)
    backend=ForumBackend()
    backend.responses['IntentSlots'].append({key:value for key,value in requested.items() if key in IntentSlots.model_fields})
    plan=IntentAgent(Settings.model_validate(settings_data(tmp_path/'intent')),backend).plan(requested['prompt'])
    assert backend.calls[0]['schema']=='IntentSlots'
    results=[]
    for label,request in [('prompt',plan['request']),('structured',requested)]:
        result=workflow(tmp_path/label).run(dict(request,job_id='JOB_FW1_MOBILE_PARITY'),seed=23,require_human_review=True)
        assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
        assert result['request']['visual_parameters']['surface']=='mobile'
        assert result['request']['request_version']==2
        manifest=result['capture_manifest']['manifest']
        assert manifest['viewport']=={'width':393,'height':852}
        assert result['artifacts'][0]['template_id']=='phone-v2:forum:generic_forum:iphone_island'
        results.append(result)
    assert results[0]['artifacts'][0]['sha256']==results[1]['artifacts'][0]['sha256']


@pytest.mark.parametrize('prompt',[
    'Create a generic forum post whose body says "I read a discussion about Yahoo yesterday.".',
    'Create a generic forum post about Quora questions and Yahoo News comments.',
    'Create a generic forum post. Body: A Yahoo forum was mentioned in the reading notes.',
])
def test_structured_generic_forum_prose_does_not_hijack_preflight(tmp_path,prompt):
    result=workflow(tmp_path).run(forum_request(prompt=prompt),require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
    assert result['request']['platform']=='generic_forum'
    assert result['artifacts'][0]['template_id']=='desktop_web__forum__generic_forum'


@pytest.mark.parametrize('prompt,platform',[
    ('Create a generic page for the reading room.','landing_page'),
    ('Create a generic article page about the reading room.','article'),
])
def test_generic_webpage_intent_and_structured_workflow_keep_page_route(tmp_path,prompt,platform):
    from helpers import FakeBackend
    from synthdoc.intent_agent import IntentAgent
    fields=dict(category='webpage',platform=platform,target_words=4,captured_at='2026-11-30T18:10:00+00:00')
    interpreter=FakeBackend()
    interpreter.responses['IntentSlots'].append(fields)
    plan=IntentAgent(Settings.model_validate(settings_data(tmp_path/'intent')),interpreter).plan(prompt)
    assert [call['schema'] for call in interpreter.calls]==['IntentSlots']
    assert plan['request']['category']=='webpage'
    assert plan['request']['platform']==platform
    results=[]
    for label,request in [('prompt',plan['request']),('structured',dict(fields,prompt=prompt))]:
        backend=FakeBackend()
        backend.responses['Content'].append(dict(title='Reading room plans',paragraphs=['The room opens soon.'],webpage=dict(site_name='Cedar Circle',host='cedar.example',navigation=['Home'])))
        runner=workflow(tmp_path/label,backend)
        result=runner.run(dict(request,job_id='JOB_FW1_WEB_PARITY'),seed=29,require_human_review=True)
        assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
        assert result['request']['category']=='webpage' and result['request']['platform']==platform
        assert result['artifacts'][0]['template_id']=='desktop_web__webpage__'+platform
        assert result['web_address']['page_kind']==('landing' if platform=='landing_page' else 'article')
        assert not list(Path(runner.settings.accepted_dir).rglob('*.png'))
        results.append(result)
    assert results[0]['web_address']==results[1]['web_address']
    assert results[0]['artifacts'][0]['sha256']==results[1]['artifacts'][0]['sha256']
