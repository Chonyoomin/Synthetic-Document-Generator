import pytest
import yaml

from helpers import FakeBackend
from synthdoc.config import Settings,load_request
from synthdoc.contracts import Request,parse_category_request
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.output_format_intent import explicit_html_formats
from synthdoc.phone_profiles import materialize_request_version
from synthdoc.rendering import TemplateRegistry,render_local
from test_contracts import settings_data


@pytest.mark.parametrize('category,platform,surface',[
    ('email','gmail','desktop_web'),('webpage','article','desktop_web'),
    ('forum','generic_forum','desktop_web'),('forum','quora','desktop_web'),
    ('social_media','reddit','desktop_web'),('video_platform','youtube_comments','desktop_web'),
    ('messaging','slack','desktop_app'),('visual_text','sign','mobile'),
])
@pytest.mark.parametrize('formats',[['html'],['html','png'],['png','html'],['pdf','html'],['html','pdf']])
def test_template_backed_contract_preserves_order_and_roundtrip(category,platform,surface,formats):
    if category=='visual_text':platform=''
    request=parse_category_request(dict(category=category,platform=platform,prompt='An invented local view.',output_formats=formats,visual_parameters={'surface':surface}))
    assert request.output_formats==formats
    assert parse_category_request(request.model_dump()).output_formats==formats
    spec=TemplateRegistry().resolve(request.category,request.platform,surface)
    assert all(value in spec.supported_formats for value in formats)


@pytest.mark.parametrize('formats',[['html'],['png','html'],['html','png']])
def test_ai_template_adds_html_without_pdf_or_route_change(formats):
    request=Request(category='messaging',platform='ai_chatbot',prompt='An assistant conversation.',output_formats=formats)
    assert request.output_formats==formats and request.visual_parameters.surface=='desktop_app'
    assert TemplateRegistry().resolve('messaging','ai_chatbot','desktop_app').supported_formats==('png','html')


@pytest.mark.parametrize('formats',[['html'],['html','png'],['png','html']])
@pytest.mark.parametrize('profile',['iphone_island','android_three_button'])
def test_native_phone_html_is_companion_and_preserves_profile_counts_order(tmp_path,formats,profile):
    values=dict(category='messaging',platform='discord',prompt='Create a conversation.',output_formats=formats,
                capture_count=3,message_count={'minimum':12,'maximum':12},quantity=2,
                visual_parameters={'surface':'mobile','device_profile':profile})
    path=tmp_path/'request.yaml';path.write_text(yaml.safe_dump(values))
    request=load_request(path)
    assert request.request_version==2
    assert request.output_formats==formats+([] if 'png' in formats else ['png'])
    assert request.capture_count==3 and request.quantity==2 and request.message_count.maximum==12
    assert request.visual_parameters.device.profile==profile
    assert parse_category_request(request.model_dump()).model_dump()==request.model_dump()


@pytest.mark.parametrize('values',[
    dict(category='document'),dict(category='document',layout='research_paper'),
    dict(category='medical',artifact_type='clinical_note'),dict(category='legal',artifact_type='police_report'),
    dict(category='investigation',artifact_type='evidence_log'),
    dict(category='messaging',platform='ai_chatbot',output_formats=['pdf','html']),
    dict(category='messaging',platform='discord',request_version=2,output_formats=['html','pdf']),
    dict(category='email',platform='gmail',output_formats=['html','html']),
    dict(category='email',platform='gmail',visual_parameters={'surface':'desktop_app'}),
])
def test_unsupported_html_combinations_fail_before_backend_or_renderer(tmp_path,values):
    backend=FakeBackend();rendered=[]
    workflow=ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)),backend,lambda *a,**k:rendered.append(a))
    payload=dict(prompt='Create a local view.',output_formats=['html'])
    payload.update(values)
    with pytest.raises(ValueError):workflow.run(payload)
    assert backend.calls==[] and rendered==[]
    assert not list(tmp_path.rglob('*.html')) and not list(tmp_path.rglob('*.png'))


@pytest.mark.parametrize('prompt,formats',[
    ('Export a desktop Reddit post as HTML.',['html']),
    ('Create a desktop Reddit post. Export to HTML.',['html']),
    ('Create a desktop Reddit post. Save as .html.',['html']),
    ('Create a desktop Reddit post without scripts as HTML.',['html']),
    ('Create a desktop Reddit post with HTML output.',['html']),
    ('Create a desktop Reddit post about archives, and export as HTML.',['html']),
    ('Create a desktop Reddit post as PNG and HTML.',['png','html']),
    ('Create a desktop Reddit post. Export as both HTML and PNG.',['html','png']),
    ('Create a desktop Reddit post. Output formats: [html, png].',['html','png']),
    ('Create a desktop Reddit post. Save as PDF and HTML.',['pdf','html']),
    ('Create a standalone HTML view of an invented discussion.',['html']),
    ('Create a desktop Reddit post with downloadable HTML.',['html']),
])
@pytest.mark.parametrize('extracted',[None,['png'],['html']])
def test_intent_first_materializes_explicit_html_without_model_markup(tmp_path,prompt,formats,extracted):
    backend=FakeBackend();values=dict(category='social_media',platform='reddit',visual_parameters={'surface':'desktop_web'})
    if extracted is not None:values['output_formats']=extracted
    backend.responses['IntentSlots'].append(values)
    result=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    assert result['route']=='html' and result['request']['output_formats']==formats
    assert [call['schema'] for call in backend.calls]==['IntentSlots']
    assert result['request']['prompt']==prompt
    assert not list(tmp_path.rglob('*.html'))


