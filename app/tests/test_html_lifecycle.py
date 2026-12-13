import copy
import hashlib
import json
from pathlib import Path

import pytest

from html_eval_helpers import evaluation
from synthdoc.config import Settings
from synthdoc.html_workflow import HtmlWorkflow
from synthdoc.package_review import PackageReview
from test_contracts import settings_data
from test_html_builder import draft,request,platform_draft
from test_html_evaluation import backend_with


def configured(tmp_path):
    settings=Settings.model_validate(dict(settings_data(tmp_path),output_dir=str(tmp_path/'output')));settings.limits.attempts=1
    return settings


def generate(tmp_path,formats=None,quantity=1,package=False):
    settings=configured(tmp_path);values=dict(request(formats=formats),job_id='HTML_REVIEW',quantity=quantity,package_connected=True if package else None)
    backend=backend_with([draft() for _ in range(quantity)],[evaluation() for _ in range(quantity)])
    workflow=HtmlWorkflow(settings,backend=backend);result=workflow.run_batch(values)
    return settings,workflow,result


def test_pending_inspect_accept_restart_and_exact_output(tmp_path):
    settings,workflow,items=generate(tmp_path,['png','html','pdf']);result=items[0]
    assert result['status']=='pending_human_review' and not Path(settings.accepted_dir).exists()
    assert [item['format'] for item in result['artifacts']]==['png','html','pdf']
    assert workflow.inspect(result['job_id'],result['artifact_id'])['html_graph_review']==result['html_graph_review']
    hashes=[item['sha256'] for item in result['artifacts']]
    resumed=HtmlWorkflow(settings).resume(result['job_id']);assert resumed[0]['artifacts']==result['artifacts']
    approved=HtmlWorkflow(settings).decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert approved['status']=='accepted' and [item['sha256'] for item in approved['artifacts']]==hashes
    assert [hashlib.sha256(Path(item['path']).read_bytes()).hexdigest() for item in approved['output_files']]==hashes
    assert {p.suffix for p in Path(approved['output_path']).iterdir()}=={'.png','.html','.pdf'}
    assert HtmlWorkflow(settings).decide_artifact(result['job_id'],result['artifact_id'],'accept')==approved


@pytest.mark.parametrize('target',['source','observation','graph','artifact','record','decision'])
def test_tampered_exact_version_never_publishes(tmp_path,target):
    settings,workflow,items=generate(tmp_path);result=items[0]
    if target=='source':path=Path(result['source']['path'])
    elif target=='observation':path=Path(result['observations']['views'][0]['screenshot']['path'])
    elif target=='graph':path=Path(result['html_graph_review']['record_path'])
    elif target=='artifact':path=Path(result['artifacts'][0]['path'])
    else:
        path=Path(result['ground_truth_path']);value=json.loads(path.read_text())
        if target=='record':value['content']['title']='Changed after review'
        else:value['status']='accepted';value['decision']={'action':'accept'}
        path.write_text(json.dumps(value));path=None
    if path:path.write_bytes(path.read_bytes()+b'changed')
    with pytest.raises((ValueError,KeyError)):workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert not Path(settings.output_dir).exists() and not Path(settings.accepted_dir).exists()


def test_rejection_revision_keeps_source_and_requires_new_review(tmp_path):
    settings,workflow,items=generate(tmp_path);original=items[0]
    rejected=workflow.decide_artifact(original['job_id'],original['artifact_id'],'reject','Make the opening shorter')
    before=Path(rejected['ground_truth_path']).read_bytes();source=Path(original['artifacts'][0]['path']).read_bytes()
    revised=draft();revised['article']['title']='A shorter evening timetable'
    backend=backend_with([revised],[evaluation()])
    current=HtmlWorkflow(settings,backend=backend).revise_artifact(original['job_id'],original['artifact_id'],'Shorten the opening.',title=revised['article']['title'])
    assert current['status']=='pending_human_review' and current['artifact_id']!=original['artifact_id']
    assert current['revision_of']==original['artifact_id']
    assert Path(rejected['ground_truth_path']).read_bytes()==before and Path(original['artifacts'][0]['path']).read_bytes()==source
    assert not Path(settings.accepted_dir).exists()


