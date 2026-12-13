import shutil
from pathlib import Path

import pytest

from activity_render_helpers import render_fixture
from synthdoc.html_export import prepare_export,save_export
from synthdoc.rendering import TemplateRegistry,render_local
from test_phone_pages import content


@pytest.mark.parametrize('style',[
    'color:transparent;background:white',
    'color:white;background:white',
    'color:black;-webkit-text-fill-color:transparent;background:white',
    'color:black;-webkit-text-fill-color:white;background:white',
    'color:rgba(255,255,255,.5);background:white',
    'color:white;background:linear-gradient(90deg,white,white)',
])
def test_real_invisible_required_paint_leaves_no_export(tmp_path,style):
    text='The archive opens after the shelves are checked.'
    source='<html><head></head><body><section style="'+style+'"><p data-required="body">'+text+'</p></section></body></html>'
    document,expected,_=prepare_export(source,{'title':text})
    with pytest.raises(Exception,match='transparent glyph paint|indistinguishable'):
        save_export(document,expected,tmp_path/'view.html',{'viewport':{'width':390,'height':844}})
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('style',[
    'color:black;background:white',
    'color:#fefefe;background:white',
    'color:white;background:black',
    'color:white;background:linear-gradient(140deg,#0084ff,#6659dc)',
    'color:rgba(0,0,0,.8);background:rgba(255,255,255,.5)',
])
def test_real_visible_effective_paint_exports(tmp_path,style):
    text='The archive opens after the shelves are checked.'
    source='<html><head></head><body><section style="'+style+'"><p data-required="body">'+text+'</p></section></body></html>'
    document,expected,_=prepare_export(source,{'title':text})
    result=save_export(document,expected,tmp_path/'view.html',{'viewport':{'width':390,'height':844}})
    assert result['export_validation']['network_requests']==0
    assert Path(result['path']).read_text()==document
    if 'gradient' in style:assert result['export_validation']['locally_verified_glyphs']>0


@pytest.mark.parametrize('css',[
    'body *{color:transparent!important;-webkit-text-fill-color:transparent!important}',
    'body *{color:white!important;-webkit-text-fill-color:white!important;background:white!important}',
])
def test_normal_gmail_export_rejects_invisible_copied_template(tmp_path,css):
    templates=tmp_path/'templates'
    shutil.copytree(Path('app/synthdoc/templates'),templates)
    path=templates/'desktop_email.css';path.write_text(path.read_text()+css)
    request,source=render_fixture('email','gmail',width=1280,height=800)
    destination=tmp_path/'exports'/'view.html'
    with pytest.raises(Exception,match='transparent glyph paint|indistinguishable'):
        render_local(source,'email',destination,output_format='html',platform='gmail',surface='desktop_web',viewport=(1280,800),registry=TemplateRegistry(templates))
    assert not destination.exists() and not list(destination.parent.glob('.html-*'))


@pytest.mark.parametrize('platform,theme',[('imessage','light'),('telegram','dark'),('messenger','light')])
def test_real_additional_phone_themes_remain_readable(tmp_path,platform,theme):
    result=render_local(dict(content(2,1),fields=[]),'messaging',tmp_path/'view.html',output_format='html',platform=platform,theme=theme,request_version=2)
    assert result['export_validation']['network_requests']==0


def test_real_distant_gradient_stop_does_not_validate_invisible_glyphs(tmp_path):
    text='The archive opens after the shelves are checked.'
    source='<html><head><style>body{margin:20px}</style></head><body><p data-required="body" style="color:white;background:linear-gradient(to right,white 0%,white 95%,black 95%,black 100%);font-size:16px;width:1000px;height:100px">'+text+'</p></body></html>'
    document,expected,_=prepare_export(source,{'title':text})
    with pytest.raises(ValueError,match='local background'):
        save_export(document,expected,tmp_path/'view.html',{'viewport':{'width':1280,'height':800}})
    assert not list(tmp_path.iterdir())


def test_real_copied_gmail_distant_gradient_stop_leaves_no_export(tmp_path):
    templates=tmp_path/'templates';shutil.copytree(Path('app/synthdoc/templates'),templates)
    path=templates/'desktop_email.css'
    path.write_text(path.read_text()+'.mail-body p{color:white!important;-webkit-text-fill-color:white!important;background:linear-gradient(to right,white 0%,white 95%,black 95%,black 100%)!important}')
    request,source=render_fixture('email','gmail',width=1280,height=800)
    destination=tmp_path/'exports'/'view.html'
    with pytest.raises(ValueError,match='local background'):
        render_local(source,'email',destination,output_format='html',platform='gmail',surface='desktop_web',viewport=(1280,800),registry=TemplateRegistry(templates))
    assert not destination.exists() and not list(destination.parent.glob('.html-*'))


def test_real_one_visible_word_cannot_hide_the_remaining_required_text(tmp_path):
    text='Archive shelves remain open.'
    source='<html><head></head><body><p style="color:white;background:linear-gradient(to right,black 0px,black 70px,white 70px,white 100%);width:1000px">'+text+'</p></body></html>'
    document,expected,_=prepare_export(source,{'title':text})
    with pytest.raises(ValueError,match='local background'):
        save_export(document,expected,tmp_path/'view.html',{'viewport':{'width':1280,'height':800}})
    assert not list(tmp_path.iterdir())
