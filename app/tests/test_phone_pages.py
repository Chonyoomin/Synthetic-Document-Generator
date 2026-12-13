import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from PIL import Image

from synthdoc.config import Settings
from synthdoc.contracts import Content, Request
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.phone_pagination import split_offsets
from synthdoc.phone_profiles import phone_device
from synthdoc.phone_rendering import capture_time, render_phone_set
from synthdoc.phone_review import validate_capture_set
from test_contracts import settings_data
from test_phone_contract import ChatBackend, phone_request


def content(messages=2, words=12):
    people = [dict(identity_id='PERSON_000001',name='Luma Vey'),dict(identity_id='PERSON_000002',name='Orin Pell')]
    source = dict(title='Archive arrangements',paragraphs=['The reading room opens at noon.'],fields=[dict(label='Desk',value='North alcove')],
        identities=people,identity=people[0],messages=[dict(message_id=f'message-{index}',sender=people[index%2]['identity_id'],
        text=' '.join(['Archive notes remain beside the reading desk.']*words),timestamp=f'2026-11-25T18:{index:02d}:00') for index in range(messages)])
    typed = Content.model_validate({key: source[key] for key in ('title', 'paragraphs', 'fields', 'messages')})
    return dict(source, **typed.model_dump())


def render(tmp_path, **kwargs):
    return render_phone_set(kwargs.pop('source', content()),kwargs.pop('category','messaging'),tmp_path/'ART_000001.png',
                            phone_device(kwargs.pop('profile','iphone_island')),**kwargs)


@pytest.mark.parametrize('profile',['iphone_island','iphone_notch','android_gesture','android_three_button'])
@pytest.mark.parametrize('theme',['light','dark'])
def test_real_phone_pages_cover_all_lines_with_fixed_profile(tmp_path,profile,theme):
    result = render(tmp_path,profile=profile,theme=theme,source=content(words=1),platform='whatsapp')
    manifest = result['capture_manifest']['manifest']
    assert manifest['capture_count'] == 1
    assert manifest['captured_at'] == '2026-11-25T18:06:00'
    assert set(result['coverage']) == {line['id'] for line in manifest['lines']}
    device=phone_device(profile)
    with Image.open(result['path']) as image:
        assert image.size == (device.width*3,device.height*3)
    assert manifest['content_pane']['y'] >= device.safe_area.top
    assert manifest['content_pane']['y']+manifest['content_pane']['height'] <= device.height-device.safe_area.bottom


@pytest.mark.parametrize('messages,words',[(10,8),(1,100)])
def test_real_phone_long_content_paginates_without_text_mutation(tmp_path,messages,words):
    source=content(messages,words)
    before=json.dumps(source,sort_keys=True)
    result=render(tmp_path,source=source,platform='discord')
    manifest=result['capture_manifest']['manifest']
    assert manifest['capture_count'] > 1
    assert json.dumps(source,sort_keys=True)==before
    assert set(line['id'] for line in manifest['lines']) == {line for item in result['artifacts'] for line in item['coverage']}
    assert [item['scroll_offset'] for item in result['artifacts']] == sorted(set(item['scroll_offset'] for item in result['artifacts']))
    assert all(item['pixel_dimensions']==dict(width=1179,height=2556) for item in result['artifacts'])
    if messages==1:
        assert all(item['overlap'] <= manifest['content_pane']['height']*.15+.1 for item in result['artifacts'][1:])


def test_real_phone_boundaries_and_pixels_are_deterministic(tmp_path):
    first=render(tmp_path/'first',source=content(8,4),platform='telegram')
    second=render(tmp_path/'second',source=content(8,4),platform='telegram')
    assert first['capture_manifest']['manifest']==second['capture_manifest']['manifest']
    assert [item['sha256'] for item in first['artifacts']]==[item['sha256'] for item in second['artifacts']]


