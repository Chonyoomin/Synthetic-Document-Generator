import hashlib
import json
from pathlib import Path

import pytest

from forum_helpers import ForumBackend,forum_request
from m3_phone_helpers import NativeChatBackend,phone_values
from synthdoc.new_workflow import ArtifactWorkflow as CurrentArtifactWorkflow
from synthdoc.package_review import PackageReview
from synthdoc.phone_review import validate_capture_set
from test_package_review import settings_for


class ArtifactWorkflow(CurrentArtifactWorkflow):
    def run(self,*args,**kwargs):return self._run(*args,**kwargs)
    def run_batch(self,*args,**kwargs):return self._run_batch_legacy(*args,**kwargs)


def create(tmp_path,phone=False,formats=None,quantity=1,renderer=None):
    settings=settings_for(tmp_path);settings.limits.word_tolerance=1
    workflow=ArtifactWorkflow(settings,NativeChatBackend() if phone else ForumBackend(),renderer=renderer)
    if phone:
        request=phone_values(12,profile='android_gesture',job_id='JOB_HTML',output_formats=formats or ['html','png'],quantity=quantity,package_connected=quantity>1,visual_parameters=dict(device_profile='android_gesture',profile_pictures=True))
        if quantity>1:
            from datetime import datetime,timedelta
            invoke=workflow.backend.invoke
            def advancing(spec,effort,schema,messages,output_tokens):
                value=invoke(spec,effort,schema,messages,output_tokens)
                if schema.__name__=='Content' and json.loads(messages[-1]['content'])['artifact_index']>1:
                    for row in value.data['messages']:
                        row['text']='Later, '+row['text'][0].lower()+row['text'][1:]
                        row['timestamp']=(datetime.fromisoformat(row['timestamp'])+timedelta(minutes=30)).isoformat()
                return value
            workflow.backend.invoke=advancing
    else:request=forum_request(job_id='JOB_HTML',output_formats=formats or ['html'],quantity=quantity,package_connected=quantity>1)
    result=workflow.run_batch(request) if quantity>1 else workflow.run(request,require_human_review=False)
    values=result if isinstance(result,list) else [result]
    assert all(row['status']=='pending_human_review' for row in values),values
    return workflow,result


@pytest.mark.parametrize('formats',[['html'],['html','png'],['pdf','html']])
def test_actual_html_drafts_accept_exact_bytes_and_repeat(tmp_path,formats):
    workflow,result=create(tmp_path,formats=formats)
    assert [a['format'] for a in result['artifacts']]==formats
    hashes=[a['sha256'] for a in result['artifacts']]
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.*'))
    accepted=workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert accepted['status']=='accepted'
    assert [hashlib.sha256(Path(a['path']).read_bytes()).hexdigest() for a in accepted['artifacts']]==hashes
    assert workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')==accepted
    assert workflow.run(result['request'])['status']=='accepted'


@pytest.mark.parametrize('phone',[False,True])
def test_html_tamper_prevents_all_sibling_acceptance(tmp_path,phone):
    workflow,result=create(tmp_path,phone,formats=['html','png'])
    html=next(a for a in result['artifacts'] if a['format']=='html')
    Path(html['path']).write_text(Path(html['path']).read_text()+'changed')
    with pytest.raises(ValueError):workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.*'))
    assert json.loads(Path(result['ground_truth_path']).read_text())['status']=='pending_human_review'


