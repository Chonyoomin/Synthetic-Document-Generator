import copy
import hashlib

import pytest

from synthdoc.addressing import materialize_web_address, resolve_web_address
from synthdoc.contracts import Content, Request
from synthdoc.rendering import TemplateRegistry
from webpage_helpers import webpage_content


def request(platform='article',**fields):
    return Request(category='webpage',platform=platform,prompt='Reading plans',output_formats=['png'],**fields)


@pytest.mark.parametrize('kind,prefix',[('article','/articles/'),('landing_page','/'),('forum_thread','/threads/'),('support_page','/help/')])
def test_local_webpage_address_matches_visible_title_and_inert_browser_text(kind,prefix):
    raw=webpage_content()
    source=materialize_web_address({key:value for key,value in raw.items() if key!='identities'},request(kind),raw['identities'])
    source['identities']=raw['identities']
    resolved=resolve_web_address(source,'webpage',kind,'desktop_web')
    assert resolved['host']=='atrium-notes.example'
    assert resolved['path']==prefix+('' if kind=='landing_page' else 'evening-archive-plans')
    html,_,_=TemplateRegistry().render_html(source,'webpage',kind,surface='desktop_web')
    assert 'data-required="browser-address">'+resolved['address'] in html
    assert 'href=' not in html
    assert source['title']==raw['title']
    assert Content.model_validate({key:value for key,value in source.items() if key!='identities'}).web_address.address==resolved['address']


def test_explicit_site_and_path_are_authoritative_and_mismatches_fail():
    raw=webpage_content()
    payload={key:value for key,value in raw.items() if key!='identities'}
    chosen=request(site_name='Atrium Notes',site_host='notes.atrium.example',page_path='/articles/evening-archive-plans')
    result=materialize_web_address(payload,chosen,raw['identities'])
    assert result['web_address']['address']=='notes.atrium.example/articles/evening-archive-plans'
    for fields in [dict(site_host='other.example'),dict(page_path='/articles/unrelated-title')]:
        with pytest.raises(ValueError,match='match'):
            materialize_web_address(payload,request(**fields),raw['identities'])
    changed=copy.deepcopy(result)
    changed['title']='A different title'
    with pytest.raises(ValueError,match='match'):
        resolve_web_address(changed,'webpage','article','desktop_web')


@pytest.mark.parametrize('fields',[dict(site_host='https://atrium.example'),dict(page_path='/../outside'),dict(page_path='/articles/test?query=yes'),dict(site_host='\natrium.example'),dict(page_path='/articles/test\n')])
def test_request_rejects_unsafe_address_fields_before_model_calls(fields):
    with pytest.raises(ValueError):
        request(**fields)


def test_legacy_content_and_request_omit_new_address_fields():
    raw=webpage_content()
    parsed=Content.model_validate({key:value for key,value in raw.items() if key!='identities'}).model_dump()
    assert 'web_address' not in parsed and 'path' not in parsed['webpage'] and 'url_derivation_version' not in parsed['webpage']
    assert resolve_web_address(raw,'webpage','article','desktop_web') is None
    assert all(key not in request().model_dump() for key in ('site_name','site_host','page_path'))
    html,_,_=TemplateRegistry().render_html(raw,'webpage','article',surface='desktop_web')
    assert 'data-required="browser-address"' not in html


def test_connected_three_page_workflow_keeps_site_host_and_handle_map(tmp_path):
    from helpers import FakeBackend
    from synthdoc.config import Settings
    from synthdoc.fixtures import generate_identity
    from synthdoc.new_workflow import ArtifactWorkflow
    from test_contracts import settings_data
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    job='JOB_WEB_SERIES'
    people=[generate_identity(index,job_id=job).identity_id for index in (1,2)]
    for index in range(3):
        backend.responses['Content'].append(dict(title=f'Reading plans part {index}',paragraphs=['The room opens soon.'],
            webpage=dict(site_name='Atrium Notes' if index==0 else 'Unrelated Model Site',host='model.example',navigation=['Home']),
            messages=[dict(sender=people[0],text=f'Please bring notes {index}',timestamp=f'2026-11-25T12:0{index*2}:00'),
                      dict(sender=people[1],text=f'I have paper {index}',timestamp=f'2026-11-25T12:0{index*2+1}:00')]))
    def renderer(content,category,path,**options):
        html,spec,version=TemplateRegistry().render_html(content,category,options['platform'],surface='desktop_web')
        assert content['web_address']['address'] in html
        path.write_bytes(b'\x89PNG\r\n\x1a\n'+b'\x00'*24)
        return dict(path=str(path),format='png',synthetic=True,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    template_id=spec.template_id,template_version=version,platform=options['platform'],surface='desktop_web',
                    viewport={'width':1440,'height':900},requested_alias='',web_address=content['web_address'])
    requested=request('forum_thread',job_id=job,quantity=3,participants={'minimum':2,'maximum':2},target_words=12)
    requested.prompt='Three connected discussion pages with the same people'
    results=ArtifactWorkflow(settings,backend,renderer).run_batch(requested,require_human_review=True)
    assert len(results)==3 and all(result['status']=='pending_human_review' for result in results),[(result['status'],result.get('error'),result.get('findings')) for result in results]
    assert all(result['identities']==results[0]['identities'] for result in results)
    assert all(result['web_address']['host']=='atrium-notes.net' for result in results)
    assert all(result['content']['webpage']['site_name']=='Atrium Notes' for result in results)
    assert len({result['web_address']['path'] for result in results})==3
