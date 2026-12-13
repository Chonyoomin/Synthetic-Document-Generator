import hashlib
import re
import struct
from copy import deepcopy
from pathlib import Path

import pytest

from ai_chatbot_helpers import assistant_content
from synthdoc.rendering import TemplateRegistry,render_local,_safe_html,_browser_render


def test_dedicated_template_preserves_existing_messaging_routes():
    registry=TemplateRegistry()
    selected=registry.resolve('messaging','ai_chatbot','desktop_app')
    assert selected.html_file=='desktop_ai_chatbot.html' and selected.css_file=='desktop_ai_chatbot.css'
    assert selected.supported_formats==('png','html')
    for platform in ['imessage','whatsapp','telegram','discord']:
        assert registry.resolve('messaging',platform,'desktop_app').html_file=='desktop_messaging.html'
    assert registry.resolve('messaging','slack','desktop_app').html_file=='desktop_slack.html'


def test_markup_escapes_requested_text_and_carries_every_message_in_order():
    content=assistant_content()
    content['title']+=' <img src="https://outside.invalid/title">'
    content['messages'][0]['text']+=' <script>window.attack=1</script> & notes'
    content['identities'][1]['name']='Orin <b>Guide</b>'
    content['display_names'][1]['name']='Orin <b>Guide</b>'
    content['chat_title']='Orin <b>Guide</b>'
    original=deepcopy(content)
    html,spec,version=TemplateRegistry().render_html(content,'messaging','ai_chatbot',surface='desktop_app')
    assert content==original
    assert '&lt;script&gt;' in html and '&lt;img' in html and '&amp; notes' in html
    assert '<script' not in html and '<img' not in html
    assert 'Orin &lt;b&gt;Guide&lt;/b&gt;' in html
    assert re.findall(r'data-message-id="([^"]+)"',html)==[f'm{i}' for i in range(1,9)]
    assert 'class="desktop-browser-toolbar"' not in html and 'class="desktop-address"' not in html
    assert 'data-required="sender-8"' in html and 'data-required="text-8"' in html
    assert not any(value in html for value in ['SYNTHETIC FICTIONAL','Messenger','ChatGPT','PERSON_','Atrium Pages'])
    _safe_html(html)


@pytest.mark.parametrize('theme',['light','dark'])
@pytest.mark.parametrize('viewport',[(1440,900),(1280,800)])
def test_actual_chromium_default_eight_messages_and_native_dimensions(tmp_path,theme,viewport):
    result=render_local(assistant_content(),'messaging',tmp_path/'assistant.png',platform='ai_chatbot',surface='desktop_app',theme=theme,viewport=viewport)
    assert struct.unpack('>II',Path(result['path']).read_bytes()[16:24])==viewport
    assert result['sha256']==hashlib.sha256(Path(result['path']).read_bytes()).hexdigest()
    assert result['template_id']=='desktop_app__messaging__ai_chatbot' and result['synthetic'] is True


def test_actual_chromium_longer_replies_fit_without_truncation(tmp_path):
    result=render_local(assistant_content(longer=True),'messaging',tmp_path/'longer.png',platform='ai_chatbot',surface='desktop_app')
    assert Path(result['path']).is_file()


@pytest.mark.parametrize('theme',['light','dark'])
def test_actual_chromium_overflow_rejects_incomplete_capture(tmp_path,theme):
    content=assistant_content();content['messages'][3]['text']='Keep every requested archive detail visible. '*300
    path=tmp_path/'overflow.png'
    with pytest.raises(ValueError,match='clipped|overflows'):
        render_local(content,'messaging',path,platform='ai_chatbot',surface='desktop_app',theme=theme)
    assert not path.exists()


def test_external_resources_are_denied_before_render():
    with pytest.raises(ValueError):
        _safe_html('<html><img src="https://outside.invalid/picture.png"></html>')
    with pytest.raises(ValueError):
        _safe_html('<html><style>@import "https://outside.invalid/style.css";</style></html>')


def test_browser_network_interception_fails_without_screenshot(tmp_path):
    destination=tmp_path/'network.png'
    with pytest.raises(ValueError,match='network request'):
        _browser_render('<html><body><img src="https://outside.invalid/image.png"></body></html>',destination,'png',1440,900)
    assert not destination.exists()


@pytest.mark.parametrize('theme',['light','dark'])
def test_browser_complete_text_is_readable_and_template_makes_zero_requests(theme):
    from playwright.sync_api import sync_playwright
    content=assistant_content()
    html,_,_=TemplateRegistry().render_html(content,'messaging','ai_chatbot',surface='desktop_app',theme=theme)
    requests=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        try:
            page=browser.new_page(viewport={'width':1440,'height':900})
            page.route('**/*',lambda route:(requests.append(route.request.url),route.abort()))
            page.set_content(html)
            assert page.locator('.ac-message').count()==8
            for index,message in enumerate(content['messages'],1):
                assert page.locator(f'[data-required="text-{index}"]').inner_text()==message['text']
                assert page.locator(f'[data-required="sender-{index}"]').inner_text()==('You' if index%2 else 'Orin')
            assert page.locator('input,textarea,button,form,a[href],iframe').count()==0
            assert page.locator('.desktop-browser-toolbar,.desktop-address').count()==0
            assert page.locator('.desktop-window-bar strong').inner_text()=='Assistant'
            colors=page.evaluate('''() => {
                const lum = color => color.match(/[\\d.]+/g).slice(0,3).map(Number).map(x => { x /= 255; return x <= .04045 ? x / 12.92 : ((x + .055)/1.055)**2.4 }).reduce((n,x,i)=>n+x*[.2126,.7152,.0722][i],0);
                return [...document.querySelectorAll('.ac-message p,.ac-message time,.ac-message strong,.ac-header-persona')].map(el=>{
                    let parent=el;let background='rgba(0, 0, 0, 0)';
                    while(parent && background==='rgba(0, 0, 0, 0)'){background=getComputedStyle(parent).backgroundColor;parent=parent.parentElement;}
                    const a=lum(getComputedStyle(el).color),b=lum(background);
                    return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
                });
            }''')
            assert min(colors)>=4.5,colors
            assert requests==[]
        finally:
            browser.close()
