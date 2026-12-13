import hashlib
import json
from pathlib import Path

import pytest

from helpers import FakeBackend
from forum_helpers import ForumBackend,forum_request
from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.decisions import Decisions
from synthdoc.engine import Engine
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.package_review import PackageReview
from test_contracts import settings_data


def settings_for(tmp_path):
    return Settings.model_validate(dict(settings_data(tmp_path),native_library_dir=str(Path('.runtime/pdf/lib').resolve()),output_dir=str(tmp_path/'output')))


def pdf_package(tmp_path):
    settings=settings_for(tmp_path)
    engine=Engine(settings,FakeBackend())
    result=engine.execute(engine.submit(Request(topic='Archive',quantity=2,package_connected=True,target_words=80)))
    assert all(v['status']=='pending_human_review' for v in result['documents']),result
    return engine,PackageReview(settings),result


def artifact_package(tmp_path,phone=False):
    settings=settings_for(tmp_path)
    if phone:
        from datetime import datetime,timedelta
        from m3_phone_helpers import NativeChatBackend,phone_values
        settings.limits.word_tolerance=1
        backend=NativeChatBackend()
        invoke=backend.invoke
        def advancing(spec,effort,schema,messages,output_tokens):
            result=invoke(spec,effort,schema,messages,output_tokens)
            if schema.__name__=='Content' and json.loads(messages[-1]['content'])['artifact_index']>1:
                for row in result.data['messages']:
                    row['text']='Later, '+row['text'][0].lower()+row['text'][1:]
                    row['timestamp']=(datetime.fromisoformat(row['timestamp'])+timedelta(minutes=30)).isoformat()
            return result
        backend.invoke=advancing
        request=phone_values(12,profile='android_gesture',quantity=2,package_connected=True,job_id='JOB_PACKAGE_REVIEW',captured_at='2026-11-30T19:00:00+00:00')
    else:
        backend=ForumBackend()
        request=forum_request(quantity=2,package_connected=True,job_id='JOB_PACKAGE_REVIEW',captured_at='2026-11-30T19:00:00+00:00')
    workflow=ArtifactWorkflow(settings,backend)
    result=workflow.run_batch(request)
    assert len(result)==2 and all(r['status']=='pending_human_review' for r in result),result
    return workflow,PackageReview(settings),result


def decisions_count(review):
    return review.store.db.execute("SELECT COUNT(*) FROM events WHERE kind IN ('decision','package_decision')").fetchone()[0]


def test_pdf_exact_approval_is_idempotent_and_publication_is_complete(tmp_path):
    engine,review,result=pdf_package(tmp_path)
    identifier=result['package']['package_id']
    status=review.status(identifier)
    assert not status['validation_errors'] and status['current_review_states']==['pending_human_review']*2
    assert [m['document_id'] for m in status['members']]==[v['document_id'] for v in result['documents']]
    with pytest.raises(ValueError,match='accept-package'):
        Decisions(engine).accept(result['documents'][0]['document_id'],1)
    for fingerprint,human in [(status['fingerprint'],False),('0'*64,True)]:
        with pytest.raises(ValueError):
            review.accept(identifier,fingerprint,human)
        assert decisions_count(review)==0
    accepted=review.accept(identifier,status['fingerprint'],True)
    assert accepted['status']=='accepted' and not accepted['publication_pending'] and Path(accepted['output_path']).is_dir()
    assert accepted['current_review_states']==['accepted']*2
    assert decisions_count(review)==3
    assert review.accept(identifier,status['fingerprint'],True)==accepted
    assert decisions_count(review)==3
    assert len(list(Path(engine.settings.accepted_dir).rglob('*.pdf')))==2
    assert len(list(Path(accepted['output_path']).glob('*.pdf')))==2
    for version in result['documents']:
        assert Path(version['pdf_path']).is_file()
        assert engine.store.version(version['document_id'],1)['decision']['fingerprint']==status['fingerprint']


