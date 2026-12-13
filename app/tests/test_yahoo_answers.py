
import pytest
from PIL import Image
from playwright.sync_api import sync_playwright

from quora_helpers import ANSWER_ONE, ANSWER_TWO, DETAIL, QUESTION, REPLY
from yahoo_answers_helpers import YahooAnswersBackend, yahoo_answers_request
from synthdoc.config import Settings
from synthdoc.contracts import Content, parse_category_request
from synthdoc.historical_forum import DEFAULT_CAPTURE, validate_historical_instant
from synthdoc.intent_agent import IntentAgent, IntentSlots
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.rendering import TemplateRegistry
from test_contracts import settings_data


def workflow(root,backend=None):
    return ArtifactWorkflow(Settings.model_validate(settings_data(root)),backend or YahooAnswersBackend())


def source_from(result):
    return dict(result['content'],identity=result['identity'],identities=result['identities'])


@pytest.mark.parametrize('width,height,theme',[(1440,900,'light'),(1280,800,'light'),(1280,800,'dark')])
def test_actual_historical_question_answers_reply_and_inert_capture(tmp_path,width,height,theme):
    result=workflow(tmp_path).run(yahoo_answers_request(visual_parameters=dict(surface='desktop_web',width=width,height=height,theme=theme)),require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
    assert result['artifacts'][0]['template_id']=='desktop_web__forum__yahoo_answers'
    assert Image.open(result['artifacts'][0]['path']).size==(width,height)
    assert result['web_address']['host']=='answers.yahoo.com'
    assert result['web_address']['path']=='/question/reading-rooms-how-can-we-make-the-reading-room-folders-2a8b9a3f'
    assert result['content']['forum']['yahoo_answers']['historical_mode']=='yahoo_answers_preclosure'
    html,_,_=TemplateRegistry().render_html(source_from(result),'forum','yahoo_answers',surface='desktop_web',theme=theme)
    for text in [QUESTION,DETAIL,ANSWER_ONE,ANSWER_TWO,REPLY,'Thursday morning','2018','Best Answer','Level 4','Level 3']:
        assert text in html
    for forbidden in ['PERSON_','2018-06-12T','.example','synthetic','fixture','historical_mode','preclosure','archive','href=','src=','<script','<form','<input','<textarea','Add question','Post answer']:
        assert forbidden not in html
    requests=[]
    with sync_playwright() as p:
        browser=p.chromium.launch()
        context=browser.new_context(viewport=dict(width=width,height=height))
        context.route('**/*',lambda route:(requests.append(route.request.url),route.abort()))
        page=context.new_page();page.set_content(html,wait_until='networkidle')
        assert page.locator('.ya-answer').count()==2
        assert page.locator('.ya-best').get_attribute('data-message-id')=='answer_one'
        assert page.locator('.ya-reply').get_attribute('data-parent-id')=='answer_one'
        assert page.locator('[data-required="browser-address"]').inner_text()==result['web_address']['address']
        assert page.locator('[data-required="answer-votes-1"]').inner_text()=='↑ 12 helpful votes'
        assert page.locator('[data-required="answer-votes-2"]').inner_text()=='↑ 7 helpful votes'
        assert page.locator('[data-required="reply-parent-comment_one"]').inner_text().endswith('@'+result['identities'][1]['handle'])
        failures=page.evaluate('''() => {
            const rgb = value => value.match(/[\\d.]+/g).slice(0,3).map(Number);
            const lum = value => rgb(value).map(v => {const c=v/255; return c<=.04045?c/12.92:((c+.055)/1.055)**2.4;}).reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0);
            const failures=[];
            for (const el of document.querySelectorAll('[data-required],.ya-nav,.ya-right,.ya-best-label')) {
                const walk=document.createTreeWalker(el,NodeFilter.SHOW_TEXT); let n;
                while ((n=walk.nextNode())) {
                    if (!n.textContent.trim()) continue;
                    let p=n.parentElement,b;
                    while(p) {b=getComputedStyle(p).backgroundColor;if(!['transparent','rgba(0, 0, 0, 0)'].includes(b))break;p=p.parentElement;}
                    const f=lum(getComputedStyle(n.parentElement).color),bg=lum(b),ratio=(Math.max(f,bg)+.05)/(Math.min(f,bg)+.05);
                    if(ratio<4.5)failures.push({text:n.textContent.trim(),ratio});
                }
            }
            return failures;
        }''')
        assert not failures,failures
        browser.close()
    assert requests==[]


def test_prompt_structured_historical_default_parity(tmp_path):
    requested=yahoo_answers_request(captured_at=None)
    backend=YahooAnswersBackend()
    backend.responses['IntentSlots'].append({key:value for key,value in requested.items() if key in IntentSlots.model_fields})
    plan=IntentAgent(Settings.model_validate(settings_data(tmp_path/'intent')),backend).plan(requested['prompt'])
    assert backend.calls[0]['schema']=='IntentSlots'
    results=[]
    for name,request in [('prompt',plan['request']),('structured',requested)]:
        result=workflow(tmp_path/name).run(dict(request,job_id='JOB_YAHOO_PARITY'),seed=31,require_human_review=True)
        assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
        assert result['request'].get('captured_at') is None
        assert result['time_presentation']['captured_at']==DEFAULT_CAPTURE
        results.append(result)
    assert results[0]['web_address']==results[1]['web_address']
    assert results[0]['artifacts'][0]['sha256']==results[1]['artifacts'][0]['sha256']


@pytest.mark.parametrize('capture',['2026-11-30T12:00:00+00:00','2004-12-31T12:00:00+00:00','2021-05-04T00:00:00-04:00'])
def test_current_or_pre_service_capture_rejected_before_models(tmp_path,capture):
    backend=YahooAnswersBackend();calls=[]
    work=workflow(tmp_path,backend);work.renderer=lambda *a,**k:calls.append(k)
    with pytest.raises(ValueError,match='historical capture'):
        work.run(yahoo_answers_request(captured_at=capture))
    assert backend.calls==[] and calls==[]


@pytest.mark.parametrize('mutation',[
    lambda d:d['forum'].update(published_at='2026-11-30T18:00:00+00:00'),
    lambda d:d['messages'][0].update(timestamp='2021-04-20T00:00:00-04:00'),
    lambda d:d['messages'][0].update(timestamp='2018-06-11T14:00:00+00:00'),
    lambda d:d['messages'][1].update(timestamp='2018-06-12T14:00:30+00:00'),
    lambda d:d['forum'].update(host='quora.com'),
    lambda d:d['forum'].update(path='/question/unrelated'),
    lambda d:d['forum'].update(site_name='Yahoo News'),
    lambda d:d['forum'].update(author='PERSON_UNKNOWN'),
    lambda d:d['forum']['yahoo_answers'].update(best_answer_id='comment_one'),
    lambda d:d['forum']['yahoo_answers'].update(answer_levels={'answer_one':4}),
    lambda d:d['forum']['yahoo_answers'].update(historical_mode='live'),
    lambda d:d.update(messages=[]),
    lambda d:d['messages'][0].update(text='This is a synthetic answer.'),
])
def test_invalid_historical_metadata_never_reaches_renderer(tmp_path,mutation):
    calls=[];work=workflow(tmp_path,YahooAnswersBackend(mutation));work.renderer=lambda *a,**k:calls.append(k)
    result=work.run(yahoo_answers_request(),require_human_review=True)
    assert result['status']!='pending_human_review'
    assert calls==[]


def test_direct_renderer_rejects_current_capture_and_retains_historical_readonly_date(tmp_path):
    result=workflow(tmp_path).run(yahoo_answers_request(captured_at='2021-05-01T12:00:00+00:00'),require_human_review=True)
    assert result['status']=='pending_human_review',result
    source=source_from(result)
    source['time_presentation']['captured_at']='2026-11-30T12:00:00+00:00'
    with pytest.raises(ValueError,match='historical capture'):
        TemplateRegistry().render_html(source,'forum','yahoo_answers',surface='desktop_web')
    source.pop('time_presentation')
    html,_,_=TemplateRegistry().render_html(source,'forum','yahoo_answers',surface='desktop_web')
    assert '2018' in html


def test_historical_boundaries_and_unrelated_serialization():
    validate_historical_instant('2021-04-19T23:59:59-04:00')
    validate_historical_instant('2021-05-03T23:59:59-04:00',capture=True)
    generic=Content.model_validate(dict(title='Reading circle',paragraphs=['The doors open at noon.'],forum=dict(site_name='Cedar Circle',author='Luma Vey',published_at='2026-11-30T12:00:00+00:00')))
    assert 'yahoo_answers' not in generic.model_dump()['forum']
    for platform in ['quora','generic_forum']:
        assert parse_category_request(dict(category='forum',platform=platform,prompt='Create a forum page.',captured_at='2026-11-30T12:00:00+00:00')).captured_at.startswith('2026')
    ids=[TemplateRegistry().resolve('forum',p,'desktop_web').template_id for p in ['generic_forum','quora','yahoo_answers']]
    assert len(set(ids))==3


def test_oversize_historical_answer_fails_without_partial_pending(tmp_path):
    runner=workflow(tmp_path,YahooAnswersBackend(lambda d:d['messages'][0].update(text=' '.join(['Keep the folders beside the doorway.']*100))))
    runner.settings.limits.word_tolerance=10
    result=runner.run(yahoo_answers_request(target_words=700),require_human_review=True)
    assert result['status']!='pending_human_review'
    assert not result.get('artifacts')
    assert 'overflows the requested viewport' in result['error']


def test_default_historical_capture_replay_preserves_saved_bytes(tmp_path):
    import hashlib
    from pathlib import Path
    runner=workflow(tmp_path)
    request=yahoo_answers_request(captured_at=None,job_id='JOB_YAHOO_REPLAY')
    first=runner.run(request,require_human_review=True)
    assert first['status']=='pending_human_review',first.get('error')
    paths=[Path(first['artifacts'][0]['path']),Path(first['ground_truth_path'])]
    before={str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    calls=len(runner.backend.calls)
    replay=runner.run(request,require_human_review=True)
    assert replay['status']=='pending_human_review'
    assert len(runner.backend.calls)==calls
    assert {str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}==before


def test_inworld_sample_question_prose_is_not_a_provenance_label(tmp_path):
    from synthdoc.presentation_policy import cue_in_text
    prose='The workbook includes a sample question about shelving.'
    assert not cue_in_text(prose)
    assert not cue_in_text('This is a synthetic resin used to seal the cabinet.')
    assert cue_in_text('This is a synthetic answer.')
    assert cue_in_text('This question is fictional.')
    request=yahoo_answers_request()
    request['target_words']+=len(prose.split())-len(DETAIL.split())
    result=workflow(tmp_path,YahooAnswersBackend(lambda data:data.update(paragraphs=[prose]))).run(request,require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
    html,_,_=TemplateRegistry().render_html(source_from(result),'forum','yahoo_answers',surface='desktop_web')
    assert prose in html
