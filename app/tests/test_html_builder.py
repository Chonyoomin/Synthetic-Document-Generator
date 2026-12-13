import copy
import hashlib
import json
from pathlib import Path

import pytest

from helpers import FakeBackend
from html_eval_helpers import evaluation
from news_design_helpers import article
from synthdoc.config import Settings
from synthdoc.html_brief import html_brief
from synthdoc.html_builder import HtmlBuilder,validate_draft
from synthdoc.html_workflow import HtmlWorkflow
from test_contracts import settings_data


def request(profile='world',formats=None,width=1440):
    return dict(category='webpage',platform='article',prompt='Create an article about neighborhood reading rooms.',topic='Reading-room opening hours',
        output_formats=formats or ['html'],html_options=dict(design_reference=profile,purpose='Explain a new timetable',content_constraints=['Invent every person'],visual_priorities=['Readable columns']),
        visual_parameters=dict(surface='desktop_web',width=width,height=900))


def draft(profile='world'):
    value=article();value['publisher']='Orin Valley Review'
    return dict(design=dict(profile=profile,rationale='A restrained editorial column and distinct masthead'),article=value)


def backend_for(value):
    backend=FakeBackend();backend.responses['HtmlDraft'].append(value);backend.responses['HtmlEvaluation'].append(evaluation())
    return backend


@pytest.mark.parametrize('profile',['broadcast','network','world','journal','neutral'])
def test_builder_uses_generator_backend_with_complete_authoritative_brief(tmp_path,profile):
    settings=Settings.model_validate(settings_data(tmp_path));brief=html_brief(request(profile,['pdf','html','png'])).model_dump()
    backend=backend_for(draft(profile));result=HtmlBuilder(settings,backend)(brief)
    call=backend.calls[0]
    assert call['schema']=='HtmlDraft' and call['payload']['html_brief']==brief
    assert call['model']==settings.models[settings.profiles['balanced'].generator.normal.model].model
    assert result['design']['profile']==profile and result['article']['publisher']=='Orin Valley Review'
    assert result['content'] is None


@pytest.mark.parametrize('mutation',[
    lambda d:d.update(html='<script>fetch("https://outside.invalid")</script>'),
    lambda d:d['article'].update(title='<img src="https://outside.invalid/a">'),
    lambda d:d['article'].update(publisher='  B B C  '.replace('B B C','BBC')),
    lambda d:d['article'].update(author='Alexandria Ocasio-Cortez'),
    lambda d:d['article'].update(paragraphs=['The article is synthetic.','A second paragraph.']),
    lambda d:d['article'].update(related=[]),
    lambda d:d['article'].update(published_at='tomorrow'),
    lambda d:d['design'].update(profile='network'),
])
def test_builder_invalid_or_known_source_draft_quarantines_before_render(tmp_path,monkeypatch,mutation):
    import synthdoc.html_workflow as module
    value=draft();mutation(value);backend=backend_for(value)
    def forbidden(*args):raise AssertionError('Invalid model draft reached rendering')
    monkeypatch.setattr(module,'prepare_html_draft',forbidden)
    settings=Settings.model_validate(settings_data(tmp_path));result=HtmlWorkflow(settings,backend=backend).run(request())
    assert result['status']=='quarantined' and result['artifacts']==[] and result['error']
    assert result['trace']==['html_brief',*(['html_builder']*settings.limits.attempts)]
    assert result['attempts'][-1]['findings']
    assert not list(tmp_path.rglob('*.html')) and not Path(settings.accepted_dir).exists()


def test_builder_context_limit_precedes_model_call(tmp_path):
    data=settings_data(tmp_path);data['limits']={'context_chars':100};settings=Settings.model_validate(data);backend=backend_for(draft())
    with pytest.raises(ValueError,match='context or token budget'):HtmlBuilder(settings,backend)(html_brief(request()).model_dump())
    assert backend.calls==[]


