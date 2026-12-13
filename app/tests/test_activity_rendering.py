import copy
import hashlib
import json
from pathlib import Path

import pytest
from PIL import Image

from activity_render_helpers import ROUTES,render_fixture
from synthdoc.activity_rendering import ActivityMarkup,validate_activity_html
from synthdoc.chat_presentation import chat_presentation
from synthdoc.phone_profiles import phone_device
from synthdoc.phone_rendering import message_manifest,render_phone_set
from synthdoc.rendering import TemplateRegistry,_browser_render,render_local
from synthdoc.social_presentation import social_presentation


@pytest.mark.parametrize('category,platform,surface',ROUTES)
def test_saved_activity_is_exact_required_markup(category,platform,surface):
    request,content=render_fixture(category,platform,surface)
    html=TemplateRegistry().render_html(content,category,request.platform,surface=surface)[0]
    parser=ActivityMarkup();parser.feed(html)
    assert len(parser.rows)==next(value for key,value in content['activity_plan']['targets'].items() if key!='replies')
    assert len({row['attrs']['data-activity-id'] for row in parser.rows})==len(parser.rows)
    assert all(row['required'] for row in parser.rows)
    assert '.example' not in html and 'data-activity' in html
    if category=='messaging':
        rows=chat_presentation(content,request.platform,time_context=content['time_presentation'])['adjacent']
        assert [row['conversation_id'] for row in rows if not row['selected']]==[row['conversation_id'] for row in content['conversations']]
        assert sum(row['selected'] for row in rows)==1


@pytest.mark.parametrize('mutation',[
    lambda html:html.replace('data-activity-id="entry_a"','data-activity-id="missing"',1),
    lambda html:html.replace('data-activity-id="entry_b"','data-activity-id="entry_a"',1),
    lambda html:html.replace('data-parent-id="entry_a"','data-parent-id="entry_b"',1),
    lambda html:html.replace('The shelves are ready for the revised catalog.','',1),
])
def test_activity_markup_rejects_missing_repeated_changed_source(mutation):
    request,content=render_fixture('social_media','reddit')
    html=TemplateRegistry().render_html(content,'social_media','reddit',surface='desktop_web')[0]
    with pytest.raises(ValueError,match='activity'):
        validate_activity_html(mutation(html),content,presentation=social_presentation(content,'reddit',time_context=content['time_presentation']))


def test_activity_visible_total_and_legacy_branch_are_not_silently_repaired():
    request,content=render_fixture('social_media','reddit')
    content['social']['comments']=1
    with pytest.raises(ValueError,match='total'):
        TemplateRegistry().render_html(content,'social_media','reddit',surface='desktop_web')
    request,content=render_fixture('messaging','discord','desktop_app')
    content.pop('activity_plan')
    html=TemplateRegistry().render_html(content,'messaging','discord',surface='desktop_app')[0]
    parser=ActivityMarkup();parser.feed(html)
    assert not parser.rows
    assert 'Alder Circle' in html


@pytest.mark.parametrize('category,platform,surface',ROUTES)
@pytest.mark.parametrize('theme',['light','dark'])
def test_real_boundary_activity_fits_without_omission(tmp_path,category,platform,surface,theme):
    request,content=render_fixture(category,platform,surface,1280,800,theme)
    before=json.dumps(content,sort_keys=True)
    result=render_local(content,category,tmp_path/'view.png',platform=request.platform,surface=surface,viewport=(1280,800),theme=theme,requested_alias=request.requested_alias)
    assert json.dumps(content,sort_keys=True)==before
    assert hashlib.sha256(Path(result['path']).read_bytes()).hexdigest()==result['sha256']
    with Image.open(result['path']) as image:assert image.size==(1280,800)


@pytest.mark.parametrize('style',['display:none','font-size:7px','transform:scale(.4)','height:2px;overflow:hidden'])
def test_required_activity_cannot_be_hidden_or_shrunk(tmp_path,style):
    html=f'<html><body><div data-activity-kind="inbox_rows" data-required="row" style="{style}">Required neighbor preview</div></body></html>'
    with pytest.raises(ValueError,match='clipped|hidden|covered'):
        _browser_render(html,tmp_path/'bad.png','png',1280,800)
    assert not (tmp_path/'bad.png').exists()


def test_long_desktop_activity_fails_before_png(tmp_path):
    request,content=render_fixture('forum','quora',count=20)
    with pytest.raises(ValueError,match='overflow|clipped'):
        render_local(content,'forum',tmp_path/'bad.png',platform='quora',surface='desktop_web',viewport=(1280,800))
    assert not (tmp_path/'bad.png').exists()