def test_phone_companion_is_ordered_complete_and_atomically_accepted(tmp_path,monkeypatch):
    workflow,result=create(tmp_path,True)
    manifest=validate_capture_set(result)
    assert manifest['message_count']==12 and manifest['capture_count']>1
    assert result['artifacts'][0]['format']=='html'
    assert {line['id'] for line in manifest['lines']}=={x for a in manifest['artifacts'] if a['role']=='capture' for x in a['coverage']}
    import synthdoc.phone_review as module
    original_copy=module.shutil.copyfile;copied=[]
    def fail_after_companion(source,target):
        copied.append(source)
        if len(copied)==3:raise OSError('interrupted phone copy')
        return original_copy(source,target)
    monkeypatch.setattr(module.shutil,'copyfile',fail_after_companion)
    with pytest.raises(OSError):workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.*'))
    monkeypatch.setattr(module.shutil,'copyfile',original_copy)
    accepted=workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert validate_capture_set(accepted)['capture_count']==manifest['capture_count']
    assert workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')==accepted


@pytest.mark.parametrize('phone',[False,True])
def test_reject_and_revision_keep_prior_html_bytes_and_decision(tmp_path,phone):
    workflow,result=create(tmp_path,phone)
    rejected=workflow.decide_artifact(result['job_id'],result['artifact_id'],'reject','Use a warmer tone.')
    before=Path(result['ground_truth_path']).read_bytes();raw=Path(result['artifacts'][0]['path']).read_bytes()
    revised=workflow.revise_artifact(result['job_id'],result['artifact_id'],'Use a warmer tone.')
    assert revised['status']=='pending_human_review',revised
    assert revised['artifact_id']!=result['artifact_id']
    assert Path(result['ground_truth_path']).read_bytes()==before and Path(result['artifacts'][0]['path']).read_bytes()==raw
    assert rejected['decision']['action']=='reject'


def test_html_package_publishes_exact_set_and_blocks_member_gate(tmp_path):
    workflow,results=create(tmp_path,formats=['png','html'],quantity=2)
    with PackageReview(workflow.settings) as review:
        status=review.status(results[0]['package_id'])
        assert not status['validation_errors'],status
        with pytest.raises(ValueError,match='accept-package'):workflow.decide_artifact(results[0]['job_id'],results[0]['artifact_id'],'accept')
        record=Path(results[1]['ground_truth_path']);raw=record.read_bytes()
        changed=json.loads(raw);changed['unreviewed_change']=True;record.write_text(json.dumps(changed))
        with pytest.raises(ValueError):review.accept(status['package_id'],status['fingerprint'],True)
        assert not list(Path(workflow.settings.accepted_dir).rglob('*.*'))
        record.write_bytes(raw)
        accepted=review.accept(status['package_id'],status['fingerprint'],True)
        files=[p for p in Path(accepted['output_path']).rglob('*') if p.is_file()]
        assert len(files)==4 and sum(p.suffix=='.html' for p in files)==2
        assert sorted(hashlib.sha256(p.read_bytes()).hexdigest() for p in files)==sorted(a['sha256'] for r in results for a in r['artifacts'])
        assert review.accept(status['package_id'],status['fingerprint'],True)==accepted


