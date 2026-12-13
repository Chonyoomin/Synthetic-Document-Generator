import copy
import hashlib
from pathlib import Path

import pytest
from PIL import Image
from playwright.sync_api import sync_playwright

from quora_helpers import ANSWER_ONE, ANSWER_TWO, DETAIL, QUESTION, REPLY, QuoraBackend, quora_request
from synthdoc.config import Settings
from synthdoc.contracts import Content
from synthdoc.intent_agent import IntentAgent, IntentSlots
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.rendering import TemplateRegistry
from test_contracts import settings_data


def workflow(root,backend=None):
    return ArtifactWorkflow(Settings.model_validate(settings_data(root)),backend or QuoraBackend())


def source_from(result):
    return dict(result['content'],identity=result['identity'],identities=result['identities'])


@pytest.mark.parametrize('width,height,theme',[(1440,900,'light'),(1280,800,'light'),(1280,800,'dark')])
def test_actual_quora_question_answers_reply_address_and_local_capture(tmp_path,width,height,theme):
    result=workflow(tmp_path).run(quora_request(visual_parameters=dict(surface='desktop_web',width=width,height=height,theme=theme)),require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
    assert result['artifacts'][0]['template_id']=='desktop_web__forum__quora'
    assert Image.open(result['artifacts'][0]['path']).size==(width,height)
    assert result['web_address']['host']=='quora.com'
    assert result['web_address']['path']=='/how-can-we-make-the-reading-room-folders-easier-to-find'
    source=source_from(result)
    html,_,_=TemplateRegistry().render_html(source,'forum','quora',surface='desktop_web',theme=theme)
    for text in [QUESTION,DETAIL,ANSWER_ONE,ANSWER_TWO,REPLY,'Thursday morning',*result['content']['forum']['qa']['answer_credentials'].values()]:
        assert text in html
    assert html.count('class="q-answer-card"')==2
    assert 'data-message-id="comment_one" data-parent-id="answer_one"' in html
    for forbidden in ['PERSON_','2026-11-30T','.example','synthetic','fixture','href=','src=','<script','<form']:
        assert forbidden not in html
    assert result['web_address']['address'] in html
    requests=[]
    with sync_playwright() as p:
        browser=p.chromium.launch()
        context=browser.new_context(viewport=dict(width=width,height=height))
        context.route('**/*',lambda route:(requests.append(route.request.url),route.abort()))
        page=context.new_page();page.set_content(html,wait_until='networkidle')
        assert page.locator('.q-answer-card').count()==2
        assert page.locator('.q-reply').count()==1
        assert page.locator('[data-required="browser-address"]').inner_text()==result['web_address']['address']
        assert page.locator('[data-required="answer-upvotes-1"]').inner_text()=='↑ Upvote · 12'
        assert page.locator('[data-required="answer-upvotes-2"]').inner_text()=='↑ Upvote · 7'
        assert page.locator('[data-required="reply-parent-comment_one"]').inner_text().endswith('@'+result['identities'][1]['handle'])
        failures = page.evaluate('''() => {
            const rgb = value => value.match(/[\\d.]+/g).slice(0, 3).map(Number);
            const luminance = color => rgb(color).map(value => {
                const channel = value / 255;
                return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
            }).reduce((sum, value, index) => sum + value * [0.2126, 0.7152, 0.0722][index], 0);
            const failures = [];
            for (const required of document.querySelectorAll('[data-required], .q-navigation span')) {
                const walker = document.createTreeWalker(required, NodeFilter.SHOW_TEXT);
                let node;
                while ((node = walker.nextNode())) {
                    if (!node.textContent.trim()) continue;
                    let parent = node.parentElement;
                    let background;
                    while (parent) {
                        background = getComputedStyle(parent).backgroundColor;
                        if (!['transparent', 'rgba(0, 0, 0, 0)'].includes(background)) break;
                        parent = parent.parentElement;
                    }
                    const foreground = luminance(getComputedStyle(node.parentElement).color);
                    const backdrop = luminance(background);
                    const ratio = (Math.max(foreground, backdrop) + 0.05) / (Math.min(foreground, backdrop) + 0.05);
                    if (ratio < 4.5) failures.push({text: node.textContent.trim(), ratio});
                }
            }
            return failures;
        }''')
        assert not failures,failures
        browser.close()
    assert requests==[]


def test_quora_prompt_and_structured_requests_have_identical_outputs(tmp_path):
    requested=quora_request()
    backend=QuoraBackend()
    backend.responses['IntentSlots'].append({key:value for key,value in requested.items() if key in IntentSlots.model_fields})
    plan=IntentAgent(Settings.model_validate(settings_data(tmp_path/'intent')),backend).plan(requested['prompt'])
    assert backend.calls[0]['schema']=='IntentSlots'
    results=[]
    for name,request in [('prompt',plan['request']),('structured',requested)]:
        result=workflow(tmp_path/name).run(dict(request,job_id='JOB_QUORA_PARITY'),seed=31,require_human_review=True)
        assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
        assert result['request']['category']=='forum' and result['request']['platform']=='quora'
        results.append(result)
    assert results[0]['web_address']==results[1]['web_address']
    assert results[0]['artifacts'][0]['sha256']==results[1]['artifacts'][0]['sha256']


@pytest.mark.parametrize('mutation',[
    lambda data:data['forum'].update(host='news.yahoo.com'),
    lambda data:data['forum'].update(path='/question/unrelated-page'),
    lambda data:data['forum'].update(site_name='Willow Nook'),
    lambda data:data['forum'].update(author='PERSON_999999'),
    lambda data:data['forum']['qa'].update(answer_credentials={'comment_one':'Organizes shelves'}),
    lambda data:data.update(messages=[]),
    lambda data:data['forum']['qa']['answer_credentials'].update(answer_one='<img src="https://outside.invalid/x">'),
    lambda data:data['forum']['qa'].update(question_credential='Synthetic training account'),
])
def test_quora_contradictions_rejected_before_renderer(tmp_path,mutation):
    calls=[]
    runner=workflow(tmp_path,QuoraBackend(mutation))
    runner.renderer=lambda *args,**kwargs:calls.append(args)
    result=runner.run(quora_request(),require_human_review=True)
    assert result['status']!='pending_human_review'
    assert not result.get('artifacts') and calls==[]


def test_quora_oversize_text_fails_without_clipping_or_pending_capture(tmp_path):
    runner=workflow(tmp_path,QuoraBackend(lambda data:data['messages'][0].update(text='A complete shelf description. '*120)))
    runner.settings.limits.word_tolerance=10
    result=runner.run(quora_request(target_words=600),require_human_review=True)
    assert result['status']!='pending_human_review'
    assert not result.get('artifacts')
    assert 'overflows the requested viewport' in result['error']


def test_generic_forum_contract_does_not_gain_quora_fields():
    raw=dict(title='Reading room plans',paragraphs=['The room opens soon.'],forum=dict(site_name='Cedar Circle',context='Reading rooms',author='Luma Vey',published_at='2026-11-30T18:00:00+00:00'))
    parsed=Content.model_validate(raw).model_dump()
    assert 'qa' not in parsed['forum']
    assert TemplateRegistry().resolve('forum','quora','desktop_web').html_file!='desktop_forum_thread.html'
