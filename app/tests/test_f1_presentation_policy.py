import json
from pathlib import Path

import pytest

from helpers import FakeBackend
from synthdoc.addressing import materialize_web_address, resolve_web_address
from synthdoc.config import Settings
from synthdoc.contracts import Content, Request, SyntheticIdentity, WebAddress
from synthdoc.fixtures import generate_identity
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.presentation_policy import cue_in_text, validate_presentation_html, validate_requested_presentation
from synthdoc.rendering import TemplateRegistry, render_local
from synthdoc.web_addresses import invented_email_v2
from test_contracts import settings_data
from webpage_helpers import webpage_content
from email_helpers import email_content


def public_webpage(platform='article'):
    source=webpage_content()
    request=Request(category='webpage',platform=platform,presentation_policy_version=2,prompt='Archive discussion')
    source=materialize_web_address(source,request,source['identities'])
    source['presentation_policy_version']=2
    return source


@pytest.mark.parametrize('text',['An example appears here','Synthetic document','Sample report','This is fictional','AI-generated notes'])
def test_origin_cues_reject_visible_text_and_accessible_attributes(text):
    assert cue_in_text(text)
    with pytest.raises(ValueError,match='origin cue'):
        validate_presentation_html('<div aria-label="'+text+'">Archive notes</div>')


@pytest.mark.parametrize('text',['The sample was collected at noon.','A synthetic resin coats the desk.','The training room closes at six.'])
def test_in_world_terms_are_preserved(text):
    assert not cue_in_text(text)
    validate_presentation_html('<p>'+text+'</p>')


def test_internal_topic_is_not_treated_as_visible_provenance():
    validate_requested_presentation(Request(topic='A fictional story',prompt='Archive notes'))
    with pytest.raises(ValueError,match='literal word'):
        validate_requested_presentation(Request(prompt='Include the literal word example in the title'))


@pytest.mark.parametrize('host',['notes.atrium.example','notes.atrium.test','notes.atrium.invalid','localhost','notes.atrium.org?x=1'])
def test_new_typed_host_rejects_reserved_and_unsafe_input(host):
    with pytest.raises(ValueError):
        Request(category='webpage',platform='article',presentation_policy_version=2,site_host=host)


def test_new_addresses_and_emails_are_versioned_while_legacy_serialization_remains_exact():
    legacy=generate_identity(1,job_id='JOB_POLICY')
    before=legacy.model_dump_json()
    assert SyntheticIdentity.model_validate_json(before).model_dump_json()==before
    assert 'address_policy_version' not in json.loads(before)
    updated=legacy.model_dump()
    updated.update(email=invented_email_v2(legacy.identity_id,'JOB_POLICY',display_name=legacy.name),address_policy_version=2)
    assert 'example' not in SyntheticIdentity.model_validate(updated).email
    assert legacy.email.endswith('@example.com')
    source=public_webpage()
    assert source['web_address']['url_derivation_version']==2
    assert resolve_web_address(source,'webpage','article','desktop_web')==source['web_address']
    assert WebAddress.model_validate(source['web_address']).host.endswith(('.com','.org','.net'))
    Content.model_validate({key:value for key,value in source.items() if key!='identities'})


@pytest.mark.parametrize('platform',['article','landing_page','forum_thread','support_page'])
def test_new_page_browser_text_is_inert_and_has_no_cue(platform):
    source=public_webpage(platform)
    html,_,_=TemplateRegistry().render_html(source,'webpage',platform,surface='desktop_web',marker=True)
    validate_presentation_html(html)
    assert source['web_address']['address'] in html and '.example' not in html
    assert 'href=' not in html and '<iframe' not in html


def test_explicit_prompt_and_structured_public_host_match_and_reserved_prompt_fails(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    backend=FakeBackend()
    values=dict(category='webpage',platform='article',site_name='Atrium Notes',site_host='notes.atrium.org',page_path='/articles/reading-room-plans')
    backend.responses['IntentSlots'].append(values)
    prompt='Create a desktop article for Atrium Notes. Use this exact address: notes.atrium.org/articles/reading-room-plans'
    plan=IntentAgent(settings,backend).plan(prompt)
    structured=Request(prompt=prompt,presentation_policy_version=2,**values)
    assert plan['request']['site_host']==structured.site_host
    assert plan['request']['presentation_policy_version']==2
    with pytest.raises(ValueError):
        IntentAgent(settings,backend).plan(prompt.replace('.org','.example'))
    assert len(backend.calls)==1


def test_new_workflow_rejects_explicit_legacy_host_before_model_calls(tmp_path):
    backend=FakeBackend()
    request=Request(category='webpage',platform='article',prompt='Archive article',site_host='notes.atrium.example')
    with pytest.raises(ValueError):
        ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)),backend).run(request)
    assert backend.calls==[]


@pytest.mark.parametrize('category,platform',[('webpage','article'),('email','gmail')])
def test_real_browser_new_addresses_preserve_visible_text_without_external_requests(tmp_path,category,platform):
    if category=='webpage':
        source=public_webpage()
    else:
        source=email_content()
        source['presentation_policy_version']=2
        parties=[source['email']['sender'],*source['email']['to'],*source['email']['cc'],*[row['sender'] for row in source['email']['inbox']]]
        for party in parties:
            party['address']=invented_email_v2('PERSON_000001','mail-seed','Atrium Notes',display_name=party['name'])
        request=Request(category='email',platform=platform,prompt='Archive email',presentation_policy_version=2)
        source=materialize_web_address(source,request,[dict(name='Luma Vey')])
    output=tmp_path/(category+'.png')
    result=render_local(source,category,output,platform=platform,surface='desktop_web',viewport=(1440,900))
    assert output.is_file() and result['web_address']['url_derivation_version']==2
    assert 'example' not in result['web_address']['address']


