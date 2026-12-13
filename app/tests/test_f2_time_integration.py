import copy
import hashlib
import json
import re
import struct
from pathlib import Path

import pytest

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Content, Request
from synthdoc.fixtures import generate_identity
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.phone_profiles import phone_device
from synthdoc.phone_rendering import phone_html
from synthdoc.rendering import TemplateRegistry, render_local
from synthdoc.temporal_context import prepare_time_content, validate_time_html
from synthdoc.time_presentation import make_time_context
from test_contracts import settings_data


CAPTURE='2026-11-30T08:05:00Z'
SENT='2026-11-30T07:55:00Z'


def chat_content():
    return dict(title='Archive plans',paragraphs=['Bring the notebooks.'],presentation_policy_version=2,
                identities=[dict(identity_id='PERSON_000001',name='Luma Vey',username='luma'),dict(identity_id='PERSON_000002',name='Eren Solm',username='eren')],
                messages=[dict(sender='PERSON_000002',text='Meet by the shelf.',timestamp=SENT)])


def offline_renderer(content,category,path,**options):
    html,spec,version=TemplateRegistry().render_html(content,category,options['platform'],surface=options['surface'],language=options['language'])
    path.with_suffix('.html').write_text(html)
    path.write_bytes(b'\x89PNG\r\n\x1a\n'+b'\x00'*8+struct.pack('>II',*options['viewport'])+b'\x00'*8)
    return dict(path=str(path),format='png',synthetic=True,platform=options['platform'],surface=options['surface'],requested_alias=options['requested_alias'],
                viewport=dict(zip(('width','height'),options['viewport'])),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),template_id=spec.template_id,template_version=version,
                time_presentation=content.get('time_presentation'))


def test_desktop_capture_and_timezone_roundtrip_without_changing_legacy_request():
    legacy=Request(category='webpage',platform='article',prompt='Archive note')
    assert 'time_zone' not in legacy.model_dump() and 'captured_at' not in legacy.model_dump()
    current=Request(category='webpage',platform='article',prompt='Archive note',captured_at=CAPTURE,time_zone='America/Los_Angeles')
    assert Request.model_validate(current.model_dump()).model_dump()==current.model_dump()
    assert current.captured_at==CAPTURE
    with pytest.raises(ValueError,match='IANA'):
        Request(category='webpage',platform='article',prompt='Archive note',time_zone='Not/A_Zone')


def test_legacy_content_and_phone_html_stay_on_the_saved_time_branch():
    source=chat_content()
    source.pop('presentation_policy_version')
    before=copy.deepcopy(source)
    html,moment,_,_=phone_html(source,'messaging','imessage',phone_device('iphone_island'),'light','en')
    assert SENT in html and source==before
    assert 'time_presentation' not in Content.model_validate({key:value for key,value in source.items() if key!='identities'}).model_dump()


@pytest.mark.parametrize('locale,zone,expected_clock,expected_message',[
    ('en_US','America/Los_Angeles','12:05','11:55 PM'),
    ('fr_FR','Europe/Paris','09:05','08:55'),
])
def test_phone_timezone_clock_and_message_labels_keep_iso_internal(locale,zone,expected_clock,expected_message):
    source=chat_content()
    source['time_presentation']=make_time_context(locale,zone,CAPTURE)
    before=copy.deepcopy(source)
    html,moment,_,_=phone_html(source,'messaging','imessage',phone_device('iphone_island'),'light','en')
    validate_time_html(html)
    assert expected_clock in html and expected_message in html
    assert SENT not in html and CAPTURE not in html
    assert source==before and source['messages'][0]['timestamp']==SENT
    assert moment==source['time_presentation']['captured_at']


def test_direct_time_fallback_is_content_based_without_fixed_fixture_date():
    source=chat_content()
    first=prepare_time_content(source)
    second=prepare_time_content(source)
    assert first['time_presentation']==second['time_presentation']
    assert first['time_presentation']['captured_at']=='2026-11-30T08:00:00+00:00'
    assert 'time_presentation' not in source
    empty=dict(title='Archive notes',paragraphs=['The room is open.'],presentation_policy_version=2)
    assert prepare_time_content(empty)==empty
    with pytest.raises(ValueError,match='explicit capture'):
        phone_html(empty,'messaging','imessage',phone_device('iphone_island'),'light','en')


