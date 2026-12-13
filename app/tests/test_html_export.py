import hashlib
import json
from pathlib import Path

import pytest

from activity_render_helpers import render_fixture
from synthdoc.html_export import prepare_export,save_export,validate_css
from synthdoc.rendering import render_local
from test_phone_pages import content


@pytest.mark.parametrize('bad',[
    '<script>alert(1)</script>','<form></form>','<a href="https://outside.invalid">Go</a>',
    '<img src="file:///etc/passwd">','<style>@import "https://outside.invalid/a";</style>',
    '<style>p{background:u\\72l(https://outside.invalid)}</style>',
    '<style>p{background:image-set("https://outside.invalid/a" 1x)}</style>',
    '<p onclick="alert(1)">Archive</p>',
])
def test_export_rejects_active_or_external_markup(bad):
    with pytest.raises(ValueError):prepare_export('<html><head></head><body>'+bad+'</body></html>',{'title':'Archive'})


def test_export_strips_internal_attributes_comments_and_keeps_escaped_text():
    source='<html><head><style>[data-activity-kind]{color:black}</style></head><body><!-- internal provenance --><p data-required="title" data-activity-kind="row">Archive &lt;script&gt; &amp; notes</p></body></html>'
    document,expected,_=prepare_export(source,{'title':'Archive <script> & notes'})
    assert 'data-' not in document and '<!--' not in document
    assert '.activity-entry' in document and 'class="activity-entry"' in document
    assert 'Content-Security-Policy' in document and "script-src &#x27;none&#x27;" in document
    assert 'Archive &lt;script&gt; &amp; notes' in document
    assert 'Archive <script> & notes' in expected
    validate_css('--phone-width:393px;color:var(--fg)',inline=True)


def test_atomic_validation_failure_and_destination_guards(tmp_path,monkeypatch):
    monkeypatch.setattr('synthdoc.html_export.validate_export_file',lambda *a,**k:(_ for _ in ()).throw(ValueError('missing text')))
    metadata={'viewport':{'width':390,'height':844}}
    with pytest.raises(ValueError,match='missing text'):save_export('<html></html>',[],tmp_path/'a.html',metadata)
    assert not list(tmp_path.iterdir())
    existing=tmp_path/'existing.html';existing.write_text('old')
    with pytest.raises(ValueError,match='new non-symlink'):save_export('',[],existing,metadata)
    assert existing.read_text()=='old'
    link=tmp_path/'linked.html';link.symlink_to(existing)
    with pytest.raises(ValueError,match='non-symlink'):save_export('',[],link,metadata)


@pytest.mark.parametrize('category,platform,theme',[('email','gmail','light'),('social_media','reddit','dark')])
def test_real_desktop_html_corresponds_to_png(tmp_path,category,platform,theme):
    request,source=render_fixture(category,platform,width=1280,height=800,theme=theme)
    options=dict(platform=platform,surface='desktop_web',theme=theme,viewport=(1280,800))
    png=render_local(source,category,tmp_path/'view.png',output_format='png',**options)
    result=render_local(source,category,tmp_path/'view.html',output_format='html',**options)
    assert result['template_id']==png['template_id'] and result['template_version']==png['template_version']
    assert result['sha256']==hashlib.sha256(Path(result['path']).read_bytes()).hexdigest()
    assert result['export_validation']['network_requests']==0
    assert 'data-required' not in Path(result['path']).read_text()


@pytest.mark.parametrize('profile',['iphone_island','android_gesture'])
def test_real_phone_companion_scroll_and_png_invariance(tmp_path,profile):
    source=content(12,1)
    options=dict(platform='whatsapp',request_version=2,device_profile=profile)
    first=render_local(source,'messaging',tmp_path/'before'/'view.png',output_format='png',**options)
    result=render_local(source,'messaging',tmp_path/'view.html',output_format='html',profile_pictures=True,**options)
    second=render_local(source,'messaging',tmp_path/'after'/'view.png',output_format='png',**options)
    assert [a['sha256'] for a in first['artifacts']]==[a['sha256'] for a in second['artifacts']]
    assert first['capture_manifest']['manifest']['capture_count']>1
    phone=result['export_validation']['phone']
    assert phone['scroll_height']>phone['pane']['height']
    assert result['avatars']['enabled'] and 'data:image/png;base64,' in Path(result['path']).read_text()
    assert not list((tmp_path/'.avatar-work').glob('lease-*'))
    assert 'data:image' not in json.dumps(result)


def test_real_legacy_mobile_html_opens_offline(tmp_path):
    result=render_local(dict(content(2,1),fields=[]),'messaging',tmp_path/'view.html',output_format='html',platform='whatsapp',viewport=(390,844))
    assert result['export_validation']['network_requests']==0


def test_real_missing_or_clipped_text_never_exposes_file(tmp_path):
    metadata={'viewport':{'width':390,'height':844}}
    for index,body in enumerate(['<p>Archive</p>','<p style="display:none">Archive</p>','<p style="width:2px;overflow:hidden">Archive</p>']):
        document,_,_=prepare_export('<html><head></head><body>'+body+'</body></html>',{'title':'Archive'})
        with pytest.raises(Exception,match='missing required|Hidden exported|clipped'):save_export(document,['Absent' if index==0 else 'Archive'],tmp_path/f'bad{index}.html',metadata)
    assert not list(tmp_path.iterdir())


def test_trusted_avatar_cleanup_failure_does_not_expose_html(tmp_path,monkeypatch):
    from synthdoc.avatar_stage import AvatarLease,AvatarCleanupPending
    close=AvatarLease.close
    def fail(lease):
        close(lease)
        raise OSError('cleanup acknowledgement failed')
    monkeypatch.setattr(AvatarLease,'close',fail)
    with pytest.raises(AvatarCleanupPending):
        render_local(content(2,1),'messaging',tmp_path/'view.html',output_format='html',platform='whatsapp',request_version=2,profile_pictures=True)
    assert not (tmp_path/'view.html').exists()
    assert not list(tmp_path.rglob('*.png'))


def test_real_escaped_hostile_content_is_inert(tmp_path):
    from playwright.sync_api import sync_playwright
    source=dict(content(1,1),fields=[],title='Archive',paragraphs=['<script>alert(1)</script>'])
    result=render_local(source,'messaging',tmp_path/'view.html',output_format='html',platform='whatsapp',viewport=(390,844))
    with sync_playwright() as p:
        browser=p.chromium.launch()
        try:
            page=browser.new_page(viewport=dict(width=390,height=844))
            page.goto(Path(result['path']).as_uri())
            assert page.locator('script,form,a[href],iframe').count()==0
            assert source['paragraphs'][0] in page.locator('body').inner_text()
        finally:browser.close()