@pytest.mark.parametrize('category,platform,profile',[('social_media','reddit','iphone_island'),('video_platform','youtube_comments','android_gesture'),('forum','generic_forum','iphone_notch')])
def test_long_native_activity_preserves_exact_source_and_complete_coverage(tmp_path,category,platform,profile):
    request,content=render_fixture(category,platform,'mobile',count=12)
    before=copy.deepcopy(content)
    device=phone_device(profile)
    result=render_phone_set(content,category,tmp_path/'first.png',device,platform=request.platform,theme='dark')
    manifest=result['capture_manifest']['manifest']
    assert content==before
    assert manifest['capture_count']>1
    assert manifest['activity_plan']==content['activity_plan']
    assert manifest['activity_messages']==message_manifest(content)
    assert {line for item in result['artifacts'] for line in item['coverage']}=={line['id'] for line in manifest['lines']}
    assert all(item['pixel_dimensions']=={'width':device.width*device.raster_scale,'height':device.height*device.raster_scale} for item in result['artifacts'])
    exact=render_phone_set(content,category,tmp_path/'exact.png',device,platform=request.platform,theme='dark',capture_count=manifest['capture_count'])
    assert [item['sha256'] for item in exact['artifacts']]==[item['sha256'] for item in result['artifacts']]
    with pytest.raises(ValueError,match='capture'):
        render_phone_set(content,category,tmp_path/'short.png',device,platform=request.platform,capture_count=1)
    assert not (tmp_path/'short.capture-set').exists()


@pytest.mark.parametrize('category,platform,surface',[('email','gmail','desktop_web'),('messaging','slack','desktop_app'),('messaging','microsoft_teams','desktop_app'),('messaging','ai_chatbot','desktop_app')])
def test_ten_neighbors_are_complete_at_boundary(tmp_path,category,platform,surface):
    request,content=render_fixture(category,platform,surface,count=8 if category=='email' else 10)
    result=render_local(content,category,tmp_path/'busy.png',platform=request.platform,surface=surface,viewport=(1280,800),theme='dark')
    assert Path(result['path']).is_file()
    parser=ActivityMarkup();parser.feed(TemplateRegistry().render_html(content,category,request.platform,surface=surface)[0])
    assert len(parser.rows)==(8 if category=='email' else 10)


@pytest.mark.parametrize('category,platform,surface',[('email','gmail','desktop_web'),('forum','quora','desktop_web'),('social_media','reddit','mobile')])
def test_actual_workflow_keeps_reviewed_activity_pending_with_real_renderer(tmp_path,category,platform,surface):
    from synthdoc.config import Settings
    from synthdoc.new_workflow import ArtifactWorkflow
    from synthdoc.contracts import Request
    from test_activity_content import ActivityBackend,email_content,thread_content,people_for
    from test_contracts import settings_data
    from synthdoc.activity import plan_activity
    settings=Settings.model_validate(settings_data(tmp_path));settings.evaluation.semantic_sample_rate=0
    kind='inbox_rows' if category=='email' else 'thread_entries'
    counts={kind:{'minimum':5,'maximum':5}}
    if category!='email':counts['replies']={'minimum':2,'maximum':2}
    request=Request(category=category,platform=platform,prompt='Prepare the reading room discussion.',job_id='JOB_ACTIVITY',activity_counts=counts,visual_parameters={'surface':surface},presentation_policy_version=2)
    plan=plan_activity(request,'JOB_ACTIVITY',1,0)
    expected=email_content(plan) if category=='email' else thread_content(request,plan,people_for(request))
    request=request.model_copy(update={'target_words':sum(len(value.split()) for value in [*expected.paragraphs,*[m.text for m in expected.messages]])})
    result=ArtifactWorkflow(settings,ActivityBackend()).run(request,require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
    assert result['activity_plan']==plan
    assert not list((Path(settings.data_dir)/'accepted').rglob('*.png'))


@pytest.mark.parametrize('platform',['quora','yahoo_answers'])
@pytest.mark.parametrize('count',[7,8])
@pytest.mark.parametrize('theme',['light','dark'])
def test_busy_qa_fits_boundary_without_replanning(tmp_path,platform,count,theme):
    request,content=render_fixture('forum',platform,count=count)
    before=copy.deepcopy(content['activity_plan'])
    result=render_local(content,'forum',tmp_path/'busy.png',platform=platform,surface='desktop_web',viewport=(1280,800) if count==7 else (1440,900),theme=theme)
    assert content['activity_plan']==before
    assert Path(result['path']).is_file()


def test_activity_text_is_escaped_and_resources_are_inert(tmp_path):
    request,content=render_fixture('messaging','slack','desktop_app')
    content['conversations'][0]['preview']='Shelves & maps <ready> "today"'
    html=TemplateRegistry().render_html(content,'messaging','slack',surface='desktop_app')[0]
    assert 'Shelves &amp; maps &lt;ready&gt; &#34;today&#34;' in html
    assert '<ready>' not in html
    with pytest.raises(ValueError,match='network'):
        _browser_render('<html><body><img src="https://outside.invalid/picture.png"></body></html>',tmp_path/'network.png','png',1280,800)
    assert not (tmp_path/'network.png').exists()