@pytest.mark.parametrize('markup',['<p>2026-11-30T07:55:00Z</p>','<time title="2026-11-30T07:55:00Z">Yesterday</time>','<p data-timestamp="2026-11-30 07:55:00">Notes</p>'])
def test_new_html_guard_rejects_iso_in_visible_or_hidden_attributes(markup):
    with pytest.raises(ValueError,match='raw ISO'):
        validate_time_html(markup)


def test_future_content_fails_before_browser_without_changing_explicit_instants(tmp_path,monkeypatch):
    import synthdoc.rendering as rendering
    source=chat_content()
    source['time_presentation']=make_time_context('en_US','UTC','2026-11-30T07:00:00Z')
    before=copy.deepcopy(source)
    monkeypatch.setattr(rendering,'_browser_render',lambda *args,**kwargs:pytest.fail('Future event reached browser'))
    with pytest.raises(ValueError,match='after'):
        render_local(source,'messaging',tmp_path/'chat.png',platform='discord',surface='desktop_app')
    assert source==before and not (tmp_path/'chat.png').exists()


def test_prompt_and_structured_capture_timezone_and_locale_match(tmp_path):
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging',platform='discord',visual_parameters=dict(surface='desktop_app'),captured_at=CAPTURE,time_zone='America/Los_Angeles',locale='fr_FR'))
    prompt='Create a Discord desktop screenshot captured at '+CAPTURE+' with time zone America/Los_Angeles and locale fr_FR.'
    planned=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)['request']
    structured=Request(category='messaging',platform='discord',visual_parameters=dict(surface='desktop_app'),captured_at=CAPTURE,time_zone='America/Los_Angeles',faker=dict(locale='fr_FR'),prompt=prompt)
    assert planned['captured_at']==structured.captured_at
    assert planned['time_zone']==structured.time_zone and planned['faker']['locale']==structured.faker.locale