@pytest.mark.parametrize('damage',['changed','missing','symlink'])
def test_later_pdf_failure_prevents_all_decisions(tmp_path,damage):
    engine,review,result=pdf_package(tmp_path)
    status=review.status(result['package']['package_id'])
    path=Path(result['documents'][1]['pdf_path'])
    if damage=='changed':
        path.write_bytes(b'%PDF-broken')
    else:
        path.unlink()
        if damage=='symlink':
            path.symlink_to(result['documents'][0]['pdf_path'])
    with pytest.raises(ValueError):
        review.accept(status['package_id'],status['fingerprint'],True)
    assert decisions_count(review)==0
    assert all(engine.store.version(v['document_id'],1)['status']=='pending_human_review' for v in result['documents'])
    assert review.status(status['package_id'])['validation_errors']


@pytest.mark.parametrize('approve_first',[False,True])
def test_pdf_revision_rotates_selection_and_preserves_old_decisions(tmp_path,approve_first):
    engine,review,result=pdf_package(tmp_path)
    original=result['documents'][0]
    identifier=result['package']['package_id']
    first=review.status(identifier)
    if approve_first:
        review.accept(identifier,first['fingerprint'],True)
    else:
        Decisions(engine).reject(original['document_id'],1,'Clarify the ending')
        with pytest.raises(ValueError,match='rejected'):
            review.accept(identifier,first['fingerprint'],True)
    old=engine.store.version(original['document_id'],1)
    raw=Path(old['pdf_path']).read_bytes()
    run=Decisions(engine).revise(original['document_id'],1,'Use clearer wording')
    revised=engine.execute(run)
    assert revised['documents'][0]['status']=='pending_human_review',revised
    current=review.status(identifier)
    assert current['package_version']==2 and current['fingerprint']!=first['fingerprint']
    assert current['members'][0]['version']==2 and current['members'][1]['version']==1
    assert not current['validation_errors'],current
    assert engine.store.version(original['document_id'],1)==old and Path(old['pdf_path']).read_bytes()==raw
    with pytest.raises(ValueError,match='fingerprint'):
        review.accept(identifier,first['fingerprint'],True)
    approved=review.accept(identifier,current['fingerprint'],True)
    assert approved['status']=='accepted' and len(approved['history'])==1
    assert engine.store.version(original['document_id'],1)==old
    assert len(list(Path(approved['output_path']).glob('*.pdf')))==2


@pytest.mark.parametrize('phone',[False,True])
def test_artifact_and_phone_package_approval_is_exact_and_recoverable(tmp_path,monkeypatch,phone):
    workflow,review,results=artifact_package(tmp_path,phone)
    identifier=results[0]['package']['package_id']
    first=review.status(identifier)
    assert not first['validation_errors'],first
    for result in results:
        with pytest.raises(ValueError,match='accept-package'):
            workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    if phone:
        assert all(len(m['files'])>1 and m['capture_manifest']['sha256'] for m in first['members'])
    import synthdoc.package_review as module
    save=module.durable_json
    def fail(path,record):
        raise OSError('Interrupted projection')
    monkeypatch.setattr(module,'durable_json',fail)
    with pytest.raises(OSError,match='Interrupted'):
        review.accept(identifier,first['fingerprint'],True)
    assert decisions_count(review)==3
    assert all(json.loads(Path(r['ground_truth_path']).read_text())['status']=='pending_human_review' for r in results)
    monkeypatch.setattr(module,'durable_json',save)
    reopened=PackageReview(workflow.settings)
    accepted=reopened.accept(identifier,first['fingerprint'],True)
    assert accepted['status']=='accepted' and accepted['current_review_states']==['accepted']*2
    assert decisions_count(reopened)==3
    before={r['ground_truth_path']:Path(r['ground_truth_path']).read_bytes() for r in results}
    assert reopened.accept(identifier,first['fingerprint'],True)==accepted
    assert all(Path(path).read_bytes()==raw for path,raw in before.items())
    assert len(list(Path(accepted['output_path']).rglob('*.png')))==sum(len(r['artifacts']) for r in results)
    assert not list(Path(accepted['output_path']).rglob('*.json'))


def test_phone_manifest_tamper_blocks_every_member(tmp_path):
    workflow,review,results=artifact_package(tmp_path,True)
    first=review.status(results[0]['package']['package_id'])
    path=Path(results[1]['capture_manifest']['path'])
    saved=json.loads(path.read_text())
    saved['artifacts']=saved['artifacts'][:-1]
    path.write_text(json.dumps(saved))
    with pytest.raises(ValueError):
        review.accept(first['package_id'],first['fingerprint'],True)
    assert decisions_count(review)==0
    assert all(json.loads(Path(r['ground_truth_path']).read_text())['status']=='pending_human_review' for r in results)