@pytest.mark.parametrize('phone',[False,True])
def test_updated_local_hash_cannot_replace_durably_reviewed_html(tmp_path,phone):
    workflow,result=create(tmp_path,phone)
    item=next(a for a in result['artifacts'] if a['format']=='html')
    path=Path(item['path']);path.write_text(path.read_text().replace('Reading room','Archive room'))
    item['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    Path(result['ground_truth_path']).write_text(json.dumps(result))
    with pytest.raises(ValueError,match='durable'):workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.*'))


def test_phone_html_package_is_complete_and_has_no_visible_manifest(tmp_path):
    workflow,results=create(tmp_path,True,quantity=2)
    with PackageReview(workflow.settings) as review:
        status=review.status(results[0]['package_id']);assert not status['validation_errors'],status
        html=next(a for a in results[1]['artifacts'] if a['format']=='html');path=Path(html['path']);raw=path.read_bytes()
        path.write_bytes(raw+b'changed')
        with pytest.raises(ValueError):review.accept(status['package_id'],status['fingerprint'],True)
        assert not list(Path(workflow.settings.accepted_dir).rglob('*.*'))
        path.write_bytes(raw)
        approved=review.accept(status['package_id'],status['fingerprint'],True)
        visible=[p for p in Path(approved['output_path']).rglob('*') if p.is_file()]
        assert sum(p.suffix=='.html' for p in visible)==2 and not any(p.suffix=='.json' for p in visible)
        assert len(visible)==sum(len(r['artifacts']) for r in results)
        assert sorted(hashlib.sha256(p.read_bytes()).hexdigest() for p in visible)==sorted(a['sha256'] for r in results for a in r['artifacts'])


def test_html_decision_crash_recovers_once_and_copy_failure_exposes_nothing(tmp_path,monkeypatch):
    import synthdoc.html_review as module
    workflow,result=create(tmp_path,formats=['html','png'])
    copy=module.shutil.copyfile;calls=[]
    def fail_copy(source,target):
        calls.append(source)
        if len(calls)==2:raise OSError('interrupted copy')
        return copy(source,target)
    monkeypatch.setattr(module.shutil,'copyfile',fail_copy)
    with pytest.raises(OSError):workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.*'))
    monkeypatch.setattr(module.shutil,'copyfile',copy)
    commit=module.commit
    monkeypatch.setattr(module,'commit',lambda *args:(_ for _ in ()).throw(RuntimeError('interrupted projection')))
    with pytest.raises(RuntimeError):workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    monkeypatch.setattr(module,'commit',commit)
    resumed=ArtifactWorkflow(workflow.settings,ForumBackend())
    accepted=resumed.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert accepted['status']=='accepted' and len(accepted['artifacts'])==2
    assert resumed.decide_artifact(result['job_id'],result['artifact_id'],'accept')==accepted


def test_phone_html_failure_removes_capture_set_and_draft_files(tmp_path):
    from synthdoc.rendering import render_local
    def failing(*args,**kwargs):
        if kwargs['output_format']=='html':raise ValueError('HTML validation failed')
        return render_local(*args,**kwargs)
    settings=settings_for(tmp_path);settings.limits.word_tolerance=1
    workflow=ArtifactWorkflow(settings,NativeChatBackend(),renderer=failing)
    result=workflow.run(phone_values(12,profile='android_gesture',output_formats=['html','png'],job_id='JOB_FAILURE'))
    assert result['status']=='quarantined' and not result['artifacts'],result
    directory=Path(result['ground_truth_path']).parent
    assert not list(directory.glob('*.capture-set')) and not list(directory.glob('*.html'))
    assert not list(Path(settings.accepted_dir).rglob('*.*'))


def test_html_package_revision_rotates_fingerprint_without_mutating_approval(tmp_path):
    workflow,results=create(tmp_path,quantity=2)
    with PackageReview(workflow.settings) as review:
        status=review.status(results[0]['package_id'])
        accepted=review.accept(status['package_id'],status['fingerprint'],True)
        old={p:Path(p).read_bytes() for r in results for p in [r['ground_truth_path'],r['artifacts'][0]['path']]}
        revised=workflow.revise_artifact(results[0]['job_id'],results[0]['artifact_id'],'Use a warmer tone.')
        assert revised['status']=='pending_human_review',revised
        current=review.status(status['package_id']);assert not current['validation_errors'],current
        assert current['fingerprint']!=status['fingerprint'] and current['history'][0]['decision']==accepted['decision']
        with pytest.raises(ValueError):review.accept(status['package_id'],status['fingerprint'],True)
        assert all(Path(p).read_bytes()==raw for p,raw in old.items())


def test_phone_manifest_rehash_and_missing_companion_cannot_receive_approval(tmp_path):
    workflow,result=create(tmp_path,True)
    record=Path(result['ground_truth_path'])
    manifest=result['capture_manifest']['manifest'];manifest['captured_at']='2026-11-30T18:51:00+00:00'
    path=Path(result['capture_manifest']['path']);path.write_text(json.dumps(manifest))
    result['capture_manifest']['sha256']=hashlib.sha256(path.read_bytes()).hexdigest();record.write_text(json.dumps(result))
    with pytest.raises(ValueError,match='durable'):workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.*'))


def test_interrupted_phone_companion_resumes_without_orphaned_files(tmp_path):
    from synthdoc.rendering import render_local
    settings=settings_for(tmp_path);settings.limits.word_tolerance=1
    request=phone_values(12,profile='android_gesture',output_formats=['html','png'],job_id='JOB_INTERRUPTED')
    def interrupted(*args,**kwargs):
        value=render_local(*args,**kwargs)
        if kwargs['output_format']=='html':raise KeyboardInterrupt('process interrupted')
        return value
    workflow=ArtifactWorkflow(settings,NativeChatBackend(),renderer=interrupted)
    with pytest.raises(KeyboardInterrupt):workflow.run(request)
    directory=Path(settings.data_dir)/'generated'/'JOB_INTERRUPTED'
    assert not list(directory.glob('*.capture-set')) and not list(directory.glob('*.html'))
    resumed=ArtifactWorkflow(settings,NativeChatBackend()).run(request)
    assert resumed['status']=='pending_human_review',resumed
    validate_capture_set(resumed)
    assert not list(directory.glob('*.html-render.json'))


def test_html_inspection_detects_tampering_and_binding_removal(tmp_path,monkeypatch):
    from synthdoc import mcp_backend
    workflow,result=create(tmp_path)
    monkeypatch.setattr('synthdoc.config.load_settings',lambda *args:workflow.settings)
    monkeypatch.setattr(mcp_backend,'config_path',lambda:tmp_path/'unused.yaml')
    assert mcp_backend.inspect_artifact(result['job_id'],result['artifact_id'])['files'][0]['sha256']==result['artifacts'][0]['sha256']
    path=Path(result['artifacts'][0]['path']);path.write_bytes(path.read_bytes()+b'changed')
    with pytest.raises(ValueError,match='changed'):mcp_backend.inspect_artifact(result['job_id'],result['artifact_id'])
    result['run_id']='unrelated';result['request']['output_formats']=['png']
    Path(result['ground_truth_path']).write_text(json.dumps(result))
    with pytest.raises(ValueError,match='durable'):workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')


def test_phone_html_avatar_cleanup_failure_blocks_review_and_recovers(tmp_path,monkeypatch):
    from synthdoc.avatar_stage import AvatarLease
    settings=settings_for(tmp_path);settings.limits.word_tolerance=1
    workflow=ArtifactWorkflow(settings,NativeChatBackend())
    close=AvatarLease.close;calls=[]
    def fail_second(lease):
        calls.append(lease.lease_id);close(lease)
        if len(calls)==2:raise OSError('HTML avatar cleanup acknowledgement failed')
    monkeypatch.setattr(AvatarLease,'close',fail_second)
    request=phone_values(12,profile='android_gesture',output_formats=['png','html'],job_id='JOB_CLEANUP',visual_parameters=dict(device_profile='android_gesture',profile_pictures=True))
    result=workflow.run(request)
    assert result['status']=='cleanup_pending' and not result['artifacts'],result
    assert not list(Path(result['ground_truth_path']).parent.glob('*.capture-set'))
    with pytest.raises(ValueError):workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    monkeypatch.setattr(AvatarLease,'close',close)
    resumed=ArtifactWorkflow(settings,NativeChatBackend()).run(request)
    assert resumed['status']=='quarantined' and resumed['avatar_cleanup']['status']=='complete',resumed
    revised=ArtifactWorkflow(settings,NativeChatBackend()).revise_artifact(result['job_id'],result['artifact_id'],'Render the same reviewed conversation.')
    assert revised['status']=='pending_human_review',revised
    assert not list(Path(settings.accepted_dir).rglob('*.*'))