def test_phone_exact_count_and_limit_fail_without_partial_set(tmp_path):
    source=content(10,8)
    baseline=render(tmp_path/'baseline',source=source)
    count=baseline['capture_manifest']['manifest']['capture_count']
    exact=render(tmp_path/'exact',source=source,capture_count=count)
    assert exact['capture_manifest']['manifest']['capture_count']==count
    for name,options in [('low',dict(capture_count=1)),('high',dict(capture_count=100)),('limit',dict(max_captures=1))]:
        with pytest.raises(ValueError,match='capture|limit'):
            render(tmp_path/name,source=source,**options)
        assert not list((tmp_path/name).glob('*.capture-set'))
        assert not list((tmp_path/name).glob('.phone-*'))


def test_phone_mockups_are_separate_and_native_pixels_unchanged(tmp_path):
    native=render(tmp_path/'native',source=content(words=1))
    framed=render(tmp_path/'framed',source=content(words=1),mockup=True)
    assert native['sha256']==framed['sha256']
    capture,mockup=framed['artifacts']
    assert mockup['role']=='mockup' and mockup['capture_sha256']==capture['sha256']
    with Image.open(capture['path']) as left,Image.open(mockup['path']) as right:
        assert right.width>left.width and right.height>left.height
        assert right.crop((48,48,48+left.width,48+left.height)).tobytes()==left.convert('RGB').tobytes()


def test_phone_clock_explicit_fallback_and_latest_timestamp():
    assert capture_time({})==('2026-01-01T09:41:00','09:41')
    assert capture_time(content(), '2027-02-03T04:05:00')==('2027-02-03T04:05:00','04:05')
    with pytest.raises(ValueError,match='captured_at'):
        Request(request_version=2,category='messaging',prompt='Archive',captured_at='soon')


def test_splitter_uses_only_measured_candidates_and_rejects_extra_short_page():
    lines=[dict(id=str(i),block=str(i//3),top=i*20,bottom=i*20+15) for i in range(30)]
    blocks=[dict(id=str(i),top=i*60,bottom=i*60+55) for i in range(10)]
    result=split_offsets(lines,blocks,200,capture_count=5)
    assert len(result)==5
    assert all(item['offset'] in {0,*[line['top'] for line in lines],*[block['top'] for block in blocks]} for item in result)
    with pytest.raises(ValueError,match='useful'):
        split_offsets(lines[:2],blocks[:1],200,capture_count=2)


def pending(tmp_path,mockup=True):
    workflow=ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)),ChatBackend())
    result=workflow.run(phone_request(mockup=mockup),require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error')
    return workflow,result


def test_phone_set_accept_repeat_and_revision_preserve_exact_bytes(tmp_path):
    workflow,result=pending(tmp_path)
    original={item['file']:Path(item['path']).read_bytes() for item in result['artifacts']}
    accepted=workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert accepted['status']=='accepted'
    assert {item['file']:Path(item['path']).read_bytes() for item in accepted['artifacts']}==original
    assert workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')==accepted
    revised=workflow.revise_artifact(result['job_id'],result['artifact_id'],'Keep words, change tone')
    assert revised['status']=='pending_human_review' and revised['artifact_id']!=result['artifact_id']
    assert {item['file']:Path(item['path']).read_bytes() for item in accepted['artifacts']}==original


@pytest.mark.parametrize('damage',['missing','changed','reordered','duplicate'])
def test_phone_exact_set_blocks_damaged_acceptance(tmp_path,damage):
    workflow,result=pending(tmp_path)
    if damage=='missing':
        Path(result['artifacts'][-1]['path']).unlink()
    elif damage=='changed':
        with Path(result['artifacts'][-1]['path']).open('ab') as stream:
            stream.write(b'changed')
    else:
        result['artifacts']=list(reversed(result['artifacts'])) if damage=='reordered' else [result['artifacts'][0]]*2
        Path(result['ground_truth_path']).write_text(json.dumps(result))
    with pytest.raises(ValueError):
        workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))


def test_phone_copy_failure_publishes_nothing(tmp_path,monkeypatch):
    import synthdoc.phone_review as review
    workflow,result=pending(tmp_path)
    original=review.shutil.copyfile
    calls=[]
    def failing(source,target):
        calls.append(source)
        if len(calls)==3:
            raise OSError('copy failure')
        return original(source,target)
    monkeypatch.setattr(review.shutil,'copyfile',failing)
    with pytest.raises(OSError,match='copy failure'):
        workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))
    assert json.loads(Path(result['ground_truth_path']).read_text())['status']=='pending_human_review'


