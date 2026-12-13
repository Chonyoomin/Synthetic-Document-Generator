import hashlib
from pathlib import Path

import pytest
from PIL import Image
from playwright.sync_api import sync_playwright

from yahoo_news_helpers import ARTICLE,COMMENTS,HEADLINE,SOURCE,YahooNewsBackend,yahoo_news_request
from synthdoc.config import Settings
from synthdoc.contracts import Content
from synthdoc.forum_presentation import forum_presentation
from synthdoc.intent_agent import IntentAgent,IntentSlots
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.rendering import TemplateRegistry
from test_contracts import settings_data


def workflow(root,backend=None):
    return ArtifactWorkflow(Settings.model_validate(settings_data(root)),backend or YahooNewsBackend())


def source_from(result):
    return dict(result['content'],identity=result['identity'],identities=result['identities'])


@pytest.mark.parametrize('width,height,theme',[(1440,900,'light'),(1280,800,'light'),(1280,800,'dark')])
def test_actual_yahoo_news_article_comments_counts_and_inert_capture(tmp_path,width,height,theme):
    result=workflow(tmp_path).run(yahoo_news_request(visual_parameters=dict(surface='desktop_web',width=width,height=height,theme=theme)),require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
    assert result['artifacts'][0]['template_id']=='desktop_web__forum__yahoo_news_comments'
    assert Image.open(result['artifacts'][0]['path']).size==(width,height)
    assert result['web_address']['address']=='news.yahoo.com/cedar-circle-opens-a-new-reading-alcove/comments'
    assert 'yahoo_answers' not in result['content']['forum'] and 'qa' not in result['content']['forum']
    source=source_from(result)
    html,_,_=TemplateRegistry().render_html(source,'forum','yahoo_news_comments',surface='desktop_web',theme=theme)
    for text in [HEADLINE,*ARTICLE,*COMMENTS,SOURCE,'Thursday morning','24 reactions','2 comments · 1 reply']:
        assert text in html
    for forbidden in ['PERSON_','2026-11-30T','.example','synthetic','fixture','historical_mode','Best Answer','Chosen by asker','Resolved question','href=','src=','<script','<form','<input','<textarea']:
        assert forbidden not in html
    requests=[]
    with sync_playwright() as p:
        browser=p.chromium.launch()
        context=browser.new_context(viewport=dict(width=width,height=height))
        context.route('**/*',lambda route:(requests.append(route.request.url),route.abort()))
        page=context.new_page();page.set_content(html,wait_until='networkidle')
        assert page.locator('.yn-comment').evaluate_all('(items)=>items.map(item=>item.dataset.messageId)')==['comment_one','reply_one','comment_two']
        assert page.locator('[data-message-id="reply_one"]').get_attribute('data-parent-id')=='comment_one'
        assert page.locator('[data-required="browser-address"]').inner_text()==result['web_address']['address']
        assert page.locator('[data-required="article-comment-count"]').inner_text()=='3 comments'
        assert page.locator('[data-required="comment-count"]').inner_text()=='(3)'
        assert page.locator('[data-required="comment-replies-comment_one"]').inner_text()=='1 reply'
        for mid,count in [('comment_one',7),('reply_one',3),('comment_two',5)]:
            assert page.locator(f'[data-required="comment-reactions-{mid}"]').inner_text()==f'Like · {count}'
        assert page.locator('[data-required="comment-parent-reply_one"]').inner_text().endswith('@'+result['identities'][1]['handle'])
        failures=page.evaluate('''() => {
            const rgb=v=>v.match(/[\\d.]+/g).slice(0,3).map(Number);
            const lum=v=>rgb(v).map(v=>{const c=v/255;return c<=.04045?c/12.92:((c+.055)/1.055)**2.4;}).reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0);
            const failures=[];
            for(const el of document.querySelectorAll('[data-required],.yn-navigation,.yn-sidebar,.yn-header')){
                const w=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);let n;
                while((n=w.nextNode())){
                    if(!n.textContent.trim())continue;
                    let p=n.parentElement,b;
                    while(p){b=getComputedStyle(p).backgroundColor;if(!['transparent','rgba(0, 0, 0, 0)'].includes(b))break;p=p.parentElement;}
                    const f=lum(getComputedStyle(n.parentElement).color),bg=lum(b),ratio=(Math.max(f,bg)+.05)/(Math.min(f,bg)+.05);
                    if(ratio<4.5)failures.push({text:n.textContent.trim(),ratio});
                }
            }
            return failures;
        }''')
        assert not failures,failures
        browser.close()
    assert requests==[]


def test_yahoo_news_prompt_structured_parity_and_replay(tmp_path):
    request=yahoo_news_request(job_id='JOB_NEWS_PARITY')
    backend=YahooNewsBackend()
    backend.responses['IntentSlots'].append({key:value for key,value in request.items() if key in IntentSlots.model_fields})
    plan=IntentAgent(Settings.model_validate(settings_data(tmp_path/'intent')),backend).plan(request['prompt'])
    assert backend.calls[0]['schema']=='IntentSlots'
    results=[]
    for name,values in [('prompt',dict(plan['request'],job_id=request['job_id'])),('structured',request)]:
        runner=workflow(tmp_path/name)
        result=runner.run(values,seed=17,require_human_review=True)
        assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
        paths=[Path(result['artifacts'][0]['path']),Path(result['ground_truth_path'])]
        hashes=[hashlib.sha256(path.read_bytes()).hexdigest() for path in paths]
        calls=len(runner.backend.calls)
        replay=runner.run(values,seed=17,require_human_review=True)
        assert replay['status']=='pending_human_review' and len(runner.backend.calls)==calls
        assert hashes==[hashlib.sha256(path.read_bytes()).hexdigest() for path in paths]
        results.append(result)
    assert results[0]['web_address']==results[1]['web_address']
    assert results[0]['artifacts'][0]['sha256']==results[1]['artifacts'][0]['sha256']


@pytest.mark.parametrize('mutation',[
    lambda d:d['forum'].update(host='answers.yahoo.com'),
    lambda d:d['forum'].update(host='quora.com'),
    lambda d:d['forum'].update(path='/unrelated/comments'),
    lambda d:d['forum'].update(site_name='Yahoo Answers'),
    lambda d:d['forum'].update(author='PERSON_UNKNOWN'),
    lambda d:d['forum'].pop('news'),
    lambda d:d['forum']['news'].update(article_reactions=-1),
    lambda d:d['forum']['news'].update(source_name='Synthetic News Service'),
    lambda d:d['forum']['news'].update(source_name='<img src="https://outside.invalid/a">'),
    lambda d:d.update(paragraphs=[]),
    lambda d:d.update(messages=[]),
    lambda d:d['messages'][0].update(message_id=''),
    lambda d:d['messages'][1].update(timestamp='2026-11-30T17:59:00+00:00'),
    lambda d:d['messages'][2].update(timestamp='2026-11-30T18:01:00+00:00'),
    lambda d:d['messages'][2].update(timestamp='2026-11-30T19:00:00+00:00'),
    lambda d:d['messages'][1].update(parent_id='unknown'),
    lambda d:d['messages'][0].update(text='This article is synthetic.'),
])
def test_invalid_news_metadata_never_reaches_renderer(tmp_path,mutation):
    calls=[];runner=workflow(tmp_path,YahooNewsBackend(mutation));runner.renderer=lambda *a,**k:calls.append(k)
    result=runner.run(yahoo_news_request(),require_human_review=True)
    assert result['status']!='pending_human_review'
    assert calls==[] and not result.get('artifacts')


def test_news_oversize_body_fails_instead_of_clipping(tmp_path):
    runner=workflow(tmp_path,YahooNewsBackend(lambda d:d.update(paragraphs=['A new shelf lines the reading room. '*120])))
    runner.settings.limits.word_tolerance=10
    result=runner.run(yahoo_news_request(target_words=1000),require_human_review=True)
    assert result['status']!='pending_human_review'
    assert 'overflows the requested viewport' in result['error']
    assert not result.get('artifacts')


def test_news_defaults_counts_from_source_and_has_distinct_template(tmp_path):
    runner=workflow(tmp_path,YahooNewsBackend(lambda d:d['forum']['news'].pop('article_reactions')))
    result=runner.run(yahoo_news_request(),require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error')
    context=forum_presentation(source_from(result),'yahoo_news_comments',result['time_presentation'])
    assert context['news']['article_reactions']==0
    assert (context['comment_count'],context['root_count'],context['reply_count'])==(3,2,1)
    registry=TemplateRegistry()
    specs=[registry.resolve('forum',platform,'desktop_web') for platform in ['generic_forum','quora','yahoo_answers','yahoo_news_comments']]
    assert len({spec.html_file for spec in specs})==4
    generic=Content.model_validate(dict(title='Reading circle',paragraphs=['The doors open at noon.'],forum=dict(site_name='Cedar Circle',author='Luma Vey',published_at='2026-11-30T12:00:00+00:00')))
    assert 'news' not in generic.model_dump()['forum']


def test_sample_article_discussion_is_not_an_origin_disclaimer(tmp_path):
    from synthdoc.presentation_policy import cue_in_text
    prose='The workbook includes a sample article about reading rooms.'
    assert not cue_in_text(prose)
    assert not cue_in_text('This is a synthetic resin used to seal the cabinet.')
    assert cue_in_text('This is a synthetic article.')
    assert cue_in_text('This comment is fictional.')
    request=yahoo_news_request()
    request['target_words']+=len(prose.split())-len(ARTICLE[0].split())
    def update(data):
        data['paragraphs']=[prose,ARTICLE[1]]
    result=workflow(tmp_path,YahooNewsBackend(update)).run(request,require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
    html,_,_=TemplateRegistry().render_html(source_from(result),'forum','yahoo_news_comments',surface='desktop_web')
    assert prose in html