def messaging(count=21,quantity=1,mobile=False):
    values=dict(category='messaging',platform='whatsapp' if mobile else 'discord',prompt='Create the reading-room exchange.',output_formats=['html','png'] if mobile else ['html'],job_id='HTML_COUNT',quantity=quantity,
        message_count=dict(minimum=count,maximum=count),visual_parameters=dict(surface='mobile' if mobile else 'desktop_app'))
    if mobile:values['visual_parameters']['device_profile']='android_gesture'
    value=platform_draft('messaging');base=value['content']['messages']
    value['content']['messages']=[dict(base[index%2],message_id=f'entry-{index}',timestamp=f'2026-12-08T16:{index:02d}:00+00:00',text=base[index%2]['text']+f' We can check shelf {chr(65+index)} together.') for index in range(count)]
    return values,value


def test_count_confirmation_precedes_all_models_and_resumes_exact_batch(tmp_path):
    settings=configured(tmp_path);values,value=messaging(quantity=2);backend=backend_with([value,value],[evaluation(),evaluation()])
    workflow=HtmlWorkflow(settings,backend=backend);gate=workflow.run_batch(values)[0]
    assert gate['status']=='confirmation_required' and gate['selected_counts']==[21,21] and backend.calls==[]
    assert not list(Path(settings.data_dir).rglob('source.html'))
    with pytest.raises(ValueError):workflow.run_batch(values,confirmation_id=gate['confirmation_id'])
    workflow._ledger('confirm',gate['confirmation_id'],gate['fingerprint'])
    changed=dict(values,topic='A different exchange')
    with pytest.raises(ValueError):workflow.run_batch(changed,confirmation_id=gate['confirmation_id'])
    result=HtmlWorkflow(settings,backend=backend).resume_count(gate['confirmation_id'])
    assert len(result)==2 and all(item['status']=='pending_human_review' for item in result)
    assert all(len(item['content']['messages'])==21 for item in result)
    assert len(backend.calls)==4 and not Path(settings.accepted_dir).exists()
    assert HtmlWorkflow(settings).resume_count(gate['confirmation_id'])[0]['artifacts']==result[0]['artifacts']


def test_connected_package_blocks_direct_accept_and_publishes_exact_members(tmp_path):
    settings,workflow,items=generate(tmp_path,['html','png'],2,True);package=items[0]['package']
    with pytest.raises(ValueError,match='accept-package'):workflow.decide_artifact(items[0]['job_id'],items[0]['artifact_id'],'accept')
    with PackageReview(settings) as review:
        inspected=review.status(package['package_id']);assert inspected['validation_errors']==[]
        approved=review.accept(package['package_id'],inspected['fingerprint'],human_approved=True)
        assert approved['status']=='accepted' and Path(approved['output_path']).is_dir()
        assert not list(Path(approved['output_path']).rglob('*.json'))
        assert review.accept(package['package_id'],inspected['fingerprint'],human_approved=True)['output_path']==approved['output_path']


def test_native_companion_is_inside_approved_manifest(tmp_path):
    settings=configured(tmp_path);values,value=messaging(12,mobile=True)
    result=HtmlWorkflow(settings,backend=backend_with([value],[evaluation()])).run(values)
    from synthdoc.phone_review import validate_capture_set
    manifest=validate_capture_set(result)
    assert manifest['message_count']==12 and manifest['capture_count']>1
    assert manifest['output_formats']==['html','png'] and manifest['artifacts'][0]['role']=='companion'
    assert all(item['pixel_dimensions']==dict(width=1080,height=2400) for item in result['artifacts'] if item['role']=='capture')
    approved=HtmlWorkflow(settings).decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert validate_capture_set(approved)==manifest
    assert not list(Path(approved['output_path']).glob('*.json'))


def test_interrupted_projection_recovers_without_regeneration(tmp_path,monkeypatch):
    import synthdoc.html_lifecycle as module
    settings=configured(tmp_path);backend=backend_with([draft()],[evaluation()]);workflow=HtmlWorkflow(settings,backend=backend)
    original=module.durable_json
    def stop(path,value):
        if Path(path).name=='ART_000001.json':raise OSError('Interrupted projection')
        return original(path,value)
    monkeypatch.setattr(module,'durable_json',stop)
    with pytest.raises(OSError):workflow.run(dict(request(),job_id='HTML_RECOVER'))
    assert len(backend.calls)==2
    monkeypatch.setattr(module,'durable_json',original)
    resumed=HtmlWorkflow(settings,backend=backend).resume('HTML_RECOVER')[0]
    assert resumed['status']=='pending_human_review' and len(backend.calls)==2
    assert workflow.inspect('HTML_RECOVER','ART_000001')['artifacts']==resumed['artifacts']