def test_connected_discussion_retains_canonical_times_and_one_capture_context(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    job='JOB_F2_CONNECTED'
    people=[generate_identity(index,job_id=job).identity_id for index in (1,2)]
    times=[]
    for index in range(3):
        pair=[f'2026-11-30T07:{50+index*2:02d}:00Z',f'2026-11-30T07:{51+index*2:02d}:00Z']
        times.append(pair)
        backend.responses['Content'].append(dict(title=f'Reading plans part {index}',paragraphs=['Bring the notes.'],
            webpage=dict(site_name='Atrium Notes',host='model.example',navigation=['Home']),
            messages=[dict(sender=people[0],text=f'Please bring paper{index}',timestamp=pair[0]),dict(sender=people[1],text=f'I have notes{index}',timestamp=pair[1])]))
    request=Request(category='webpage',platform='forum_thread',job_id=job,quantity=3,output_formats=['png'],prompt='Three connected discussion pages with the same people',participants=dict(minimum=2,maximum=2),target_words=9,
                    captured_at=CAPTURE,time_zone='America/Los_Angeles',faker=dict(locale='en_US'))
    workflow=ArtifactWorkflow(settings,backend,offline_renderer)
    results=workflow.run_batch(request,require_human_review=True)
    assert all(result['status']=='pending_human_review' for result in results),[(result.get('error'),result.get('findings')) for result in results]
    for index,result in enumerate(results):
        assert [message['timestamp'] for message in result['content']['messages']]==times[index]
        assert result['time_presentation']==result['content']['time_presentation']==result['artifacts'][0]['time_presentation']
        assert result['time_presentation']==results[0]['time_presentation']
        assert result['time_presentation_sources']['captured_at']=='request.captured_at'
        html=Path(result['artifacts'][0]['path']).with_suffix('.html').read_text()
        validate_time_html(html)
        assert times[index][0] not in html
    record=Path(results[0]['ground_truth_path'])
    original=record.read_bytes()
    replay_request=Request.model_validate(results[0]['request'])
    assert workflow.run(replay_request,artifact_index=1,require_human_review=True)['content']['time_presentation']==results[0]['time_presentation']
    assert record.read_bytes()==original


def test_new_workflow_default_capture_is_persisted_and_reused_across_correction(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    base=dict(title='Archive Notes',webpage=dict(site_name='Atrium Notes',host='model.example',navigation=['Home']))
    backend.responses['Content'].extend([dict(base,paragraphs=['This document is synthetic.']),dict(base,paragraphs=['The room opens soon.'])])
    result=ArtifactWorkflow(settings,backend,offline_renderer).run(Request(category='webpage',platform='article',prompt='Archive note',target_words=4,output_formats=['png']),require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error')
    generations=[call for call in backend.calls if call['schema']=='Content']
    assert len(generations)==2
    assert generations[0]['payload']['time_presentation']==generations[1]['payload']['time_presentation']==result['time_presentation']
    assert result['time_presentation_sources']['captured_at']=='persisted generation-start instant'
    assert result['time_presentation']['captured_at'].startswith(result['created_at'][:10])


@pytest.mark.parametrize('updates',[{},dict(captured_at='2026-11-30T09:05:00Z',time_zone='America/Los_Angeles'),dict(captured_at=CAPTURE)])
def test_explicit_capture_instant_or_zone_cannot_be_omitted_or_changed(tmp_path,updates):
    backend=FakeBackend()
    backend.responses['IntentSlots'].extend([dict(category='messaging',platform='discord',visual_parameters=dict(surface='desktop_app'),**updates)]*2)
    prompt='Create a Discord screenshot captured at '+CAPTURE+' with time zone America/Los_Angeles.'
    with pytest.raises(ValueError,match='omitted or changed'):
        IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    assert all(call['schema']=='IntentSlots' for call in backend.calls)


@pytest.mark.parametrize('capture,zone,locale',[
    ('2026-11-30','UTC','en_US'),
    ('2026-03-08T02:30:00','America/Los_Angeles','en_US'),
    (CAPTURE,'UTC','de_DE'),
])
def test_new_time_context_validation_fails_before_generation(tmp_path,capture,zone,locale):
    backend=FakeBackend()
    request=Request(category='webpage',platform='article',prompt='Archive page',captured_at=capture,time_zone=zone,faker=dict(locale=locale),output_formats=['png'])
    with pytest.raises(ValueError):
        ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)),backend,offline_renderer).run(request)
    assert not backend.calls


def test_actual_phone_pages_keep_time_context_internal_and_clock_consistent(tmp_path):
    source=chat_content()
    source['time_presentation']=make_time_context('fr_FR','Europe/Paris',CAPTURE)
    result=render_local(source,'messaging',tmp_path/'phone.png',platform='imessage',request_version=2,device_profile='iphone_island')
    manifest=result['capture_manifest']['manifest']
    assert manifest['time_presentation']==source['time_presentation']
    assert manifest['captured_at']==source['time_presentation']['captured_at']
    assert all(item['time_presentation']==source['time_presentation'] for item in result['artifacts'])
    assert source['messages'][0]['timestamp']==SENT
    assert result['artifacts'][0]['pixel_dimensions']==dict(width=1179,height=2556)


def test_typed_record_dates_and_custody_times_participate_in_capture_validation():
    from synthdoc.temporal_context import display_time,validate_content_time
    context=make_time_context('fr_FR','Europe/Paris',CAPTURE)
    source=dict(fields=[dict(label='Collected at',value='2026-11-29')],tables=[dict(table_id='custody',columns=[dict(key='timestamp')],rows=[[SENT]])])
    assert validate_content_time(source,context,record=True)==context
    assert display_time('2026-11-29',context)=='29 nov. 2026'
    source['tables'][0]['rows']=[['2026-11-30T09:00:00Z']]
    with pytest.raises(ValueError,match='after'):
        validate_content_time(source,context,record=True)


