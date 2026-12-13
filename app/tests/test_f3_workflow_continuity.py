import copy
import hashlib
import json
from pathlib import Path

import pytest

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.fixtures import generate_identity
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.presentation_versions import materialize_email_addresses, migrate_revision_request
from synthdoc.time_presentation import make_time_context
from test_contracts import settings_data
from test_f2_time_integration import CAPTURE, SENT, offline_renderer


MAILBOXES=dict(sender='luma.vey@atrium-notes.net',to_1='eren.solm@atrium-notes.net')


def test_explicit_mailbox_prompt_structured_parity_and_no_model_invention(tmp_path):
    prompt='Create a Gmail screenshot. Sender email: luma.vey@atrium-notes.net; to: eren.solm@atrium-notes.net.'
    settings=Settings.model_validate(settings_data(tmp_path))
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='email',platform='gmail',email_addresses=MAILBOXES))
    planned=IntentAgent(settings,backend).plan(prompt)['request']
    structured=Request(category='email',platform='gmail',email_addresses=MAILBOXES,prompt=prompt,presentation_policy_version=2)
    assert planned['email_addresses']==structured.email_addresses
    for values in ({},dict(MAILBOXES,sender='other@atrium-notes.net')):
        backend=FakeBackend()
        backend.responses['IntentSlots'].extend([dict(category='email',platform='gmail',email_addresses=values)]*settings.limits.attempts)
        with pytest.raises(ValueError,match='mailbox'):
            IntentAgent(settings,backend).plan(prompt)
    assert list((Path(settings.data_dir)/'policy_conflicts').glob('*.json'))


@pytest.mark.parametrize('values',[
    {'from':'luma@atrium-notes.net'}, {'to_13':'luma@atrium-notes.net'}, {'sender':'luma@example.com'},
    {'sender':'luma@atrium-notes.net?send=1'},
])
def test_invalid_explicit_mailbox_is_rejected_by_contract(values):
    with pytest.raises(ValueError):
        Request(category='email',platform='gmail',email_addresses=values)