@pytest.mark.parametrize('width',[1440,1280])
def test_real_builder_source_waits_for_eval_and_is_offline_utf8(tmp_path,width):
    settings=Settings.model_validate(settings_data(tmp_path));backend=backend_for(draft())
    result=HtmlWorkflow(settings,backend=backend).run(request(width=width))
    assert result['status']=='pending_human_review',result.get('error')
    assert result['artifacts'] and result['trace']==['html_brief','html_builder','html_render','html_eval','html_export_plan']
    source=result['source'];raw=Path(source['path']).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==source['sha256']
    assert 'Content-Security-Policy' in raw.decode() and 'Orin Valley Review' in raw.decode()
    assert source['validation']['network_requests']==0 and source['validation']['required_text_count']>0
    from synthdoc.html_export import validate_export_file
    narrow=validate_export_file(Path(source['path']),source['expected'],390,844)
    assert narrow['network_requests']==0 and narrow['required_text_count']>0
    assert not Path(settings.accepted_dir).exists() and not (Path(result['directory'])/'drafts').exists()


def test_one_source_mixed_exports_order_hashes_pdf_metadata_and_escape(tmp_path):
    from pypdf import PdfReader
    value=draft();value['article']['title']='Reading & lending: a < b'
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=1;backend=backend_for(value)
    result=HtmlWorkflow(settings,backend=backend,evaluator=lambda b,d:evaluation()).run(request(formats=['pdf','html','png']))
    assert result['status']=='pending_human_review',result.get('error')
    assert [row['format'] for row in result['artifacts']]==['pdf','html','png']
    assert {row['source_binding'] for row in result['artifacts']}=={result['source_binding']}
    assert {row['source_sha256'] for row in result['artifacts']}=={result['source']['render_sha256']}
    for row in result['artifacts']:assert hashlib.sha256(Path(row['path']).read_bytes()).hexdigest()==row['sha256']
    html=Path(next(item['path'] for item in result['artifacts'] if item['format']=='html')).read_text()
    assert 'Reading &amp; lending: a &lt; b' in html
    reader=PdfReader(result['artifacts'][0]['path'])
    assert dict(reader.metadata)=={'/Title':value['article']['title']} and reader.xmp_metadata is None
    assert not Path(settings.accepted_dir).exists()
    saved=json.loads(Path(result['record_path']).read_text());assert saved['artifacts']==result['artifacts']


def test_export_failure_removes_all_siblings_and_leaves_no_pending_result(tmp_path,monkeypatch):
    import synthdoc.html_rendering as module
    def fail(*args):raise ValueError('Injected later format failure')
    monkeypatch.setattr(module,'render_source_format',fail)
    settings=Settings.model_validate(settings_data(tmp_path))
    result=HtmlWorkflow(settings,backend=backend_for(draft()),evaluator=lambda b,d:evaluation()).run(request(formats=['html','png']))
    assert result['status']=='quarantined' and result['artifacts']==[]
    directory=Path(result['attempt_directory'])
    assert not (directory/'drafts').exists() and not list(directory.glob('.exports-*'))
    assert not Path(settings.accepted_dir).exists()


