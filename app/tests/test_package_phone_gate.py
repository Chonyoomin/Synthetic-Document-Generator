import hashlib
import json
import shutil
from pathlib import Path

import pytest

from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.phone_review import decide_phone,durable_json,recover_decision,recover_phone_decisions,relocate
from test_package_review import artifact_package,decisions_count
from test_phone_pages import pending


def files(root):
    return {str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in Path(root).rglob('*') if path.is_file()}


@pytest.mark.parametrize('field',['missing','different','empty'])
def test_direct_phone_helper_uses_durable_package_membership_before_copy(tmp_path,field):
    workflow,review,members=artifact_package(tmp_path,True)
    member=members[0]
    path=Path(member['ground_truth_path'])
    record=json.loads(path.read_text())
    if field=='missing':
        record.pop('package_id')
    else:
        record['package_id']='PKG_'+'0'*32 if field=='different' else ''
    durable_json(path,record)
    before=path.read_bytes()
    run=review.store.run(member['run_id'])
    package=review.store.package(member['package_id'])
    for action in [lambda:workflow.decide_artifact(member['job_id'],member['artifact_id'],'accept'),
                   lambda:decide_phone(workflow,member['job_id'],member['artifact_id'],'accept')]:
        with pytest.raises(ValueError,match='accept-package'):
            action()
    assert path.read_bytes()==before
    assert review.store.run(member['run_id'])==run
    assert review.store.package(member['package_id'])==package and decisions_count(review)==0
    assert not files(workflow.settings.accepted_dir) and not files(workflow.settings.output_dir)
    assert not list(path.parent.glob('*.decision.json'))


def journal_for(workflow,member,mode):
    path=Path(member['ground_truth_path'])
    result=json.loads(path.read_text())
    result.pop('package_id',None)
    durable_json(path,result)
    result.update(status='accepted',decision=dict(action='accept',feedback='',manifest_sha256=result['capture_manifest']['sha256'],
                  hashes={item['file']:item['sha256'] for item in result['artifacts']},decided_at='2026-12-01T00:00:00+00:00'))
    journal=path.parent/f".{member['artifact_id']}.decision.json"
    final=None;staging=None
    if mode!='record':
        parent=Path(workflow.settings.accepted_dir)/result['request']['category']
        parent.mkdir(parents=True,exist_ok=True)
        final=parent/f"{member['job_id']}_{member['artifact_id']}"
        staging=parent/'.phone-accept-recovery'
        shutil.copytree(Path(member['capture_manifest']['path']).parent,staging)
        if mode=='prepared':
            result=relocate(result,final)
    data=dict(result=result,final=str(final) if final else None,staging=str(staging) if staging else None)
    if mode=='copying':
        data['phase']='copying'
    durable_json(journal,data)
    return journal,final


@pytest.mark.parametrize('entry',['direct','recovery','startup'])
@pytest.mark.parametrize('mode',['record','prepared','copying'])
def test_package_bound_phone_journal_cannot_commit_or_expose_independent_acceptance(tmp_path,entry,mode):
    workflow,review,members=artifact_package(tmp_path,True)
    member=members[0]
    journal,final=journal_for(workflow,member,mode)
    source=Path(member['ground_truth_path'])
    source_before=source.read_bytes();journal_before=journal.read_bytes()
    accepted_before=files(workflow.settings.accepted_dir)
    run=review.store.run(member['run_id']);package=review.store.package(member['package_id'])
    with pytest.raises(ValueError,match='accept-package'):
        if entry=='direct':
            decide_phone(workflow,member['job_id'],member['artifact_id'],'accept')
        elif entry=='recovery':
            recover_decision(workflow,source.parent,member['artifact_id'])
        else:
            ArtifactWorkflow(workflow.settings,workflow.backend)
    assert source.read_bytes()==source_before and journal.read_bytes()==journal_before
    assert files(workflow.settings.accepted_dir)==accepted_before
    assert final is None or not final.exists()
    assert review.store.run(member['run_id'])==run and review.store.package(member['package_id'])==package
    assert decisions_count(review)==0 and not files(workflow.settings.output_dir)


def test_recovery_rejects_current_or_journal_explicit_membership_mismatch(tmp_path):
    workflow,review,members=artifact_package(tmp_path,True)
    member=members[0]
    journal,final=journal_for(workflow,member,'record')
    source=Path(member['ground_truth_path'])
    for target in ['source','journal']:
        current=json.loads(source.read_text());saved=json.loads(journal.read_text())
        current.pop('package_id',None);saved['result'].pop('package_id',None)
        (current if target=='source' else saved['result'])['package_id']='PKG_'+'0'*32
        durable_json(source,current);durable_json(journal,saved)
        before=(source.read_bytes(),journal.read_bytes())
        with pytest.raises(ValueError,match='membership conflicts'):
            recover_phone_decisions(workflow)
        assert before==(source.read_bytes(),journal.read_bytes())
        assert review.store.run(member['run_id'])['status']=='pending_human_review' and decisions_count(review)==0
    assert not files(workflow.settings.accepted_dir)


def test_independent_pending_phone_journal_cannot_invent_historical_approval(tmp_path):
    workflow,member=pending(tmp_path)
    journal,final=journal_for(workflow,member,'prepared')
    before=Path(member['ground_truth_path']).read_bytes()
    with pytest.raises(ValueError,match='authorization'):
        recover_decision(workflow,journal.parent,member['artifact_id'])
    assert Path(member['ground_truth_path']).read_bytes()==before
    assert not final.exists() and journal.exists()