def test_explicit_email_envelope_preserves_identity_roles_and_internal_time(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    job='JOB_F3_MAIL'
    people=[generate_identity(index,job_id=job).model_dump() for index in (1,2)]
    for person,name in zip(people,('Luma Vey','Eren Solm')):
        person['name']=name
    identities=[person['identity_id'] for person in people]
    source=dict(title='Evening notes',paragraphs=['Bring the blue notebooks.'],email=dict(
        sender=dict(name=identities[0],address='old@example.com'),to=[dict(name=identities[1],address='other@example.org')],
        sent_at=SENT,summary='Reading room plans'))
    backend.responses['Content'].append(source)
    workflow=ArtifactWorkflow(settings,backend,offline_renderer)
    result=workflow.run(Request(job_id=job,category='email',platform='gmail',prompt='An evening email',output_formats=['png'],target_words=4,
        captured_at=CAPTURE,email_addresses=MAILBOXES,participants=dict(minimum=2,maximum=2)),require_human_review=True,identity_override=people)
    assert result['status']=='pending_human_review',(result.get('error'),result.get('findings'))
    assert result['content']['email']['sender']==dict(name=identities[0],address=MAILBOXES['sender'])
    assert result['content']['email']['to'][0]['address']==MAILBOXES['to_1']
    assert result['content']['email']['sent_at']==SENT
    assert result['presentation_policy']['explicit_mailbox_roles']==['sender','to_1']
    html=Path(result['artifacts'][0]['path']).with_suffix('.html').read_text()
    assert 'luma.vey@atrium-notes.net' in html and 'example' not in html and SENT not in html
    assert source['email']['sender']['address']=='old@example.com'
    with pytest.raises(ValueError,match='role is missing'):
        materialize_email_addresses(source,{'cc_1':MAILBOXES['sender']})


def test_saved_legacy_revision_migrates_address_preserves_capture_and_old_bytes(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    workflow=ArtifactWorkflow(settings,backend,offline_renderer)
    job='JOB_F3_LEGACY'
    request=Request(job_id=job,category='webpage',platform='article',site_name='Atrium Notes',site_host='notes.atrium.example',page_path='/articles/archive-notes',
        prompt='Create an article. Use browser address: notes.atrium.example/articles/archive-notes.',output_formats=['png'],target_words=4)
    root=workflow._output_root(job)
    root.mkdir(parents=True)
    people=[generate_identity(1,job_id=job).model_dump()]
    content=dict(title='Archive Notes',paragraphs=['The room opens soon.'],webpage=dict(site_name='Atrium Notes',host='notes.atrium.example',path='/articles/archive-notes',url_derivation_version=1,navigation=['Home']))
    output=root/'ART_000001.png'
    artifact=offline_renderer(dict(content,identities=people),'webpage',output,platform='article',surface='desktop_web',language='en',requested_alias='',viewport=(1440,900))
    saved=dict(job_id=job,artifact_id='ART_000001',request=request.model_dump(),status='accepted',content=content,artifacts=[artifact],identities=people,
               scenario=dict(brief='Archive notes',constraints=[],complexity='simple',clarification=''),created_at=CAPTURE,decision=dict(decision='accept',at=CAPTURE))
    record=root/'ART_000001.json'
    record.write_text(json.dumps(saved))
    before={str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in (record,output)}
    backend.responses['Content'].append(copy.deepcopy(content))
    revised=workflow.revise_artifact(job,'ART_000001','Make the tone warmer.')
    assert revised['status']=='pending_human_review',(revised.get('error'),revised.get('findings'))
    assert revised['web_address']['url_derivation_version']==2
    assert revised['web_address']['host']=='atrium-notes.net'
    assert revised['web_address']['path']=='/articles/archive-notes'
    assert revised['time_presentation']==make_time_context('en_US','UTC',CAPTURE)
    assert revised['policy_migration']['changes'][0]['previous']['host']=='notes.atrium.example'
    assert revised['identities'][0]['identity_id']==people[0]['identity_id']
    assert {path:hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in before}==before
    calls=len(backend.calls)
    with pytest.raises(ValueError):
        workflow.revise_artifact(job,'ART_000001','Use browser address: notes.atrium.example/articles/archive-notes.')
    assert len(backend.calls)==calls
    assert {path:hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in before}==before
    assert list((Path(settings.data_dir)/'policy_conflicts').glob('*.json'))


def test_tone_revision_retains_saved_time_context(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    source=dict(title='Archive Notes',paragraphs=['The room opens soon.'],webpage=dict(site_name='Atrium Notes',host='model.example',navigation=['Home']))
    backend.responses['Content'].extend([source,source])
    workflow=ArtifactWorkflow(settings,backend,offline_renderer)
    original=workflow.run(Request(job_id='JOB_F3_TONE',category='webpage',platform='article',prompt='Archive notes',output_formats=['png'],target_words=4),require_human_review=True)
    assert original['status']=='pending_human_review'
    revised=workflow.revise_artifact(original['job_id'],original['artifact_id'],'Make the tone warmer.')
    assert revised['status']=='pending_human_review',(revised.get('error'),revised.get('findings'))
    assert revised['time_presentation']==original['time_presentation']
    assert revised['time_presentation_sources']['captured_at']=='preserved revision context'
    assert revised['identities']==original['identities']


def test_complete_prompt_structured_parity_keeps_site_handle_time_and_content(tmp_path):
    prompt='Create a desktop forum page. Site name: Atrium Notes. Use browser address: atrium-notes.net/threads/archive-notes. Author handle @quietmoss. Screenshot captured at '+CAPTURE+' with time zone America/Los_Angeles and locale fr_FR.'
    explicit=dict(category='webpage',platform='forum_thread',site_name='Atrium Notes',site_host='atrium-notes.net',page_path='/threads/archive-notes',
                  identity_handles={'author':'quietmoss'},captured_at=CAPTURE,time_zone='America/Los_Angeles',target_words=8,output_formats=['png'])
    intent_backend=FakeBackend()
    intent_backend.responses['IntentSlots'].append(dict(explicit,locale='fr_FR'))
    intent_settings=Settings.model_validate(settings_data(tmp_path/'intent'))
    planned=IntentAgent(intent_settings,intent_backend).plan(prompt)['request']
    structured=Request(**explicit,prompt=prompt,faker=dict(locale='fr_FR'),presentation_policy_version=2).model_dump()
    results=[]
    for label,values in (('prompt',planned),('structured',structured)):
        values=dict(values,job_id='JOB_F3_PARITY')
        settings=Settings.model_validate(settings_data(tmp_path/label))
        settings.evaluation.semantic_sample_rate=0
        person=generate_identity(1,job_id=values['job_id']).identity_id
        backend=FakeBackend()
        backend.responses['Content'].append(dict(title='Archive Notes',paragraphs=['The room opens soon.'],webpage=dict(site_name='Other Room',host='old.example',navigation=['Home']),
            messages=[dict(sender=person,text='Bring the blue notebooks.',timestamp=SENT)]))
        result=ArtifactWorkflow(settings,backend,offline_renderer).run(values,require_human_review=True)
        assert result['status']=='pending_human_review',(result.get('error'),result.get('findings'))
        results.append(result)
    assert results[0]['content']==results[1]['content']
    assert results[0]['identities']==results[1]['identities']
    assert results[0]['web_address']['address']=='atrium-notes.net/threads/archive-notes'
    assert results[0]['time_presentation']['locale']=='fr_FR'
    assert results[0]['identities'][0]['handle']=='quietmoss'
    html=[Path(result['artifacts'][0]['path']).with_suffix('.html').read_bytes() for result in results]
    assert html[0]==html[1]


def test_conflicting_revision_date_and_structured_mailbox_fail_before_generation(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    workflow=ArtifactWorkflow(settings,backend,offline_renderer)
    with pytest.raises(ValueError):
        workflow.run(dict(category='email',platform='gmail',prompt='An email',email_addresses={'sender':'unsafe@example.com'}))
    assert not backend.calls
    source=dict(title='Archive Notes',paragraphs=['The room opens soon.'],webpage=dict(site_name='Atrium Notes',host='model.example',navigation=['Home']))
    backend.responses['Content'].append(source)
    original=workflow.run(Request(job_id='JOB_F3_CONFLICT',category='webpage',platform='article',prompt='Archive notes',captured_at=CAPTURE,output_formats=['png'],target_words=4),require_human_review=True)
    assert original['status']=='pending_human_review'
    before=Path(original['ground_truth_path']).read_bytes()
    calls=len(backend.calls)
    with pytest.raises(ValueError,match='capture instant'):
        workflow.revise_artifact(original['job_id'],original['artifact_id'],'Use a screenshot captured at 2026-12-01T08:05:00Z.')
    assert len(backend.calls)==calls and Path(original['ground_truth_path']).read_bytes()==before
    records=[json.loads(path.read_text()) for path in (Path(settings.data_dir)/'policy_conflicts').glob('*.json')]
    assert {record['stage'] for record in records}=={'artifact_request','artifact_revision'}
    assert all(record['presentation_policy_version']==2 and not record['external_io'] for record in records)


def test_real_phone_revision_preserves_accepted_capture_and_identity_mapping(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    job='JOB_F3_PHONE'
    person=generate_identity(1,job_id=job).identity_id
    source=dict(title='Archive plans',messages=[dict(sender=person,text='Bring the blue notebooks.',timestamp=SENT)])
    backend.responses['Content'].extend([source,source])
    workflow=ArtifactWorkflow(settings,backend)
    request=Request(job_id=job,request_version=2,category='messaging',platform='imessage',prompt='A one-sided message',captured_at=CAPTURE,
                    time_zone='America/Los_Angeles',output_formats=['png'],target_words=4,message_count=dict(minimum=1,maximum=1))
    original=workflow.run(request,require_human_review=True)
    assert original['status']=='pending_human_review',(original.get('error'),original.get('findings'))
    accepted=workflow.decide_artifact(job,original['artifact_id'],'accept')
    paths=[Path(accepted['ground_truth_path']),*[Path(item['path']) for item in accepted['artifacts']]]
    before={str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    revised=workflow.revise_artifact(job,original['artifact_id'],'Make the tone warmer.')
    assert revised['status']=='pending_human_review',(revised.get('error'),revised.get('findings'))
    assert revised['content']['messages'][0]['timestamp']==SENT
    assert revised['identities']==original['identities']
    assert revised['time_presentation']==original['time_presentation']
    assert revised['request']['request_version']==2 and revised['presentation_policy_version']==2
    assert {path:hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in before}==before
    assert all(item['pixel_dimensions']==dict(width=1179,height=2556) for item in revised['artifacts'])


def test_named_mailbox_prompt_keeps_explicit_role_mapping(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='email',platform='gmail',email_addresses=MAILBOXES))
    result=IntentAgent(settings,backend).plan('Create a Gmail screenshot from Luma Vey <luma.vey@atrium-notes.net> to Eren Solm <eren.solm@atrium-notes.net>.')
    assert result['request']['email_addresses']==MAILBOXES


def test_legacy_named_email_migrates_known_envelope_without_mutating_source():
    original=dict(job_id='JOB_F3_MAIL_OLD',artifact_id='ART_000001',request=dict(category='email',platform='gmail',prompt='Sender email: luma.vey@example.com'),
        identities=[],content=dict(title='Evening note',email=dict(sender=dict(name='Luma Vey',address='luma.vey@example.com'),to=[dict(name='Eren Solm',address='eren.solm@example.org')],cc=[])))
    before=copy.deepcopy(original)
    values,migration=migrate_revision_request(original)
    assert '.example' not in values['prompt']
    assert values['email_addresses']['sender'].startswith('luma.vey@')
    assert values['email_addresses']['to_1'].startswith('eren.solm@')
    assert len(migration['changes'])==2 and original==before


@pytest.mark.parametrize('override',[
    dict(presentation_policy_version=1),
    dict(captured_at='2026-03-08T02:30:00',time_zone='America/Los_Angeles'),
])
def test_screenshot_policy_and_capture_conflicts_are_audited_before_generation(tmp_path,override):
    settings=Settings.model_validate(settings_data(tmp_path))
    backend=FakeBackend()
    workflow=ArtifactWorkflow(settings,backend,offline_renderer)
    request=Request(category='webpage',platform='article',prompt='Archive notes',output_formats=['png'],**override)
    with pytest.raises(ValueError):
        workflow.run(request)
    assert not backend.calls
    records=[json.loads(path.read_text()) for path in (Path(settings.data_dir)/'policy_conflicts').glob('*.json')]
    assert len(records)==1 and records[0]['stage']=='artifact_preflight'
    assert not list(Path(settings.data_dir).rglob('*.png'))