def test_eval_rejection_and_source_tamper_never_export(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=1
    def tamper(brief,value):
        source=next((Path(settings.data_dir)/'html_jobs').glob('*/attempt-*/source/source.html'))
        source.write_text('changed')
        return evaluation()
    result=HtmlWorkflow(settings,backend=backend_for(draft()),evaluator=tamper).run(request())
    assert result['status']=='quarantined' and 'changed during evaluation' in result['error'] and result['artifacts']==[]
    result=HtmlWorkflow(settings,backend=backend_for(draft()),evaluator=lambda b,d:evaluation(False)).run(request())
    assert result['status']=='quarantined' and result['evaluation']['findings']==evaluation(False)['findings'] and result['artifacts']==[]


def platform_draft(category):
    people=[dict(identity_id='PERSON_000001',name='Luma Vey',handle='lumavale'),dict(identity_id='PERSON_000002',name='Eren Solm',handle='erenleaf')]
    if category=='email':
        from email_helpers import email_content
        content=json.loads(json.dumps(email_content()).replace('example.com','orinvalley.org').replace('example.org','orinvalley.org').replace('example.net','orinvalley.org'))
    else:
        content=dict(title='Reading-room arrangements',paragraphs=['The small alcove will stay open for the evening gathering.'],messages=[
            dict(message_id='opening',sender='PERSON_000001',text='The blue notebooks are beside the lending desk.',timestamp='2026-12-08T16:00:00+00:00'),
            dict(message_id='reply',sender='PERSON_000002',text='I will bring the shelf labels when the room opens.',timestamp='2026-12-08T16:02:00+00:00')])
        if category=='forum':
            content['forum']=dict(platform='generic_forum',site_name='Orin Valley Circle',context='Reading room',author='PERSON_000001',published_at='2026-12-08T15:55:00+00:00')
            content['messages'][1]['parent_id']='opening'
    return dict(design=dict(profile='neutral',rationale='Retain the requested platform composition'),content=content,identities=people)


@pytest.mark.parametrize('category,platform,surface',[
    ('email','gmail','desktop_web'),('forum','generic_forum','desktop_web'),('messaging','discord','desktop_app'),('messaging','whatsapp','mobile'),
])
def test_existing_platform_html_uses_its_own_template_and_one_source(tmp_path,category,platform,surface):
    values=dict(category=category,platform=platform,prompt='Create the reading-room update.',output_formats=['html','png'],
                visual_parameters=dict(surface=surface),html_options={'design_reference':'neutral'})
    if category=='messaging':values['message_count']={'minimum':2,'maximum':2}
    if surface=='mobile':values['visual_parameters']['device_profile']='android_gesture'
    settings=Settings.model_validate(settings_data(tmp_path))
    result=HtmlWorkflow(settings,backend=backend_for(platform_draft(category)),evaluator=lambda b,d:evaluation()).run(values)
    assert result['status']=='pending_human_review',result.get('error')
    assert [row['format'] for row in result['artifacts']]==['html','png']
    assert not result['source']['metadata']['template_id'].startswith('news-')
    assert len({row['source_sha256'] for row in result['artifacts']})==1
    html=Path(result['artifacts'][0]['path']).read_text()
    assert 'Eren Solm' in html and '.example' not in html
    if surface=='mobile':
        from synthdoc.phone_review import validate_capture_set
        capture=result;manifest=capture['capture_manifest']['manifest']
        assert manifest['message_count']==2 and manifest['viewport']==dict(width=360,height=800)
        assert set(line['id'] for line in manifest['lines'])=={line for item in capture['artifacts'] if item.get('role')=='capture' for line in item['coverage']}
        assert all(item['pixel_dimensions']==dict(width=1080,height=2400) for item in capture['artifacts'] if item.get('role')=='capture')
        validate_capture_set(capture,Path(capture['capture_manifest']['path']).parent)
    assert not Path(settings.accepted_dir).exists()


def test_default_builder_invokes_existing_langchain_codex_runnable(tmp_path,monkeypatch):
    from synthdoc.codex_backend import CodexBackend
    from synthdoc.routing import Result
    data=settings_data(tmp_path)
    for model in data['models'].values():model['model']='codex:configured-local'
    seen=[]
    def invoke(self,call):
        seen.append(call)
        return Result(draft(),dict(input_tokens=10,output_tokens=20,total_tokens=30))
    monkeypatch.setattr(CodexBackend,'_invoke',invoke)
    brief=html_brief(request()).model_dump()
    result=HtmlBuilder(Settings.model_validate(data))(brief)
    assert result['article']['author']=='Luma Vey'
    assert len(seen)==1 and seen[0]['schema'].__name__=='HtmlDraft'
    assert json.loads(seen[0]['messages'][-1]['content'])['html_brief']==brief


def test_builder_service_failure_is_durable_without_fixture_substitution(tmp_path):
    backend=backend_for(ValueError('Local model unavailable'))
    result=HtmlWorkflow(Settings.model_validate(settings_data(tmp_path)),backend=backend).run(request())
    assert result['status']=='quarantined' and result['artifacts']==[] and result['error']=='Local model unavailable'
    assert len(backend.calls)==1 and not list(tmp_path.rglob('source.html'))


def test_long_phone_uses_one_prepared_source_and_cleans_local_avatars(tmp_path):
    value=platform_draft('messaging')
    base=value['content']['messages']
    value['content']['messages']=[dict(base[index%2],message_id=f'entry-{index}',timestamp=f'2026-12-08T16:{index:02d}:00+00:00',
        text=base[index%2]['text']+' We can compare the labels after everyone has found a seat near the garden window.') for index in range(12)]
    values=dict(category='messaging',platform='whatsapp',prompt='Create a reading-room conversation.',output_formats=['png','html'],
        message_count={'minimum':12,'maximum':12},visual_parameters=dict(surface='mobile',device_profile='android_gesture',profile_pictures=True))
    result=HtmlWorkflow(Settings.model_validate(settings_data(tmp_path)),backend=backend_for(value),evaluator=lambda b,d:evaluation()).run(values)
    assert result['status']=='pending_human_review',result.get('error')
    assert list(dict.fromkeys(row['format'] for row in result['artifacts']))==['png','html']
    capture=result;manifest=capture['capture_manifest']['manifest']
    assert manifest['capture_count']>1 and manifest['message_count']==12
    assert manifest['avatars']['enabled'] and capture['generation_audit']['avatar_cleanup']=='complete'
    assert len({row['source_sha256'] for row in result['artifacts']})==1
    assert set(line['id'] for line in manifest['lines'])=={line for item in capture['artifacts'] if item.get('role')=='capture' for line in item['coverage']}
    assert not list(tmp_path.rglob('av_*'))
    assert '<img' in Path(next(item['path'] for item in result['artifacts'] if item['format']=='html')).read_text()
    assert result['builder_audit']['schema']=='HtmlDraft' and result['builder_audit']['usage']['total_tokens']==50


@pytest.mark.parametrize('category,override',[
    ('article',{'site_name':'BBC News Desk'}),
    ('article',{'site_name':'  BBC\u00a0News   Desk  '}),
    ('article',{'site_host':'bbc.orin-valley-review.org'}),
    ('forum',{'site_name':'BBC News Desk'}),
    ('messaging',{'chat_title':'BBC News Desk'}),
    ('ai_chatbot',{'assistant_persona':{'display_name':'BBC News Desk'}}),
])
def test_effective_request_override_is_rejected_before_source_exposure(tmp_path,monkeypatch,category,override):
    import synthdoc.html_export as exporter
    def forbidden(*args,**kwargs):raise AssertionError('Unsafe effective content reached Chromium')
    monkeypatch.setattr(exporter,'validate_export_file',forbidden)
    if category=='article':values=request();value=draft()
    else:
        kind='messaging' if category=='ai_chatbot' else category
        platform={'forum':'generic_forum','messaging':'discord','ai_chatbot':'ai_chatbot'}[category]
        values=dict(category=kind,platform=platform,prompt='Create a reading-room update.',output_formats=['html'],visual_parameters={'surface':'desktop_web' if category=='forum' else 'desktop_app'})
        if kind=='messaging':values['message_count']={'minimum':2,'maximum':2}
        value=platform_draft(kind)
    values.update(override)
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=1;backend=backend_for(value)
    result=HtmlWorkflow(settings,backend=backend,evaluator=lambda b,d:evaluation()).run(values)
    assert result['status']=='quarantined' and result['artifacts']==[]
    assert 'Reference publishers' in result['error'] or 'not markup' in result['error'],result['error']
    assert result['trace']==['html_brief','html_builder','html_render'] and len(backend.calls)==1
    assert not list(tmp_path.rglob('*.html')) and not list(Path(result['directory']).glob('.source-*'))
    assert not (Path(result['directory'])/'source').exists() and not (Path(result['directory'])/'drafts').exists()
    assert not Path(settings.accepted_dir).exists()


def test_effective_invented_overrides_preserve_authority_escaping_and_address(tmp_path):
    from synthdoc.web_addresses import webpage_address_v2
    value=draft();value['article']['title']='Reading & lending: a < b'
    name='Orin & Vale Review';address=webpage_address_v2(name,value['article']['title'],'article',host='orin-vale-review.org')
    values=dict(request(formats=['html','png']),site_name=name,site_host=address['host'],page_path=address['path'])
    settings=Settings.model_validate(settings_data(tmp_path))
    result=HtmlWorkflow(settings,backend=backend_for(value),evaluator=lambda b,d:evaluation()).run(values)
    assert result['status']=='pending_human_review',result.get('error')
    assert result['source']['metadata']['web_address']==address
    html=Path(result['artifacts'][0]['path']).read_text()
    assert 'Orin &amp; Vale Review' in html and 'Reading &amp; lending: a &lt; b' in html
    assert address['address'] in html and 'Orin Valley Review' not in html
    assert result['source']['validation']['network_requests']==0
    assert all(hashlib.sha256(Path(row['path']).read_bytes()).hexdigest()==row['sha256'] for row in result['artifacts'])


def test_unsafe_site_override_still_rejects_at_request_boundary(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path));backend=backend_for(draft())
    with pytest.raises(ValueError,match='plain text'):
        HtmlWorkflow(settings,backend=backend).run(dict(request(),site_name='Orin <script>Desk</script>'))
    assert not backend.calls and not Path(settings.data_dir).exists()