def test_interrupted_decision_and_publication_retry_exact_bytes(tmp_path,monkeypatch):
    import synthdoc.html_review as module
    settings,workflow,items=generate(tmp_path,['html','png']);result=items[0]
    commit=module.commit
    monkeypatch.setattr(module,'commit',lambda *args:(_ for _ in ()).throw(OSError('Interrupted commit')))
    with pytest.raises(OSError):workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert not Path(settings.output_dir).exists()
    monkeypatch.setattr(module,'commit',commit)
    approved=HtmlWorkflow(settings).decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert approved['status']=='accepted' and Path(approved['output_path']).is_dir()
    assert not list((Path(settings.data_dir)/'generated').rglob('*.html-decision.json'))
    assert HtmlWorkflow(settings).decide_artifact(result['job_id'],result['artifact_id'],'accept')==approved


def test_package_revision_keeps_approved_snapshot_and_rotates_selection(tmp_path):
    settings,workflow,items=generate(tmp_path,['html','png'],2,True)
    with PackageReview(settings) as review:
        package=review.status(items[0]['package_id']);approved=review.accept(package['package_id'],package['fingerprint'],True)
        before={path:path.read_bytes() for path in Path(approved['output_path']).rglob('*') if path.is_file()}
        source=Path(items[0]['ground_truth_path']);old=source.read_bytes()
        value=draft();value['article']['paragraphs'][0]='The evening reading schedule leaves a quiet interval for volunteers to arrange the shelves.'
        revised=HtmlWorkflow(settings,backend=backend_with([value],[evaluation()])).revise_artifact(items[0]['job_id'],items[0]['artifact_id'],'Shorten the opening.')
        assert revised['status']=='pending_human_review'
        current=review.status(package['package_id']);assert current['validation_errors']==[]
        assert current['fingerprint']!=package['fingerprint'] and current['history'][0]['decision']==approved['decision']
        with pytest.raises(ValueError):review.accept(package['package_id'],package['fingerprint'],True)
        assert source.read_bytes()==old and all(path.read_bytes()==raw for path,raw in before.items())
        assert HtmlWorkflow(settings).resume(items[0]['job_id'])[0]['artifact_id']==revised['artifact_id']


def test_revision_high_count_requires_new_confirmation_before_builder(tmp_path):
    settings=configured(tmp_path);values,value=messaging(2);workflow=HtmlWorkflow(settings,backend=backend_with([value],[evaluation()]))
    original=workflow.run(values);before=Path(original['ground_truth_path']).read_bytes()
    new_values,new_value=messaging(21);backend=backend_with([new_value],[evaluation()]);reviser=HtmlWorkflow(settings,backend=backend)
    gate=reviser.revise_artifact(original['job_id'],original['artifact_id'],'Use exactly 21 messages.')
    assert gate['status']=='confirmation_required' and gate['selected_counts']==[21] and backend.calls==[]
    reviser._ledger('confirm',gate['confirmation_id'],gate['fingerprint'])
    revised=reviser.resume_count(gate['confirmation_id'])[0]
    assert revised['status']=='pending_human_review' and len(revised['content']['messages'])==21
    assert Path(original['ground_truth_path']).read_bytes()==before