def test_saved_f1_policy_two_artifact_without_time_policy_keeps_bytes_and_decisions(tmp_path):
    from synthdoc.addressing import materialize_web_address
    settings=Settings.model_validate(settings_data(tmp_path))
    workflow=ArtifactWorkflow(settings,FakeBackend())
    request=Request(job_id='JOB_F1_LEGACY_TIME',category='webpage',platform='article',prompt='Archive notes',output_formats=['png'],presentation_policy_version=2)
    root=workflow._output_root(request.job_id)
    root.mkdir(parents=True)
    source=dict(title='Archive Notes',paragraphs=['The room opens soon.'],presentation_policy_version=2,webpage=dict(site_name='Atrium Notes',host='model.example',navigation=['Home']))
    source=materialize_web_address(source,request,[])
    output=root/'ART_000001.png'
    artifact=render_local(source,'webpage',output,platform='article',surface='desktop_web',viewport=(1440,900))
    artifact['template_version']='0'*16
    record=root/'ART_000001.json'
    record.write_text(json.dumps(dict(job_id=request.job_id,artifact_id='ART_000001',request=request.model_dump(),status='pending_human_review',content=source,artifacts=[artifact],ground_truth_path=str(record.resolve()))))
    original=output.read_bytes()
    record_before=record.read_bytes()
    assert workflow.run(request)['status']=='pending_human_review'
    assert record.read_bytes()==record_before and output.read_bytes()==original
    accepted=workflow.decide_artifact(request.job_id,'ART_000001','accept')
    accepted_bytes=record.read_bytes()
    assert Path(accepted['artifacts'][0]['path']).read_bytes()==original
    assert workflow.decide_artifact(request.job_id,'ART_000001','accept')['decision']==accepted['decision']
    assert record.read_bytes()==accepted_bytes


def test_in_world_captured_event_prose_is_not_screenshot_metadata():
    from synthdoc.temporal_context import validate_prompt_time
    validate_prompt_time(Request(category='webpage',platform='article',prompt='Write about a photograph captured at 2026-11-30T08:05:00Z. Explain the time zone Europe/Paris in the body.'))


def test_untyped_date_label_preserves_in_world_text():
    source=dict(title='Archive Notes',paragraphs=['Bring the notebooks.'],fields=[dict(label='Date',value='Next Tuesday')],presentation_policy_version=2)
    assert prepare_time_content(source)==source


def test_explicit_timezone_guard_preserves_complete_iana_labels_and_rejects_suffix_omission():
    from synthdoc.temporal_context import validate_prompt_time
    validate_prompt_time(Request(category='webpage',platform='article',prompt='Create a page with time zone Etc/GMT+4.',time_zone='Etc/GMT+4'))
    with pytest.raises(ValueError,match='omitted or changed'):
        validate_prompt_time(Request(category='webpage',platform='article',prompt='Create a page with time zone Europe/Paris?other.',time_zone='Europe/Paris'))


def test_real_phone_workflow_preserves_explicit_offset_in_request_and_internal_event(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    job='JOB_F2_PHONE'
    sender=generate_identity(1,job_id=job).identity_id
    backend.responses['Content'].append(dict(title='Archive plans',paragraphs=['Bring the notebooks.'],messages=[dict(sender=sender,text='Meet by the shelf.',timestamp=SENT)]))
    request=Request(job_id=job,category='messaging',platform='imessage',request_version=2,prompt='One-sided message screenshot captured at '+CAPTURE+' with time zone America/Los_Angeles.',
                    captured_at=CAPTURE,time_zone='America/Los_Angeles',target_words=7,message_count=dict(minimum=1,maximum=1))
    result=ArtifactWorkflow(settings,backend).run(request,require_human_review=True)
    assert result['status']=='pending_human_review',(result.get('error'),result.get('findings'))
    assert result['request']['captured_at']==CAPTURE
    assert result['content']['messages'][0]['timestamp']==SENT
    assert result['time_presentation']['captured_at']=='2026-11-30T00:05:00-08:00'
    assert result['capture_manifest']['manifest']['time_presentation']==result['time_presentation']
    assert result['artifacts'][0]['time_presentation']==result['time_presentation']