def test_artifact_revision_after_approval_retains_snapshot_and_rotates_fingerprint(tmp_path):
    workflow,review,results=artifact_package(tmp_path)
    first=review.status(results[0]['package']['package_id'])
    accepted=review.accept(first['package_id'],first['fingerprint'],True)
    old={r['ground_truth_path']:Path(r['ground_truth_path']).read_bytes() for r in results}
    revised=workflow.revise_artifact(results[0]['job_id'],results[0]['artifact_id'],'Use clearer wording')
    assert revised['status']=='pending_human_review',revised
    current=review.status(first['package_id'])
    assert not current['validation_errors'],current
    assert current['package_version']==2 and current['members'][0]['artifact_id']==revised['artifact_id']
    assert current['fingerprint']!=first['fingerprint']
    assert current['history'][0]['decision']==accepted['decision']
    assert all(Path(path).read_bytes()==raw for path,raw in old.items())
    assert review.accept(current['package_id'],current['fingerprint'],True)['status']=='accepted'
    assert all(Path(path).read_bytes()==raw for path,raw in old.items())


def test_concurrent_pdf_approval_records_one_exact_decision(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    engine,review,result=pdf_package(tmp_path)
    status=review.status(result['package']['package_id'])
    def approve(_):
        service=PackageReview(engine.settings)
        try:
            return service.accept(status['package_id'],status['fingerprint'],True)
        finally:
            service.close()
    with ThreadPoolExecutor(max_workers=2) as executor:
        values=list(executor.map(approve,range(2)))
    assert values[0]==values[1] and decisions_count(review)==3


def test_incomplete_duplicate_order_and_cross_package_fingerprints_fail(tmp_path):
    engine,review,result=pdf_package(tmp_path/'first')
    other_engine,other,other_result=pdf_package(tmp_path/'second')
    identifier=result['package']['package_id']
    status=review.status(identifier)
    with pytest.raises(ValueError,match='fingerprint'):
        review.accept(identifier,other.status(other_result['package']['package_id'])['fingerprint'],True)
    saved=review.store.package(identifier)
    for members in [saved['members'][:1],list(reversed(saved['members'])),[saved['members'][0],saved['members'][0]]]:
        damaged=dict(saved,members=members)
        with review.store.transaction():
            review._save(damaged)
        with pytest.raises(ValueError):
            review.accept(identifier,review.status(identifier)['fingerprint'],True)
        assert decisions_count(review)==0
    with review.store.transaction():
        review._save(saved)
    assert not review.status(identifier)['validation_errors']


def test_pending_artifact_rejection_recovery_and_revision_are_versioned(tmp_path,monkeypatch):
    workflow,review,results=artifact_package(tmp_path)
    first=review.status(results[0]['package']['package_id'])
    import synthdoc.package_review as module
    save=module.durable_json
    monkeypatch.setattr(module,'durable_json',lambda *args: (_ for _ in ()).throw(OSError('Interrupted rejection')))
    with pytest.raises(OSError,match='Interrupted'):
        workflow.decide_artifact(results[0]['job_id'],results[0]['artifact_id'],'reject','Clarify wording')
    monkeypatch.setattr(module,'durable_json',save)
    rejected=workflow.decide_artifact(results[0]['job_id'],results[0]['artifact_id'],'reject','Clarify wording')
    old=Path(results[0]['ground_truth_path']).read_bytes()
    assert json.loads(old)['status']=='rejected' and rejected['status']=='rejected'
    with pytest.raises(ValueError,match='rejected'):
        review.accept(first['package_id'],first['fingerprint'],True)
    revised=workflow.revise_artifact(results[0]['job_id'],results[0]['artifact_id'],'Use clearer wording')
    current=review.status(first['package_id'])
    assert revised['status']=='pending_human_review' and current['package_version']==2
    assert Path(results[0]['ground_truth_path']).read_bytes()==old
    assert review.accept(current['package_id'],current['fingerprint'],True)['status']=='accepted'
    assert Path(results[0]['ground_truth_path']).read_bytes()==old


def test_batch_replay_cannot_reset_approved_or_revised_selection(tmp_path):
    workflow,review,results=artifact_package(tmp_path)
    first=review.status(results[0]['package']['package_id'])
    review.accept(first['package_id'],first['fingerprint'],True)
    original_request=first['request']
    before=review.store.package(first['package_id'])
    replay=workflow.run_batch(original_request)
    assert [r['status'] for r in replay]==['accepted']*2
    assert review.store.package(first['package_id'])==before
    revised=workflow.revise_artifact(results[0]['job_id'],results[0]['artifact_id'],'Use clearer wording')
    before=review.store.package(first['package_id'])
    replay=workflow.run_batch(original_request)
    assert [r['artifact_id'] for r in replay]==[revised['artifact_id'],results[1]['artifact_id']]
    assert review.store.package(first['package_id'])==before


def test_approved_artifact_record_tamper_cannot_hide_behind_decision(tmp_path):
    workflow,review,results=artifact_package(tmp_path)
    first=review.status(results[0]['package']['package_id'])
    review.accept(first['package_id'],first['fingerprint'],True)
    path=Path(results[0]['ground_truth_path'])
    data=json.loads(path.read_text())
    data['content']['title']='Changed after approval'
    path.write_text(json.dumps(data))
    assert review.status(first['package_id'])['validation_errors']
    with pytest.raises(ValueError,match='record changed'):
        review.accept(first['package_id'],first['fingerprint'],True)
    assert decisions_count(review)==3


def test_phone_count_revision_keeps_package_through_separate_confirmation(tmp_path):
    workflow,review,results=artifact_package(tmp_path,True)
    first=review.status(results[0]['package']['package_id'])
    before={r['ground_truth_path']:Path(r['ground_truth_path']).read_bytes() for r in results}
    pending=workflow.revise_artifact(results[0]['job_id'],results[0]['artifact_id'],'Use exactly 21 messages')
    assert pending['status']=='confirmation_required'
    assert review.status(first['package_id'])['fingerprint']==first['fingerprint']
    revised=workflow.confirm_count(pending['confirmation_id'],pending['fingerprint'])
    assert revised['status']=='pending_human_review',revised
    assert revised['package_id']==first['package_id'] and len(revised['content']['messages'])==21
    current=review.status(first['package_id'])
    assert current['members'][0]['artifact_id']==revised['artifact_id'] and current['fingerprint']!=first['fingerprint']
    assert all(Path(path).read_bytes()==raw for path,raw in before.items())
    assert workflow.confirm_count(pending['confirmation_id'],pending['fingerprint'])['artifact_id']==revised['artifact_id']


def test_pending_pdf_revision_replaces_only_selected_slot_and_stale_revision_fails(tmp_path):
    engine,review,result=pdf_package(tmp_path)
    first=review.status(result['package']['package_id'])
    source=result['documents'][0]
    before=engine.store.version(source['document_id'],1)
    original=Path(source['pdf_path']).read_bytes()
    decisions=Decisions(engine)
    next_run=decisions.revise(source['document_id'],1,'Use clearer wording')
    stale_run=decisions.revise(source['document_id'],1,'Use concise wording')
    revised=engine.execute(next_run)
    current=review.status(first['package_id'])
    assert current['members'][0]['version']==revised['documents'][0]['version']==2
    assert current['members'][1]==first['members'][1]
    assert engine.store.version(source['document_id'],1)==before and Path(source['pdf_path']).read_bytes()==original
    with pytest.raises(ValueError,match='selection changed'):
        engine.execute(stale_run)
    assert review.status(first['package_id'])==current and decisions_count(review)==0


def test_reused_approved_member_gets_package_audit_without_mutating_old_decision(tmp_path):
    engine,review,result=pdf_package(tmp_path)
    first=review.status(result['package']['package_id'])
    review.accept(first['package_id'],first['fingerprint'],True)
    untouched=engine.store.version(result['documents'][1]['document_id'],1)
    run=Decisions(engine).revise(result['documents'][0]['document_id'],1,'Use clearer wording')
    engine.execute(run)
    current=review.status(first['package_id'])
    accepted=review.accept(first['package_id'],current['fingerprint'],True)
    assert len(accepted['approval_records'])==2 and decisions_count(review)==6
    assert accepted['approval_records'][1]['reused_decision']==untouched['decision']
    assert engine.store.version(untouched['document_id'],1)==untouched