@pytest.mark.parametrize('failure',[RuntimeError,KeyboardInterrupt])
def test_phone_commit_failure_and_interruption_recover_exact_set(tmp_path,monkeypatch,failure):
    import synthdoc.phone_review as review
    workflow,result=pending(tmp_path)
    original=review._commit
    def failing(*args):
        raise failure('interrupted commit')
    monkeypatch.setattr(review,'_commit',failing)
    with pytest.raises(failure):
        workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    monkeypatch.setattr(review,'_commit',original)
    workflow=ArtifactWorkflow(workflow.settings,ChatBackend())
    recovered=workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert recovered['status']=='accepted'
    validate_capture_set(recovered)
    assert not list(Path(result['ground_truth_path']).parent.glob('*.decision.json'))


def test_phone_concurrent_accept_reject_resolves_one_decision(tmp_path):
    workflow,result=pending(tmp_path)
    def decide(action):
        try:
            return workflow.decide_artifact(result['job_id'],result['artifact_id'],action)['status']
        except ValueError:
            return 'conflict'
    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes=list(executor.map(decide,['accept','reject']))
    assert outcomes.count('conflict')==1
    saved=json.loads(Path(result['ground_truth_path']).read_text())
    assert saved['status'] in {'accepted','rejected'}
    validate_capture_set(saved)


@pytest.mark.parametrize('category,platform',[('messaging','imessage'),('messaging','discord'),('social_media','reddit'),('social_media','instagram'),('social_media','x'),('forum',None),('customer_service',None),('video_platform','youtube_comments'),('video_platform','livestream_chat')])
def test_phone_platform_structures_preserve_source_and_reply_ids(tmp_path,category,platform):
    from synthdoc.phone_rendering import phone_html
    source=content(words=1)
    source['messages'][1]['parent_id']='message-0'
    html,*_=phone_html(source,category,platform,phone_device(),'light','en')
    assert source['title'] in html and source['paragraphs'][0] in html
    assert 'PERSON_00000' not in html
    assert 'data-message-id="message-0"' in html and 'data-message-id="message-1"' in html
    assert 'data-timestamp="2026-11-25T18:01:00"' in html
    if category not in {'messaging','customer_service'}:
        assert 'data-parent-id="message-0"' in html and 'phone-comment-avatar' in html
    result=render(tmp_path,source=source,category=category,platform=platform)
    assert result['capture_manifest']['manifest']['capture_count']>=1


@pytest.mark.parametrize('attack',['overlay','hidden','network','clipped_line'])
def test_phone_coverage_and_network_guards_reject_bad_templates(tmp_path,monkeypatch,attack):
    import synthdoc.phone_rendering as rendering
    original=rendering.phone_html
    def injected(*args,**kwargs):
        html,*metadata=original(*args,**kwargs)
        addition={'overlay':'<div style="position:fixed;top:150px;left:0;width:393px;height:500px;background:black;z-index:100;pointer-events:none"></div>',
                  'hidden':'<style>#phone-content{opacity:0}</style>',
                  'clipped_line':'<style>[data-required="message-text-1"]{max-height:5px;overflow:hidden}</style>',
                  'network':'<img src="https://unreachable.example/image.png">'}[attack]
        return (html.replace('</body>',addition+'</body>'),*metadata)
    monkeypatch.setattr(rendering,'phone_html',injected)
    with pytest.raises(Exception,match='hidden|clipped|obscured|external'):
        render(tmp_path,source=content(words=1))
    assert not list(tmp_path.glob('*.capture-set'))


def test_phone_failed_later_page_leaves_no_published_set(tmp_path,monkeypatch):
    from playwright.sync_api import Page
    original=Page.screenshot
    calls=[]
    def fail(self,**kwargs):
        calls.append(kwargs['path'])
        if len(calls)==2:
            raise OSError('page capture failed')
        return original(self,**kwargs)
    monkeypatch.setattr(Page,'screenshot',fail)
    with pytest.raises(OSError,match='page capture failed'):
        render(tmp_path,source=content(10,8))
    assert not list(tmp_path.glob('*.capture-set')) and not list(tmp_path.glob('.phone-*'))