def test_new_direct_renderer_rejects_missing_address_before_browser(tmp_path,monkeypatch):
    import synthdoc.rendering as rendering
    source=public_webpage()
    source.pop('web_address')
    source['webpage'].pop('path')
    source['webpage'].pop('url_derivation_version')
    monkeypatch.setattr(rendering,'_browser_render',lambda *args,**kwargs:pytest.fail('Invalid address reached browser'))
    with pytest.raises(ValueError,match='canonical version-2 address'):
        render_local(source,'webpage',tmp_path/'page.png',platform='article',surface='desktop_web')
    assert not (tmp_path/'page.png').exists()


@pytest.mark.parametrize('address',['luma@example.com','luma@atrium.test','mailto:luma@atrium.org','luma@atrium.org?x=1'])
def test_explicit_unsafe_mailbox_is_not_silently_rewritten(address):
    with pytest.raises(ValueError):
        validate_requested_presentation(Request(prompt='Use sender email '+address))


def test_new_workflow_persists_public_identity_addresses_and_revises_origin_cue(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    backend.responses['Content'].extend([
        dict(title='An example',paragraphs=['The room opens soon.'],webpage=dict(site_name='Atrium Notes',host='model.example',navigation=['Home'])),
        dict(title='Reading Room Plans',paragraphs=['The room opens soon.'],webpage=dict(site_name='Atrium Notes',host='model.example',navigation=['Home'])),
    ])
    request=Request(job_id='JOB_PUBLIC_POLICY',category='webpage',platform='article',prompt='Archive article',target_words=4,output_formats=['png'])
    workflow=ArtifactWorkflow(settings,backend)
    result=workflow.run(request,require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error')
    assert result['attempts']==2
    assert result['presentation_policy_version']==2
    assert result['content']['presentation_policy_version']==2
    assert result['identity']['address_policy_version']==2
    assert 'example' not in result['identity']['email']
    assert 'example' not in result['web_address']['address']
    assert result['address_policy']['domain_uniqueness']=='not_verified_offline'
    record=Path(result['ground_truth_path'])
    before=record.read_bytes()
    replay=workflow.run(request,require_human_review=True)
    assert replay['artifacts']==result['artifacts'] and record.read_bytes()==before


def test_new_artifact_pdf_exposes_only_in_world_title_metadata(tmp_path):
    from pypdf import PdfReader
    source=dict(title='Archive Notes',paragraphs=['A sample from the archive was catalogued.'],presentation_policy_version=2)
    output=tmp_path/'notes.pdf'
    render_local(source,'document',output,output_format='pdf',native_library_dir=str(Path('.runtime/pdf/lib').resolve()))
    pdf=PdfReader(output)
    assert dict(pdf.metadata)=={'/Title':'Archive Notes'}
    assert '/Metadata' not in pdf.trailer['/Root']
    assert 'sample from the archive' in pdf.pages[0].extract_text()


def test_saved_legacy_browser_artifact_keeps_bytes_and_decisions_after_template_evolution(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    workflow=ArtifactWorkflow(settings,FakeBackend())
    request=Request(job_id='JOB_LEGACY_HOST',category='webpage',platform='article',prompt='Archive notes',site_host='notes.atrium.example',output_formats=['png'])
    root=workflow._output_root(request.job_id)
    root.mkdir(parents=True)
    source=dict(title='Archive Notes',paragraphs=['The room opens soon.'],webpage=dict(site_name='Atrium Notes',host='notes.atrium.example',navigation=['Home']))
    output=root/'ART_000001.png'
    artifact=render_local(source,'webpage',output,platform='article',surface='desktop_web',viewport=(1440,900))
    artifact['template_version']='0'*16
    record=root/'ART_000001.json'
    saved=dict(job_id=request.job_id,artifact_id='ART_000001',request=request.model_dump(),status='pending_human_review',content=source,artifacts=[artifact],ground_truth_path=str(record.resolve()))
    record.write_text(json.dumps(saved))
    original=output.read_bytes()
    before=record.read_bytes()
    assert workflow.run(request)['status']=='pending_human_review'
    assert record.read_bytes()==before and output.read_bytes()==original
    accepted=workflow.decide_artifact(request.job_id,'ART_000001','accept')
    accepted_path=Path(accepted['artifacts'][0]['path'])
    accepted_record=record.read_bytes()
    assert accepted_path.read_bytes()==original
    assert workflow.decide_artifact(request.job_id,'ART_000001','accept')['decision']==accepted['decision']
    assert record.read_bytes()==accepted_record and accepted_path.read_bytes()==original
    accepted_path.write_bytes(original+b'changed')
    with pytest.raises(ValueError,match='hash'):
        workflow.decide_artifact(request.job_id,'ART_000001','accept')
    assert record.read_bytes()==accepted_record


@pytest.mark.parametrize('handle',['@quietmoss7','"@quietmoss7"',"'@quietmoss7'"])
def test_explicit_quoted_online_handle_is_not_treated_as_an_email(handle):
    validate_requested_presentation(Request(prompt='Use the account '+handle))
