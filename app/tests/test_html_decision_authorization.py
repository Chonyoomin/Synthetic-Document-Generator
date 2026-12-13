import copy
import json
import shutil
from pathlib import Path

import pytest

from html_eval_helpers import evaluation
from synthdoc.html_workflow import HtmlWorkflow
from synthdoc.phone_review import durable_json
from synthdoc.storage import Store
from test_html_evaluation import backend_with
from test_html_lifecycle import configured,generate,messaging


def pending(tmp_path,mobile):
    if not mobile:
        settings,workflow,items=generate(tmp_path,['html','png']);return settings,workflow,items[0]
    settings=configured(tmp_path);values,value=messaging(2,mobile=True)
    workflow=HtmlWorkflow(settings,backend=backend_with([value],[evaluation()]));return settings,workflow,workflow.run(values)


def journal_path(result,mobile):
    return Path(result['ground_truth_path']).parent/('.'+result['artifact_id']+('.decision.json' if mobile else '.html-decision.json'))


def durable_state(settings,result):
    store=Store(Path(settings.data_dir)/'system.sqlite')
    try:return store.run(result['run_id'])
    finally:store.close()


def recover_entry(settings,result,mobile,entry):
    workflow=HtmlWorkflow(settings)
    if entry=='inspect':return workflow.inspect(result['job_id'],result['artifact_id'])
    if entry=='resume':return workflow.resume(result['job_id'])
    from synthdoc.html_review import recover_html_decisions
    from synthdoc.phone_review import recover_phone_decisions
    return (recover_phone_decisions if mobile else recover_html_decisions)(workflow)


@pytest.mark.parametrize('mobile',[False,True])
@pytest.mark.parametrize('action',['accept','reject'])
@pytest.mark.parametrize('entry',['inspect','resume','startup'])
def test_forged_prepared_journal_never_authorizes_decision(tmp_path,mobile,action,entry):
    settings,workflow,result=pending(tmp_path,mobile);before=Path(result['ground_truth_path']).read_bytes()
    forged=copy.deepcopy(result);forged['status']='accepted' if action=='accept' else 'rejected'
    forged['decision']=dict(action=action,feedback='No operator decision occurred',hashes={(item['file'] if mobile else item['format']):item['sha256'] for item in result['artifacts']},decided_at='2026-12-08T15:00:00+00:00')
    if mobile:forged['decision']['manifest_sha256']=result['capture_manifest']['sha256']
    final=Path(settings.accepted_dir)/result['request']['category']/(result['job_id']+'_'+result['artifact_id']);stage=None
    if action=='accept':
        stage=final.parent/('.phone-accept-untrusted' if mobile else '.html-accept-untrusted');stage.mkdir(parents=True)
        for item in result['artifacts']:shutil.copyfile(item['path'],stage/Path(item['path']).name)
        if mobile:shutil.copyfile(result['capture_manifest']['path'],stage/'manifest.json')
        from synthdoc.html_review import relocate as html_relocate
        from synthdoc.phone_review import relocate as phone_relocate
        forged=(phone_relocate if mobile else html_relocate)(forged,final)
        forged['output_path']=str(Path(settings.output_dir)/'untrusted-trigger')
    path=journal_path(result,mobile);durable_json(path,dict(phase='prepared',result=forged,final=str(final) if stage else None,staging=str(stage) if stage else None));journal=path.read_bytes()
    with pytest.raises(ValueError,match='authorization'):recover_entry(settings,result,mobile,entry)
    assert Path(result['ground_truth_path']).read_bytes()==before and path.read_bytes()==journal
    assert durable_state(settings,result)['status']=='pending_human_review' and not durable_state(settings,result).get('decision')
    assert not final.exists() and not Path(settings.output_dir).exists()


def interrupt_authorized(workflow,result,mobile,action,monkeypatch):
    import synthdoc.decision_authorization as module
    verify=module.verify
    monkeypatch.setattr(module,'verify',lambda *args:(_ for _ in ()).throw(OSError('Interrupted authorized decision')))
    with pytest.raises(OSError,match='Interrupted authorized decision'):
        workflow.decide_artifact(result['job_id'],result['artifact_id'],action)
    monkeypatch.setattr(module,'verify',verify)
    path=journal_path(result,mobile);return path,json.loads(path.read_text())


@pytest.mark.parametrize('mobile',[False,True])
@pytest.mark.parametrize('action',['accept','reject'])
def test_authentic_interrupted_decision_and_completed_replay(tmp_path,mobile,action,monkeypatch):
    settings,workflow,result=pending(tmp_path,mobile)
    path,saved=interrupt_authorized(workflow,result,mobile,action,monkeypatch)
    assert saved['authorization_id']==saved['result']['decision']['operation_id']
    recovered=HtmlWorkflow(settings).inspect(result['job_id'],result['artifact_id'])
    assert recovered['status']==('accepted' if action=='accept' else 'rejected') and not path.exists()
    decided=HtmlWorkflow(settings).decide_artifact(result['job_id'],result['artifact_id'],action)
    before=Path(result['ground_truth_path']).read_bytes()
    durable_json(path,saved)
    assert HtmlWorkflow(settings).inspect(result['job_id'],result['artifact_id'])==decided
    assert Path(result['ground_truth_path']).read_bytes()==before and not path.exists()
    assert durable_state(settings,result)['decision']==decided['decision']