@pytest.fixture
def phone_browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch(headless=True)
        yield browser
        browser.close()


@pytest.mark.parametrize('profile',['iphone_island','iphone_notch','android_gesture','android_three_button'])
@pytest.mark.parametrize('theme',['light','dark'])
def test_phone_system_chrome_geometry_contrast_and_inert_local_assets(phone_browser,profile,theme):
    from synthdoc.phone_rendering import phone_html
    device=phone_device(profile)
    html,*_=phone_html(content(words=1),'messaging','whatsapp',device,theme,'en')
    page=phone_browser.new_page(viewport=dict(width=device.width,height=device.height))
    requested=[]
    page.route('**/*',lambda route:(requested.append(route.request.url),route.abort()))
    try:
        page.set_content(html)
        result=page.evaluate('''() => {
            const rect=selector=>{const r=document.querySelector(selector).getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height,bottom:r.bottom}};
            const status=document.querySelector('.phone-status');
            const luminance=value=>{const rgb=value.match(/[\\d.]+/g).slice(0,3).map(Number).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);return rgb[0]*.2126+rgb[1]*.7152+rgb[2]*.0722};
            const foreground=luminance(getComputedStyle(status).color),background=luminance(getComputedStyle(status).backgroundColor);
            return {root:rect('.phone-root'),app:rect('.phone-app'),cutout:rect('.phone-cutout'),nav:rect('.phone-system-nav'),
                    contrast:(Math.max(foreground,background)+.05)/(Math.min(foreground,background)+.05),
                    icons:[...document.querySelectorAll('.phone-status-icon,.phone-clock')].map(e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,right:r.right,bottom:r.bottom}}),
                    controls:document.querySelectorAll('script,iframe,form,input,a[href]').length};
        }''')
        assert result['root']==dict(x=0,y=0,width=device.width,height=device.height,bottom=device.height)
        assert result['app']['y']==device.safe_area.top and result['app']['bottom']==device.height-device.safe_area.bottom
        assert result['cutout']==dict(**device.cutout.model_dump(),bottom=device.cutout.y+device.cutout.height)
        assert result['nav']['height']==device.safe_area.bottom and result['contrast']>=4.5
        for icon in result['icons']:
            assert icon['y']>=0 and icon['bottom']<=device.safe_area.top
            assert icon['right']<=device.cutout.x or icon['x']>=device.cutout.x+device.cutout.width
        assert requested==[] and result['controls']==0
    finally:
        page.close()


def test_phone_persistent_app_and_system_chrome_repeat_on_every_page(tmp_path):
    result=render(tmp_path,source=content(10,8),platform='whatsapp')
    top=[]
    bottom=[]
    for artifact in result['artifacts']:
        with Image.open(artifact['path']) as image:
            top.append(hashlib.sha256(image.crop((0,0,image.width,115*3)).tobytes()).hexdigest())
            bottom.append(hashlib.sha256(image.crop((0,image.height-88*3,image.width,image.height)).tobytes()).hexdigest())
    assert len(top)>1 and len(set(top))==len(set(bottom))==1


def test_phone_multi_page_set_cannot_be_partially_accepted(tmp_path):
    from synthdoc.routing import Result
    class LongBackend(ChatBackend):
        def invoke(self,spec,effort,schema,messages,output_tokens):
            if schema.__name__!='Content':
                return super().invoke(spec,effort,schema,messages,output_tokens)
            payload=json.loads(messages[-1]['content'])
            return Result(dict(title='Archive notes',paragraphs=[],messages=[dict(
                sender=payload['identities'][index%2]['identity_id'],text=('notes ' if index%2==0 else 'folders ')*99+f'entry {index}',
                timestamp=f'2026-11-25T18:0{index}:00') for index in range(4)]),self.usage)
    workflow=ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)),LongBackend())
    request=Request(request_version=2,category='messaging',prompt='Archive notes',target_words=404,message_count=dict(minimum=4,maximum=4))
    result=workflow.run(request)
    assert result['status']=='pending_human_review',result.get('findings')
    assert result['capture_manifest']['manifest']['capture_count']>1
    last=Path(result['artifacts'][-1]['path'])
    raw=last.read_bytes()
    last.unlink()
    with pytest.raises(ValueError,match='missing'):
        workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))
    last.write_bytes(raw)
    accepted=workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert len(accepted['artifacts'])==len(result['artifacts'])
    assert all(Path(item['path']).read_bytes()==Path(original['path']).read_bytes() for item,original in zip(accepted['artifacts'],result['artifacts']))


