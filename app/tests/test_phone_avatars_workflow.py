import json
from pathlib import Path

import pytest

from synthdoc.config import Settings
from synthdoc.new_workflow import ArtifactWorkflow
from test_contracts import settings_data
from test_phone_contract import ChatBackend, phone_request


@pytest.mark.parametrize('enabled',[False,True])
def test_phone_avatar_workflow_records_safe_metadata_and_removes_intermediates(tmp_path,enabled):
    workflow=ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)),ChatBackend())
    request=phone_request(visual_parameters=dict(profile_pictures=enabled))
    result=workflow.run(request,require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error')
    manifest=result['capture_manifest']['manifest']
    assert manifest['avatars']['enabled']==enabled
    assert bool(manifest['avatars']['assets'])==enabled
    assert result['generation_audit']['avatar_cleanup']==('complete' if enabled else 'not_needed')
    assert result['generation_audit']['message_count']==2
    assert not list((Path(workflow.settings.data_dir)/'.avatar-work').glob('av_*'))
    for record in Path(workflow.settings.data_dir).rglob('*.json'):
        assert 'data:image/' not in record.read_text()
    accepted=workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert accepted['status']=='accepted'


def test_phone_avatar_cleanup_pending_blocks_acceptance_and_resume_keeps_capture_bytes(tmp_path,monkeypatch):
    import synthdoc.avatar_stage as avatars
    workflow=ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)),ChatBackend())
    request=phone_request(job_id='JOB_AVATAR_CLEANUP',visual_parameters=dict(profile_pictures=True))
    original=avatars.remove_lease
    def failing(*args):
        raise OSError('cleanup unavailable')
    monkeypatch.setattr(avatars,'remove_lease',failing)
    held=workflow.run(request,require_human_review=True)
    assert held['status']=='cleanup_pending',held.get('error')
    assert held['avatar_cleanup']['status']=='pending'
    reviewed={item['file']:Path(item['path']).read_bytes() for item in held['artifacts']}
    assert reviewed
    with pytest.raises(ValueError,match='pending'):
        workflow.decide_artifact(held['job_id'],held['artifact_id'],'accept')
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))
    monkeypatch.setattr(avatars,'remove_lease',original)
    resumed=workflow.run(request,require_human_review=True)
    assert resumed['status']=='pending_human_review'
    assert resumed['avatar_cleanup']['status']=='complete'
    assert {item['file']:Path(item['path']).read_bytes() for item in resumed['artifacts']}==reviewed
    assert not list((Path(workflow.settings.data_dir)/'.avatar-work').glob('av_*'))
    assert 'data:image/' not in json.dumps(resumed)


def test_phone_quantity_and_exact_capture_count_remain_separate(tmp_path):
    workflow=ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)),ChatBackend())
    request=phone_request(quantity=2,capture_count=1,visual_parameters=dict(profile_pictures=True))
    batch=workflow.run_batch(request,require_human_review=True)
    results=batch['results'] if isinstance(batch,dict) else batch
    assert len(results)==2
    for result in results:
        assert result['status']=='pending_human_review',result.get('error')
        assert result['capture_manifest']['manifest']['capture_count']==1
        assert len(result['content']['messages'])==2
        assert result['generation_audit']['message_count']==2
        assert result['capture_manifest']['manifest']['avatars']['enabled']


def test_quantity_two_exact_three_captures_reports_conflict_without_changing_messages(tmp_path):
    workflow=ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)),ChatBackend())
    request=phone_request(quantity=2,capture_count=3,visual_parameters=dict(profile_pictures=True))
    batch=workflow.run_batch(request,require_human_review=True)
    results=batch['results'] if isinstance(batch,dict) else batch
    assert len(results)==2
    for result in results:
        assert result['status']=='quarantined'
        assert 'capture_count' in result['error'] and 'useful' in result['error']
        assert len(result['content']['messages'])==2
        assert result['artifacts']==[]
    assert not list((Path(workflow.settings.data_dir)/'.avatar-work').glob('av_*'))
    assert not list(Path(workflow.settings.accepted_dir).rglob('*.png'))