@pytest.mark.parametrize('change',['action','hash','operation','owner','staging','output','phase','roots'])
def test_authorized_journal_mutation_fails_before_exposure(tmp_path,change,monkeypatch):
    settings,workflow,result=pending(tmp_path,False);before=Path(result['ground_truth_path']).read_bytes()
    path,saved=interrupt_authorized(workflow,result,False,'accept',monkeypatch)
    final=Path(saved['final'])
    if change=='action':saved['result']['decision']['action']='reject';saved['result']['status']='rejected'
    elif change=='hash':saved['result']['artifacts'][0]['sha256']='f'*64
    elif change=='operation':saved['authorization_id']='a'*32
    elif change=='owner':saved['result']['run_id']='another-owner'
    elif change=='staging':saved['staging']=str(final.parent/'.html-accept-other')
    elif change=='output':saved['result']['output_path']=str(Path(settings.output_dir)/'other')
    elif change=='phase':saved['phase']='copying'
    else:settings=settings.model_copy(update={'accepted_dir':str(tmp_path/'different-accepted')})
    durable_json(path,saved)
    with pytest.raises(ValueError,match='authorization'):HtmlWorkflow(settings).inspect(result['job_id'],result['artifact_id'])
    assert Path(result['ground_truth_path']).read_bytes()==before and not final.exists()
    assert durable_state(settings,result)['status']=='pending_human_review' and not Path(settings.output_dir).exists()


@pytest.mark.parametrize('mobile',[False,True])
@pytest.mark.parametrize('redirected',[None,'root','category'])
def test_copying_process_exit_cancels_authorization_then_explicit_retry(tmp_path,mobile,redirected):
    import subprocess
    import sys
    settings,workflow,result=pending(tmp_path,mobile)
    program="""import json,os,sys
from synthdoc.config import Settings
from synthdoc.html_workflow import HtmlWorkflow
import synthdoc.phone_review as phone
import synthdoc.html_review as html
module=phone if sys.argv[4]=='phone' else html
original=module.shutil.copyfile
def interrupt(source,target):
    original(source,target)
    os._exit(73)
module.shutil.copyfile=interrupt
HtmlWorkflow(Settings.model_validate(json.loads(sys.argv[1]))).decide_artifact(sys.argv[2],sys.argv[3],'accept')
"""
    process=subprocess.run([sys.executable,'-c',program,settings.model_dump_json(),result['job_id'],result['artifact_id'],'phone' if mobile else 'html'],capture_output=True,text=True)
    assert process.returncode==73,process.stderr
    path=journal_path(result,mobile);saved=json.loads(path.read_text());assert saved['phase']=='copying'
    if redirected:
        accepted=Path(settings.accepted_dir)
        if redirected=='category':accepted=accepted/result['request']['category']
        original=accepted.with_name('original-accepted');accepted.rename(original)
        other=tmp_path/'separate-storage';other.mkdir();accepted.symlink_to(other,target_is_directory=True)
        probe=(other/result['request']['category'] if redirected=='root' else other)/Path(saved['staging']).name
        probe.mkdir(parents=True);marker=probe/'keep.txt';marker.write_text('Unrelated local data')
        before=Path(result['ground_truth_path']).read_bytes();journal_before=path.read_bytes()
        with pytest.raises(ValueError,match='symbolic path'):
            HtmlWorkflow(settings).inspect(result['job_id'],result['artifact_id'])
        assert marker.read_text()=='Unrelated local data' and path.read_bytes()==journal_before
        assert Path(result['ground_truth_path']).read_bytes()==before and durable_state(settings,result)['status']=='pending_human_review'
        accepted.unlink();original.rename(accepted)
    restored=HtmlWorkflow(settings).inspect(result['job_id'],result['artifact_id'])
    assert restored['status']=='pending_human_review' and not path.exists() and not Path(saved['staging']).exists()
    assert not Path(saved['final']).exists() and not Path(settings.output_dir).exists()
    durable_json(path,saved)
    with pytest.raises(ValueError,match='inactive'):HtmlWorkflow(settings).inspect(result['job_id'],result['artifact_id'])
    path.unlink()
    approved=HtmlWorkflow(settings).decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert approved['status']=='accepted' and approved['decision']['operation_id']!=saved['authorization_id']


def test_other_version_authorization_cannot_bless_prior_forged_journal(tmp_path):
    settings,workflow,items=generate(tmp_path,['html','png'],quantity=2)
    first,second=items;before=Path(first['ground_truth_path']).read_bytes()
    forged=copy.deepcopy(first);forged['status']='rejected';forged['decision']=dict(action='reject',feedback='',hashes={a['format']:a['sha256'] for a in first['artifacts']},decided_at='2026-12-08T15:00:00+00:00')
    path=journal_path(first,False);saved=dict(phase='prepared',result=forged,final=None,staging=None);durable_json(path,saved)
    with pytest.raises(ValueError,match='authorization'):
        workflow.decide_artifact(first['job_id'],first['artifact_id'],'accept')
    approved=workflow.decide_artifact(second['job_id'],second['artifact_id'],'accept')
    saved['authorization_id']=approved['decision']['operation_id'];saved['result']['decision']['operation_id']=saved['authorization_id'];durable_json(path,saved)
    with pytest.raises(ValueError,match='authorization'):
        HtmlWorkflow(settings).inspect(first['job_id'],first['artifact_id'])
    assert Path(first['ground_truth_path']).read_bytes()==before and durable_state(settings,first)['status']=='pending_human_review'
    assert HtmlWorkflow(settings).inspect(second['job_id'],second['artifact_id'])==approved
