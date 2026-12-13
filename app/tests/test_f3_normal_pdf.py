from pathlib import Path
import json
import re

import pytest
from pypdf import PdfReader

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Content, FakerOptions, Plan, Request
from synthdoc.decisions import Decisions
from synthdoc.engine import Engine
from synthdoc.pdf import digest, render_pdf
from test_contracts import settings_data


def pdf_engine(tmp_path):
    data=dict(settings_data(tmp_path),native_library_dir=str(Path('.runtime/pdf/lib').resolve()))
    return Engine(Settings.model_validate(data),FakeBackend())


def test_normal_pdf_saves_policy_time_and_invented_mailbox(tmp_path):
    engine=pdf_engine(tmp_path)
    request=Request(topic='Archive note',target_words=80,layout='document')
    run_id=engine.submit(request)
    first=engine.store.run(run_id)['time_presentation']
    version=engine.execute(run_id)['documents'][0]
    assert version['status']=='pending_human_review',version['issues']
    assert version['content']['presentation_policy_version']==2
    assert version['content']['time_presentation']==first
    assert first['version']==1 and first['time_zone']=='UTC'
    assert version['identity']['address_policy_version']==2
    assert re.findall(r'[a-z]+',version['identity']['name'].lower())[0] in version['identity']['email'].split('@')[0]
    assert '.example' not in version['identity']['email']
    assert dict(PdfReader(version['pdf_path']).metadata)=={'/Title':version['content']['title']}
    assert not list(Path(engine.settings.accepted_dir).glob('*.pdf'))


def test_explicit_locale_zone_and_capture_use_saved_pdf_context(tmp_path):
    engine=pdf_engine(tmp_path)
    request=Request(topic='Archive note',target_words=80,layout='document',
                    faker=FakerOptions(locale='fr_FR'),time_zone='Europe/Paris',captured_at='2026-11-30T15:40:00+01:00')
    run_id=engine.submit(request)
    context=engine.store.run(run_id)['time_presentation']
    assert context==dict(version=1,locale='fr_FR',time_zone='Europe/Paris',captured_at='2026-11-30T15:40:00+01:00')
    version=engine.execute(run_id)['documents'][0]
    assert version['status']=='pending_human_review',version['issues']
    assert version['content']['time_presentation']==context
    assert engine.router.backend.calls[1]['payload']['time_presentation']==context


def test_planner_locale_update_keeps_capture_instant_and_updates_context(tmp_path):
    engine=pdf_engine(tmp_path)
    engine.router.backend.responses['Plan'].append(dict(brief='Archive note',constraints=[],complexity='simple',
                                                       request_updates={'faker':{'locale':'fr_FR'}}))
    run_id=engine.submit(Request(topic='Archive note',target_words=80,layout='document'))
    first=engine.store.run(run_id)['time_presentation']
    version=engine.execute(run_id)['documents'][0]
    updated=version['content']['time_presentation']
    assert version['status']=='pending_human_review',version['issues']
    assert updated['locale']=='fr_FR'
    assert updated['captured_at']==first['captured_at']
    assert engine.store.run(run_id)['time_presentation']==updated


def test_normal_pdf_preflight_conflict_is_internal_only(tmp_path):
    engine=pdf_engine(tmp_path)
    with pytest.raises(ValueError,match='origin cue'):
        engine.submit(Request(topic='Archive note',prompt='Create a PDF archive note. Body: This document is synthetic.'))
    records=list((Path(engine.settings.data_dir)/'policy_conflicts').glob('*.json'))
    assert len(records)==1
    audit=json.loads(records[0].read_text())
    assert audit['stage']=='normal_pdf_preflight'
    assert audit['presentation_policy_version']==2
    assert audit['external_io'] is False
    assert not list(Path(engine.settings.data_dir).rglob('*.pdf'))


def test_invalid_capture_context_records_conflict_before_creating_run(tmp_path):
    engine=pdf_engine(tmp_path)
    request=Request(topic='Archive note',captured_at='2026-03-08T02:30:00',time_zone='America/Los_Angeles')
    with pytest.raises(ValueError,match='does not exist'):
        engine.submit(request)
    assert engine.store.db.execute('SELECT COUNT(*) FROM runs').fetchone()[0]==0
    assert engine.router.backend.calls==[]
    conflicts=list((Path(engine.settings.data_dir)/'policy_conflicts').glob('*.json'))
    assert len(conflicts)==1
    assert json.loads(conflicts[0].read_text())['stage']=='normal_pdf_preflight'