@pytest.mark.parametrize('prompt',[
    'Create a desktop Reddit post about HTML.',
    'Create a desktop Reddit post whose body says "export as HTML".',
    "Create a desktop Reddit post whose body says 'create an HTML page'.",
    'Create a desktop Reddit post whose body says `Output formats: html`.',
    'Create a desktop Reddit post discussing standalone HTML.',
    'Create a desktop Reddit post about how to export as HTML.',
    'Create a desktop Reddit post whose body says export as HTML.',
    'Create a desktop Reddit post. Do not export as HTML.',
    'Create a desktop Reddit post. Never save as HTML.',
    'Create a desktop Reddit post.',
])
def test_html_mention_or_invention_does_not_select_export(tmp_path,prompt):
    assert explicit_html_formats(prompt) is None
    backend=FakeBackend();backend.responses['IntentSlots'].append(dict(category='social_media',platform='reddit',output_formats=['html'],visual_parameters={'surface':'desktop_web'}))
    result=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    assert result['request']['output_formats']==['png']
    assert [call['schema'] for call in backend.calls]==['IntentSlots']


def test_phone_intent_preserves_html_first_and_capture_gate(tmp_path):
    backend=FakeBackend();backend.responses['IntentSlots'].append(dict(category='messaging',platform='discord',capture_count=3,visual_parameters={'device_profile':'iphone_notch'}))
    settings=Settings.model_validate(settings_data(tmp_path))
    result=IntentAgent(settings,backend).plan('Create a Discord phone conversation with 21 messages. Export as HTML.')
    request=Request.model_validate(result['request'])
    assert request.request_version==2 and request.output_formats==['html','png'] and request.capture_count==3
    workflow=ArtifactWorkflow(settings,backend)
    gated=workflow.run(request,require_human_review=True)
    assert gated['status']=='confirmation_required'
    assert [call['schema'] for call in backend.calls]==['IntentSlots']
    assert not list(tmp_path.rglob('*.html')) and not list(tmp_path.rglob('*.png'))


@pytest.mark.parametrize('values,expected',[
    ({'category':'document'},['pdf']),({'category':'email','platform':'gmail'},['png']),
    ({'category':'messaging','platform':'ai_chatbot'},['png']),
    ({'category':'messaging','platform':'discord','request_version':2},['png']),
    ({'category':'medical','artifact_type':'clinical_note'},['pdf']),
])
def test_omitted_formats_and_saved_legacy_serialization_are_unchanged(values,expected):
    request=parse_category_request(dict(prompt='Create a local view.',**values))
    assert request.output_formats==expected
    saved=request.model_dump()
    assert parse_category_request(saved).model_dump()==saved


def test_structured_formats_remain_authoritative_over_prompt(tmp_path):
    path=tmp_path/'request.yaml'
    path.write_text(yaml.safe_dump(dict(category='email',platform='gmail',prompt='Export as HTML.',output_formats=['png'])))
    assert load_request(path).output_formats==['png']


def test_pdf_only_template_cannot_write_html(tmp_path):
    with pytest.raises(ValueError):
        render_local({'title':'Archive'},'document',tmp_path/'view.html',output_format='html')
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('category,artifact_type,prompt',[
    ('document','','Create a document. Export as HTML.'),
    ('medical','clinical_note','Create a clinical note. Export as HTML.'),
])
def test_pdf_only_intent_rejects_before_planning(tmp_path,category,artifact_type,prompt):
    backend=FakeBackend();values=dict(category=category,artifact_type=artifact_type,output_formats=['html'])
    backend.responses['IntentSlots'].extend([values,values])
    with pytest.raises(ValueError):IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    assert backend.calls and all(call['schema']=='IntentSlots' for call in backend.calls)
    assert not list(tmp_path.rglob('*.html'))


def test_contract_eligibility_requires_no_playwright_runtime(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules,'playwright.sync_api',None)
    request=Request(category='email',platform='gmail',prompt='A local inbox.',output_formats=['html','pdf'])
    assert request.output_formats==['html','pdf']
