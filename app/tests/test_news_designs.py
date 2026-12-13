import hashlib
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from news_design_helpers import article
from synthdoc.news_designs import PROFILES,news_design_html,render_news_design


@pytest.mark.parametrize('profile',PROFILES)
def test_local_news_profiles_keep_reference_identity_internal(profile):
    source=article();document,expected,meta=news_design_html(source,profile)
    assert meta['design_profile']==profile and meta['template_id'].startswith('news-')
    assert PROFILES[profile][1] in document and meta['web_address']['address'] in document
    assert meta['web_address']['path'].endswith('reading-rooms-plan-a-quieter-evening-schedule')
    for text in [source['title'],source['deck'],source['author'],*source['paragraphs'],*[r['title'] for r in source['related']]]:assert text in expected or any(text in s for s in expected)
    assert all(value not in document.lower() for value in ['npr.org','foxnews.com','bbc.com','washingtonpost.com','data-required','<script','<img','href=','@font-face','http://','https://'])
    assert 'Content-Security-Policy' in document and 'Dec 8, 2026' in document


def test_distinct_trusted_news_compositions_and_neutral_fallback():
    results=[news_design_html(article(),profile) for profile in PROFILES]
    assert len({r[2]['template_id'] for r in results})==5
    assert len({r[2]['template_version'] for r in results})==5
    assert news_design_html(article())[2]['design_profile']=='neutral'
    assert 'broadcast-grid' in results[0][0] and 'hot-topics' in results[1][0]
    assert 'word-blocks' in results[2][0] and 'journal-columns' in results[3][0]
    assert 'editorial-page' in results[4][0]


@pytest.mark.parametrize('old_profile',['npr','fox','bbc','washington_post'])
def test_named_outlet_profiles_are_unavailable(old_profile):
    with pytest.raises(ValueError,match='Unknown local news design profile'):
        news_design_html(article(),old_profile)


@pytest.mark.parametrize('change',[
    {'publisher':'BBC News'},{'host':'unrelated-news.net'},{'path':'/articles/unrelated'},
    {'style':'body{display:none}'},{'paragraphs':[]},{'related':[]},
    {'title':'This article is synthetic.'},
])
def test_news_design_rejects_inconsistent_or_unsafe_inputs(change):
    with pytest.raises(ValueError):news_design_html(dict(article(),**change))


def test_article_text_is_escaped_and_never_treated_as_markup():
    source=article();source['paragraphs'][0]='The note reads <script>alert(1)</script> & stays on paper.'
    document,expected,_=news_design_html(source)
    assert '&lt;script&gt;alert(1)&lt;/script&gt; &amp;' in document
    assert '<script>' not in document and source['paragraphs'][0] in expected
    with pytest.raises(ValueError,match='Unknown'):news_design_html(article(),'unknown')


@pytest.mark.parametrize('profile',PROFILES)
@pytest.mark.parametrize('width,height',[(1440,900),(390,844)])
def test_real_news_design_is_complete_offline_at_desktop_and_narrow(tmp_path,profile,width,height):
    source=article();result=render_news_design(source,tmp_path/'article.html',profile,(width,height))
    path=Path(result['path']);assert hashlib.sha256(path.read_bytes()).hexdigest()==result['sha256']
    assert result['export_validation']['network_requests']==0
    with sync_playwright() as p:
        browser=p.chromium.launch()
        try:
            page=browser.new_page(viewport=dict(width=width,height=height));attempts=[]
            page.route('**/*',lambda route:route.continue_() if route.request.url==path.as_uri() else (attempts.append(route.request.url),route.abort()))
            page.goto(path.as_uri())
            measured=page.evaluate("""() => ({width:document.documentElement.scrollWidth,viewport:innerWidth,title:document.querySelector('h1').innerText,text:document.body.innerText,links:document.querySelectorAll('a,script,form,img').length,paragraphs:[...document.querySelectorAll('.story-body p')].map(e=>({width:e.getBoundingClientRect().width,font:parseFloat(getComputedStyle(e).fontSize)}))})""")
            assert not attempts and measured['links']==0 and measured['width']<=width
            assert measured['title']==source['title']
            assert all(s in measured['text'] for s in [source['deck'],source['author'],source['subheading'],*source['paragraphs'],*[r['summary'] for r in source['related']]])
            assert all(p['font']>=18 and p['width']>=270 for p in measured['paragraphs'])
            page.screenshot(path=str(tmp_path/'page.png'),full_page=True)
        finally:browser.close()


def test_custom_invented_publisher_keeps_visible_initials_and_address_coherent():
    document,_,metadata=news_design_html(dict(article(),publisher='Orin Valley Review'),'world')
    assert '<span>O</span><span>V</span><span>R</span>' in document
    assert 'Luma World Report' not in document and 'orin-valley-review.' in metadata['web_address']['host']


@pytest.mark.parametrize('publisher',[' BBC News ','Fox  News','The Washington Post\u00a0','\tNPR\n','BBC\u00a0News','Fox\u2003News',' washington\tPOST '])
def test_reference_publisher_whitespace_rejects_before_export(tmp_path,publisher):
    target=tmp_path/'rejected'/'article.html'
    with pytest.raises(ValueError,match='Reference publishers must remain internal'):
        render_news_design(dict(article(),publisher=publisher),target,'world',(390,844))
    assert not target.exists() and not list(tmp_path.rglob('*'))


@pytest.mark.parametrize('publisher',[' Orin Valley Review ','Orin  Valley   Review','Orin\u00a0Valley\u00a0Review','\tOrin\u2003Valley\nReview\u00a0'])
def test_invented_publisher_whitespace_canonicalizes_display_initials_and_address(publisher):
    canonical=news_design_html(dict(article(),publisher='Orin Valley Review'),'world')
    assert news_design_html(dict(article(),publisher=publisher),'world')==canonical
    assert '<span>O</span><span>V</span><span>R</span>' in canonical[0]
    assert 'orin-valley-review.' in canonical[2]['web_address']['host']


def test_real_normalized_publisher_export_keeps_exact_canonical_bytes(tmp_path):
    first=render_news_design(dict(article(),publisher=' \tOrin\u00a0 Valley  Review\n'),tmp_path/'padded.html','world',(390,844))
    second=render_news_design(dict(article(),publisher='Orin Valley Review'),tmp_path/'canonical.html','world',(390,844))
    assert first['sha256']==second['sha256'] and first['web_address']==second['web_address']
    assert first['export_validation']['network_requests']==second['export_validation']['network_requests']==0
    with sync_playwright() as p:
        browser=p.chromium.launch()
        try:
            page=browser.new_page(viewport=dict(width=390,height=844));page.goto(Path(first['path']).as_uri())
            assert page.locator('.world-masthead > strong').inner_text()=='Orin Valley Review'
            assert page.locator('.word-blocks').inner_text().split()==['O','V','R']
            assert page.locator('.page-address').inner_text()==first['web_address']['address']
            assert page.evaluate('document.documentElement.scrollWidth')==390
            page.screenshot(path=str(tmp_path/'normalized.png'),full_page=True)
        finally:browser.close()