def test_prompted_pdf_capture_cannot_be_dropped_before_model_calls(tmp_path):
    engine=pdf_engine(tmp_path)
    request=Request(topic='Archive note',prompt='Use time zone Europe/Paris and capture at 2026-11-30T15:40:00+01:00')
    with pytest.raises(ValueError,match='time zone was omitted'):
        engine.submit(request)
    assert engine.store.db.execute('SELECT COUNT(*) FROM runs').fetchone()[0]==0
    assert engine.router.backend.calls==[]


def test_normal_pdf_template_formats_saved_iso_without_changing_content(tmp_path):
    templates=tmp_path/'templates'
    templates.mkdir()
    (templates/'style.css').write_text('body { font-size: 12pt; }')
    (templates/'document.html').write_text('''<!doctype html><html><head><meta charset="utf-8"><title>{{ content.title }}</title><style>{{ stylesheet | safe }}</style></head><body><h1>{{ content.title }}</h1><time>{{ format_time('2026-11-30T14:40:00Z', 'datetime') }}</time>{% for paragraph in content.paragraphs %}<p>{{ paragraph }}</p>{% endfor %}</body></html>''')
    data=dict(settings_data(tmp_path),native_library_dir=str(Path('.runtime/pdf/lib').resolve()),templates_dir=str(templates))
    engine=Engine(Settings.model_validate(data),FakeBackend())
    request=Request(topic='Archive note',target_words=80,layout='document',presentation_policy_version=2,
                    faker=FakerOptions(locale='fr_FR'),time_zone='Europe/Paris',captured_at='2026-11-30T15:40:00+01:00')
    version=engine.execute(engine.submit(request))['documents'][0]
    assert version['status']=='pending_human_review',version['issues']
    visible=' '.join(page.extract_text() or '' for page in PdfReader(version['pdf_path']).pages)
    assert '30 nov. 2026' in visible and '15:40' in visible
    assert '2026-11-30T14:40:00Z' not in visible
    assert version['content']['time_presentation']['captured_at']=='2026-11-30T15:40:00+01:00'


def test_default_pdf_corrects_raw_iso_prose_without_changing_event_meaning(tmp_path):
    engine=pdf_engine(tmp_path)
    raw='The archive opened at 2026-11-30T07:55:00Z with the reading room prepared.'
    natural='The archive opened on November 29, 2026 at 11:55 PM with the reading room prepared.'
    engine.router.backend.responses['Content'].append(dict(title='Archive opening',paragraphs=[raw]))
    engine.router.backend.responses['Content'].append(dict(title='Archive opening',paragraphs=[natural]))
    request=Request(topic='Archive opening',layout='document',target_words=len(natural.split()),
                    time_zone='America/Los_Angeles',captured_at='2026-11-30T08:05:00Z')
    version=engine.execute(engine.submit(request))['documents'][0]
    assert version['status']=='pending_human_review',version['issues']
    assert version['attempt']==2
    assert version['content']['paragraphs']==[natural]
    reviews=engine.store.events(version['run_id'],'review')
    assert any(issue['criterion']=='time_presentation' for issue in reviews[0]['issues'])
    visible=' '.join(' '.join(page.extract_text() or '' for page in PdfReader(version['pdf_path']).pages).split())
    assert natural in visible
    assert raw not in visible


def test_persistent_raw_iso_prose_never_reaches_pending_pdf(tmp_path):
    engine=pdf_engine(tmp_path)
    raw='The archive opened at 2026-11-30T07:55:00Z with the reading room prepared.'
    for _ in range(engine.settings.limits.attempts):
        engine.router.backend.responses['Content'].append(dict(title='Archive opening',paragraphs=[raw]))
    request=Request(topic='Archive opening',layout='document',target_words=len(raw.split()),
                    time_zone='America/Los_Angeles',captured_at='2026-11-30T08:05:00Z')
    version=engine.execute(engine.submit(request))['documents'][0]
    assert version['status']=='failed'
    assert version.get('pdf_path') is None
    assert any(issue['criterion']=='time_presentation' for issue in version['issues'])


def test_pdf_html_attribute_guard_blocks_raw_iso(tmp_path):
    templates=tmp_path/'templates'
    templates.mkdir()
    (templates/'style.css').write_text('body { font-size: 12pt; }')
    (templates/'document.html').write_text('''<!doctype html><html><head><meta charset="utf-8"><title>{{ content.title }}</title><style>{{ stylesheet | safe }}</style></head><body><h1>{{ content.title }}</h1>{% for paragraph in content.paragraphs %}<p title="2026-11-30T07:55:00Z">{{ paragraph }}</p>{% endfor %}</body></html>''')
    data=dict(settings_data(tmp_path),native_library_dir=str(Path('.runtime/pdf/lib').resolve()),templates_dir=str(templates))
    engine=Engine(Settings.model_validate(data),FakeBackend())
    request=Request(topic='Archive note',target_words=80,layout='document',
                    time_zone='America/Los_Angeles',captured_at='2026-11-30T08:05:00Z')
    version=engine.execute(engine.submit(request))['documents'][0]
    assert version['status']=='failed'
    assert version.get('pdf_path') is None
    assert 'raw ISO timestamp' in version['issues'][-1]['fix']