def test_direct_artifact_api_and_dataset_never_enter_conversation_nodes(tmp_path,monkeypatch):
    from synthdoc.new_workflow import ArtifactWorkflow
    from synthdoc.dataset import run_dataset
    settings=configured(tmp_path)
    for model in settings.models.values():model.model='codex:offline-fixture'
    values,value=messaging(21);backend=backend_with([],[]);workflow=ArtifactWorkflow(settings,backend)
    monkeypatch.setattr(workflow,'_run',lambda *a,**k:(_ for _ in ()).throw(AssertionError('Conversation graph called')))
    assert workflow.run(values)['status']=='confirmation_required' and backend.calls==[]
    summary=run_dataset(dict(dataset_id='HTML_DATASET',requests=[dict(request(),job_id='HTML_FIRST'),dict(values,job_id='HTML_SECOND')]),settings,workflow_factory=lambda s:workflow)
    assert summary['pending_confirmations'] and backend.calls==[] and summary['artifacts'][0]['outputs']==[]
    gate=summary['pending_confirmations'][0];workflow.cancel_count(gate['confirmation_id'])
    assert workflow.count_status(gate['confirmation_id'])['status']=='canceled'


def test_output_root_change_and_symlink_refuse_before_acceptance(tmp_path):
    settings,workflow,items=generate(tmp_path);result=items[0]
    changed=settings.model_copy(update={'output_dir':str(tmp_path/'other-output')})
    with pytest.raises(ValueError,match='storage configuration'):HtmlWorkflow(changed).decide_artifact(result['job_id'],result['artifact_id'],'accept')
    path=Path(result['artifacts'][0]['path']);raw=path.read_bytes();outside=tmp_path/'outside.html';outside.write_bytes(raw);path.unlink();path.symlink_to(outside)
    with pytest.raises(ValueError):workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert not Path(settings.accepted_dir).exists()


def test_long_desktop_png_clipping_fails_whole_bundle(tmp_path):
    settings=configured(tmp_path);values,value=messaging(20)
    values['output_formats']=['html','png']
    for message in value['content']['messages']:message['text']+=' We will compare the reading lists and arrange the notebooks beside the garden window before the next gathering.'
    result=HtmlWorkflow(settings,backend=backend_with([value],[evaluation()])).run(values)
    assert result['status']=='quarantined' and result['artifacts']==[]
    assert 'clip required content' in result['error']
    assert not list(Path(result['directory']).rglob('drafts')) and not Path(settings.accepted_dir).exists()


def test_confirmed_long_phone_preserves_companion_and_all_pages(tmp_path):
    settings=configured(tmp_path);values,value=messaging(21,mobile=True)
    backend=backend_with([value],[evaluation()]);workflow=HtmlWorkflow(settings,backend=backend)
    gate=workflow.run(values);assert gate['status']=='confirmation_required' and backend.calls==[]
    workflow._ledger('confirm',gate['confirmation_id'],gate['fingerprint'])
    result=workflow.resume_count(gate['confirmation_id'])[0]
    assert result['status']=='pending_human_review',result.get('error')
    from synthdoc.phone_review import validate_capture_set
    manifest=validate_capture_set(result)
    assert manifest['message_count']==21 and manifest['capture_count']>1
    assert {line['id'] for line in manifest['lines']}=={line for item in manifest['artifacts'] if item['role']=='capture' for line in item['coverage']}


def test_news_operator_example_parses_and_preserves_format_order():
    from synthdoc.config import load_request
    values=load_request(Path('app/examples/news-html.yaml'))
    assert values.category=='webpage' and values.platform=='article'
    assert values.output_formats==['html','png'] and values.html_options.design_reference=='world'


def test_interrupted_output_publication_recovers_exact_approved_set(tmp_path,monkeypatch):
    import synthdoc.package_publication as module
    settings,workflow,items=generate(tmp_path,['html','png']);result=items[0]
    rename=module.rename_exclusive
    monkeypatch.setattr(module,'rename_exclusive',lambda *args:(_ for _ in ()).throw(OSError('Interrupted publication')))
    with pytest.raises(OSError,match='Interrupted publication'):
        workflow.decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert not list(Path(settings.output_dir).iterdir())
    assert list((Path(settings.data_dir)/'generated').rglob('*.html-output.json'))
    monkeypatch.setattr(module,'rename_exclusive',rename)
    approved=HtmlWorkflow(settings).decide_artifact(result['job_id'],result['artifact_id'],'accept')
    assert [file['sha256'] for file in approved['output_files']]==[file['sha256'] for file in result['artifacts']]
    assert not list((Path(settings.data_dir)/'generated').rglob('*.html-output.json'))
    assert HtmlWorkflow(settings).decide_artifact(result['job_id'],result['artifact_id'],'accept')==approved