def test_phone_process_exit_during_copy_recovers_pending_without_partial_files(tmp_path):
    import subprocess
    import sys
    workflow,result=pending(tmp_path)
    program='''import json,os,sys
from types import SimpleNamespace
from synthdoc.config import Settings
from synthdoc.new_workflow import ArtifactWorkflow
import synthdoc.phone_review as review
workflow=ArtifactWorkflow(Settings.model_validate(json.loads(sys.argv[1])),SimpleNamespace(name='offline'))
original=review.shutil.copyfile
calls=[]
def interrupted(source,target):
    original(source,target)
    calls.append(target)
    if len(calls)==2:
        os._exit(73)
review.shutil.copyfile=interrupted
workflow.decide_artifact(sys.argv[2],sys.argv[3],'accept')
'''
    process=subprocess.run([sys.executable,'-c',program,workflow.settings.model_dump_json(),result['job_id'],result['artifact_id']],capture_output=True,text=True)
    assert process.returncode==73,process.stderr
    recovered=ArtifactWorkflow(workflow.settings,ChatBackend())
    assert json.loads(Path(result['ground_truth_path']).read_text())['status']=='pending_human_review'
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))
    accepted=recovered.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert accepted['status']=='accepted'


def test_phone_final_page_uses_earliest_useful_measured_tail_boundary():
    lines=[dict(id=str(i),block=str(i//2),top=i*20,bottom=i*20+15) for i in range(13)]
    blocks=[dict(id=str(i),top=i*40,bottom=min(i*40+35,265)) for i in range(7)]
    result=split_offsets(lines,blocks,200)
    assert len(result)==2 and result[-1]['offset']==80
    assert result[-1]['offset']+200>=max(block['bottom'] for block in blocks)
    assert result[-1]['offset']+200-max(block['bottom'] for block in blocks)<20
    assert set(line['id'] for line in lines)=={line for page in result for line in page['line_ids']}


def test_phone_repeated_accept_checks_original_decision_manifest(tmp_path):
    workflow,result=pending(tmp_path)
    accepted=workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    accepted['decision']['manifest_sha256']='0'*64
    Path(result['ground_truth_path']).write_text(json.dumps(accepted))
    with pytest.raises(ValueError,match='original decision'):
        workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')


@pytest.mark.parametrize('platform',['','imessage','whatsapp','telegram','messenger','discord'])
@pytest.mark.parametrize('theme',['light','dark'])
def test_validated_chat_defaults_do_not_invent_zero_reaction_rows(phone_browser,platform,theme):
    from synthdoc.phone_rendering import phone_html
    source=content(words=1)
    assert all(message['likes']==0 for message in source['messages'])
    html,*_=phone_html(source,'messaging',platform,phone_device(),theme,'en')
    page=phone_browser.new_page(viewport=dict(width=393,height=852))
    try:
        page.set_content(html)
        assert '0 likes' not in page.locator('body').inner_text()
        assert page.locator('[data-required^="message-reaction-"]').count()==0
        assert page.locator('[data-message-id]').count()==2
    finally:
        page.close()


@pytest.mark.parametrize('platform',['imessage','whatsapp','telegram','messenger','discord'])
@pytest.mark.parametrize('theme',['light','dark'])
def test_meaningful_chat_reactions_preserve_count_and_readable_contrast(phone_browser,platform,theme):
    from synthdoc.phone_rendering import phone_html
    source=content(words=1)
    source['messages'][0]['likes']=7
    html,*_=phone_html(source,'messaging',platform,phone_device(),theme,'en')
    page=phone_browser.new_page(viewport=dict(width=393,height=852))
    try:
        page.set_content(html)
        reactions=page.locator('[data-required^="message-reaction-"]')
        assert reactions.count()==1 and '7' in reactions.inner_text()
        ratio=reactions.evaluate('''element => {
            const luminance=value=>{const rgb=value.match(/[\\d.]+/g).slice(0,3).map(Number).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);return rgb[0]*.2126+rgb[1]*.7152+rgb[2]*.0722};
            let ancestor=element;
            while(ancestor && getComputedStyle(ancestor).backgroundColor==='rgba(0, 0, 0, 0)') ancestor=ancestor.parentElement;
            const foreground=luminance(getComputedStyle(element).color),background=luminance(getComputedStyle(ancestor).backgroundColor);
            return (Math.max(foreground,background)+.05)/(Math.min(foreground,background)+.05);
        }''')
        assert ratio>=4.5
    finally:
        page.close()


@pytest.mark.parametrize('group',[False,True])
def test_imessage_centered_contact_header_and_sender_labels_follow_conversation_context(phone_browser,group):
    from synthdoc.phone_rendering import phone_html
    source=content(words=1)
    if group:
        source['identities'].append(dict(identity_id='PERSON_000003',name='Aven Rill'))
        source['messages'].append(dict(source['messages'][0],message_id='message-2',sender='PERSON_000003',text='I can bring the folders.'))
    html,*_=phone_html(source,'messaging','imessage',phone_device(),'light','en')
    page=phone_browser.new_page(viewport=dict(width=393,height=852))
    try:
        page.set_content(html)
        header=page.locator('.phone-app-header strong').bounding_box()
        avatar=page.locator('.phone-app-header .phone-header-avatar').bounding_box()
        assert abs(header['x']+header['width']/2-393/2)<2
        assert abs(avatar['x']+avatar['width']/2-393/2)<2
        assert avatar['y']+avatar['height']<=header['y']+.5
        assert page.locator('.phone-imessage-header .phone-ios26-control').count()==2
        assert page.locator('.phone-ios26-composer .phone-ios26-input').count()==1
        assert page.locator('.phone-imessage-contact strong').evaluate('(node) => getComputedStyle(node).borderRadius')!='0px'
        labels=page.locator('[data-required^="message-sender-"]')
        assert labels.count()>0 if group else labels.count()==0
        assert page.locator('[data-message-id]').count()==len(source['messages'])
        assert source['title'] not in page.locator('.phone-app-header').inner_text()
    finally:
        page.close()


def test_phone_workflow_uses_validated_chat_defaults_without_zero_reaction_ui(tmp_path,monkeypatch):
    import synthdoc.phone_rendering as rendering
    original=rendering.phone_html
    seen=[]
    def capture(source,*args,**kwargs):
        assert all(message['likes']==0 for message in source['messages'])
        result=original(source,*args,**kwargs)
        seen.append(result[0])
        return result
    monkeypatch.setattr(rendering,'phone_html',capture)
    workflow,result=pending(tmp_path,mockup=False)
    assert seen and all('0 likes' not in html for html in seen)
    validate_capture_set(result)


def test_phone_manifest_route_hardening_rejects_wrong_template_even_with_consistent_local_hash(tmp_path):
    workflow,result=pending(tmp_path,mockup=False)
    manifest_path=Path(result['capture_manifest']['path'])
    manifest=result['capture_manifest']['manifest']
    manifest['template_id']='phone-v2:messaging:discord:iphone_island'
    for entry in manifest['artifacts']:
        entry['template_id']=manifest['template_id']
    for item in result['artifacts']:
        item['template_id']=manifest['template_id']
    raw=json.dumps(manifest).encode()
    manifest_path.write_bytes(raw)
    result['capture_manifest']['sha256']=hashlib.sha256(raw).hexdigest()
    Path(result['ground_truth_path']).write_text(json.dumps(result))
    with pytest.raises(ValueError,match='route'):
        workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')


@pytest.mark.parametrize('platform,actions',[('reddit',['Upvote','Downvote','Comment','Share']),('instagram',['Like','Comment','Share','Save']),('x',['Reply','Repost','Like','Views','Share'])])
def test_social_phone_controls_and_account_labels_are_platform_specific(phone_browser,platform,actions):
    from synthdoc.phone_rendering import phone_html
    source=content(words=1)
    source['social']=dict(context='reading_room',author='Luma Vey',handle='@luma_vey',timestamp='2026-11-25T18:00:00',likes=17,shares=3,comments=2,views=250)
    source['messages'][1]['parent_id']='message-0'
    source['messages'][1]['handle']='@orin_pell'
    html,*_=phone_html(source,'social_media',platform,phone_device(),'light','en')
    page=phone_browser.new_page(viewport=dict(width=393,height=852))
    try:
        page.set_content(html)
        for label in actions:
            assert page.get_by_label(label,exact=False).count()>0
        visible=page.locator('body').inner_text()
        assert source['title'] in visible and source['paragraphs'][0] in visible and 'North alcove' in visible
        if platform=='reddit':
            assert 'r/reading_room' in visible and 'u/luma_vey' in visible and 'u/orin_pell' in visible
        elif platform=='x':
            assert '@luma_vey' in visible
        else:
            assert 'luma_vey' in visible
            assert page.locator('[data-handle="@luma_vey"]').count()>0
        assert page.locator('[data-message-id="message-1"]').get_attribute('data-parent-id')=='message-0'
    finally:
        page.close()


@pytest.mark.parametrize('platform',['','imessage','whatsapp','telegram','messenger','discord'])
def test_two_person_chat_sender_labels_follow_native_bubble_or_author_row_layout(phone_browser,platform):
    from synthdoc.phone_rendering import phone_html
    html,*_=phone_html(content(words=1),'messaging',platform,phone_device(),'light','en')
    page=phone_browser.new_page(viewport=dict(width=393,height=852))
    try:
        page.set_content(html)
        assert page.locator('[data-required^="message-sender-"]').count()==(2 if platform=='discord' else 0)
        assert page.locator('[data-message-id][data-sender]').count()==2
    finally:
        page.close()


def test_customer_service_overflow_keeps_complete_pages_mockups_and_avatar_cleanup(tmp_path):
    source=content(10,8)
    before=json.dumps(source,sort_keys=True)
    root=tmp_path/'avatars'
    result=render(tmp_path/'captures',source=source,category='customer_service',profile='android_three_button',
                  theme='dark',mockup=True,profile_pictures=True,avatar_root=root)
    manifest=result['capture_manifest']['manifest']
    captures=[item for item in result['artifacts'] if item['role']=='capture']
    mockups=[item for item in result['artifacts'] if item['role']=='mockup']
    assert len(captures)==len(mockups)==manifest['capture_count']>1
    assert [item['page_index'] for item in captures]==list(range(1,len(captures)+1))
    assert {line['id'] for line in manifest['lines']}=={line for item in captures for line in item['coverage']}
    assert json.dumps(source,sort_keys=True)==before
    assert manifest['avatars']['enabled'] and manifest['avatars']['assets']
    assert result['generation_audit']['avatar_cleanup']=='complete'
    assert not list(root.glob('av_*'))
    for capture,mockup in zip(captures,mockups,strict=True):
        assert mockup['page_index']==capture['page_index']
        assert mockup['capture_sha256']==capture['sha256']
        with Image.open(capture['path']) as native,Image.open(mockup['path']) as framed:
            assert native.size==(1080,2400)
            assert framed.crop((48,48,48+native.width,48+native.height)).tobytes()==native.convert('RGB').tobytes()


def test_phone_final_page_prefers_semantic_block_clearance_without_adding_pages():
    lines=[dict(id=str(i),block=str(i//2),top=i*20,bottom=i*20+15) for i in range(13)]
    blocks=[dict(id=str(i),top=i*40,bottom=i*40+35) for i in range(6)]
    blocks.append(dict(id='6',top=240,bottom=279))
    result=split_offsets(lines,blocks,200,capture_count=2)
    assert len(result)==2 and result[-1]['offset']==100
    assert result[-1]['offset']+200-max(block['bottom'] for block in blocks)>=14
    assert set(line['id'] for line in lines)=={line for page in result for line in page['line_ids']}
    assert result[-1]['offset'] in {line['top'] for line in lines}|{block['top'] for block in blocks}