def test_tone_revision_keeps_context_and_prior_pdf_decision_bytes(tmp_path):
    engine=pdf_engine(tmp_path)
    first=engine.execute(engine.submit(Request(topic='Archive note',target_words=80,layout='document')))['documents'][0]
    accepted=Decisions(engine).accept(first['document_id'],first['version'])
    prior_pdf=Path(accepted['decision']['accepted_path']).read_bytes()
    prior_hash=digest(first['pdf_path'])
    prior_decision=engine.store.version(first['document_id'],1)['decision']
    revised_run=Decisions(engine).revise(first['document_id'],1,'Use a warmer ending')
    revised=engine.execute(revised_run)['documents'][0]
    assert revised['status']=='pending_human_review',revised['issues']
    assert revised['content']['time_presentation']==first['content']['time_presentation']
    assert revised['identity']['identity_id']==first['identity']['identity_id']
    assert revised['identity']['email']==first['identity']['email']
    assert Path(accepted['decision']['accepted_path']).read_bytes()==prior_pdf
    assert digest(first['pdf_path'])==prior_hash
    assert engine.store.version(first['document_id'],1)['decision']==prior_decision


def test_revision_feedback_time_conflict_is_recorded_before_new_run(tmp_path):
    engine=pdf_engine(tmp_path)
    first=engine.execute(engine.submit(Request(topic='Archive note',target_words=80,layout='document')))['documents'][0]
    before=engine.store.db.execute('SELECT COUNT(*) FROM runs').fetchone()[0]
    with pytest.raises(ValueError,match='time zone was omitted'):
        Decisions(engine).revise(first['document_id'],1,'Use time zone Europe/Paris for the new page')
    assert engine.store.db.execute('SELECT COUNT(*) FROM runs').fetchone()[0]==before
    assert engine.store.version(first['document_id'],1)==first
    conflicts=list((Path(engine.settings.data_dir)/'policy_conflicts').glob('*.json'))
    assert len(conflicts)==1
    assert json.loads(conflicts[0].read_text())['stage']=='normal_pdf_revision_feedback'


def test_legacy_example_pdf_revision_upgrades_only_new_version(tmp_path):
    engine=pdf_engine(tmp_path)
    request=Request(topic='Archive note',target_words=80,layout='document',prompt='The old archive used cedar.example')
    run=engine.store.create_run(request.model_dump(),engine.settings.model_dump())
    old=engine.store.create_version(run['id'])
    content=Content(title='Archive Ledger',paragraphs=['A notice from cedar.example was filed at 2026-11-30T07:55:00Z in the archive.']).model_dump()
    plan=Plan(brief='Preserve the archive note',constraints=[],complexity='simple',clarification='').model_dump()
    identity=dict(identity_id='PERSON_123456',name='Luma Vey',email='luma.vey@example.com',handle='paperfern',organization='Cedar Archive')
    old=engine.store.update_version(old['document_id'],1,phase='reviewed',status='review_passed',
                                    content=content,plan=plan,identity=identity,index=0,issues=[])
    render_pdf(engine.store,engine.settings,old)
    accepted=Decisions(engine).accept(old['document_id'],1)
    old_pdf=Path(accepted['decision']['accepted_path']).read_bytes()
    old_record=engine.store.version(old['document_id'],1)
    with pytest.raises(ValueError,match='origin cue'):
        Decisions(engine).revise(old['document_id'],1,'Use "example" as the title')
    conflicts=list((Path(engine.settings.data_dir)/'policy_conflicts').glob('*.json'))
    assert len(conflicts)==1
    assert json.loads(conflicts[0].read_text())['stage']=='normal_pdf_revision_feedback'
    run_id=Decisions(engine).revise(old['document_id'],1,'Write a fresh archive note without the old address')
    revised=engine.execute(run_id)['documents'][0]
    assert revised['status']=='pending_human_review',revised['issues']
    assert revised['content']['presentation_policy_version']==2
    assert revised['content']['time_presentation']['version']==1
    assert revised['identity']['identity_id']==identity['identity_id']
    assert revised['identity']['handle']==identity['handle']
    assert revised['identity']['address_policy_version']==2
    assert '.example' not in revised['identity']['email']
    assert Path(accepted['decision']['accepted_path']).read_bytes()==old_pdf
    assert engine.store.version(old['document_id'],1)==old_record
