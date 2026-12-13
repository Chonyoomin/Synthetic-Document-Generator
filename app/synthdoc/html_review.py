import json
import os
import shutil
import tempfile
import uuid
from datetime import datetime,timezone
from pathlib import Path

from .contracts import parse_category_request
from .html_artifacts import validate_review_binding
from .phone_review import durable_json,phone_package,sync_directory,version_lock
from .storage import Store


def relocate(result,directory):
    return dict(result,artifacts=[dict(item,path=str((directory/Path(item['path']).name).resolve())) for item in result['artifacts']])


def validate_set(workflow,result,directory):
    request=parse_category_request(result['request'])
    if request.request_version==2 or 'html' not in request.output_formats or result.get('html_set_version')!=1:
        raise ValueError('Invalid HTML review set')
    if [item.get('format') for item in result['artifacts']]!=request.output_formats:
        raise ValueError('HTML deliverable set is incomplete or reordered')
    validate_review_binding(workflow,result)
    from .new_workflow import render_route
    category,platform=render_route(request)
    if directory.resolve()!=workflow._output_root(result['job_id']).resolve() and {p.name for p in directory.iterdir()}!={result['artifact_id']+'.'+kind for kind in request.output_formats}:
        raise ValueError('HTML decision directory contains unexpected or missing files')
    for item in result['artifacts']:
        source=Path(item['path'])
        if any(p.is_symlink() for p in (source,*source.parents)):raise ValueError('Unsafe HTML sibling path')
        validator=workflow
        if result.get('html_graph_review'):
            from .html_workflow import HtmlWorkflow
            validator=HtmlWorkflow(workflow.settings)
        validator._validate_render(item,directory/(result['artifact_id']+'.'+item['format']),item['format'],category,platform,
                                  request.visual_parameters.surface,request.requested_alias,
                                  dict(width=request.visual_parameters.width,height=request.visual_parameters.height))
    if result.get('decision') and result['decision'].get('hashes')!={(Path(item['path']).name if result['decision'].get('package_id') else item['format']):item['sha256'] for item in result['artifacts']}:
        raise ValueError('HTML files no longer match the exact version decision')


def commit(workflow,result):
    store=Store(workflow._database_path())
    try:store.update_run(result['run_id'],status=result['status'],decision=result['decision'],artifacts=result['artifacts'])
    finally:store.close()


def recover(workflow,root,artifact_id):
    journal=root/('.'+artifact_id+'.html-decision.json')
    if not journal.exists():return
    if journal.is_symlink():raise ValueError('Unsafe HTML decision journal')
    saved=json.loads(journal.read_text());result=saved['result']
    if phone_package(workflow,root.name,artifact_id,result):raise ValueError('Package HTML requires accept-package')
    from .decision_authorization import verify,finish
    completed=verify(workflow,root,artifact_id,'html',saved)
    parent=Path(workflow.settings.accepted_dir).absolute()/result['request']['category']
    final=parent/(root.name+'_'+artifact_id)
    staging=Path(saved['staging']) if saved.get('staging') else None
    if saved.get('final') not in (None,str(final)) or staging and (staging.parent!=parent or not staging.name.startswith('.html-accept-')):
        raise ValueError('Unsafe HTML recovery destination')
    if any(p.is_symlink() for p in (parent,*parent.parents,final)) or staging and staging.is_symlink():raise ValueError('Unsafe HTML recovery path')
    validate_review_binding(workflow,result)
    if saved['phase']=='copying':
        if final.exists():raise ValueError('Unexpected exposed HTML decision set')
        if staging and staging.exists():shutil.rmtree(staging)
        finish(workflow,saved,'canceled');journal.unlink();return
    if saved.get('final'):
        if not final.exists():
            if staging is None or not staging.exists():raise ValueError('HTML recovery staging is missing')
            validate_set(workflow,relocate(result,staging),staging)
            os.replace(staging,final);sync_directory(parent)
        validate_set(workflow,result,final)
    else:validate_set(workflow,result,root)
    if completed is not None:
        validate_set(workflow,completed,final if saved.get('final') else root);result=completed
    else:
        commit(workflow,result);durable_json(root/(artifact_id+'.json'),result)
    finish(workflow,saved);journal.unlink();sync_directory(root)
    return result


def decide_html(workflow,job_id,artifact_id,decision,feedback=''):
    root=workflow._output_root(job_id);path=root/(artifact_id+'.json')
    with version_lock(root,artifact_id):
        if path.is_symlink():raise ValueError('Unsafe HTML version record')
        result=json.loads(path.read_text())
        if phone_package(workflow,job_id,artifact_id,result):raise ValueError('Package HTML requires accept-package')
        recover(workflow,root,artifact_id)
        result=json.loads(path.read_text())
        desired='accepted' if decision=='accept' else 'rejected'
        parent=Path(workflow.settings.accepted_dir).absolute()/result['request']['category']
        final=parent/(job_id+'_'+artifact_id)
        if result['status']==desired:
            validate_set(workflow,result,final if decision=='accept' else root);return result
        if result['status']!='pending_human_review' or decision not in {'accept','reject'}:raise ValueError('Only pending HTML can receive an exact decision')
        validate_set(workflow,result,root)
        result=dict(result,status=desired,decision=dict(action=decision,feedback=feedback,
            hashes={item['format']:item['sha256'] for item in result['artifacts']},operation_id=uuid.uuid4().hex,decided_at=datetime.now(timezone.utc).isoformat()))
        journal=root/('.'+artifact_id+'.html-decision.json');staging=None;prepared=False;payload=None
        try:
            if decision=='accept':
                if any(p.is_symlink() for p in (parent,*parent.parents,final)) or final.exists():raise ValueError('Unsafe or occupied HTML decision destination')
                parent.mkdir(parents=True,exist_ok=True)
                staging=Path(tempfile.mkdtemp(prefix='.html-accept-',dir=parent))
            from .decision_authorization import authorize
            copying,payload=authorize(workflow,root,artifact_id,'html',
                dict(result=result,staging=str(staging),final=str(final)) if staging else None,
                dict(result=relocate(result,final) if staging else result,staging=str(staging) if staging else None,final=str(final) if staging else None))
            if staging:
                durable_json(journal,copying)
                for item in result['artifacts']:
                    target=staging/Path(item['path']).name;shutil.copyfile(item['path'],target)
                    with target.open('rb') as stream:os.fsync(stream.fileno())
                validate_set(workflow,relocate(result,staging),staging);sync_directory(staging)
                result=relocate(result,final)
            durable_json(journal,payload)
            prepared=True
            return recover(workflow,root,artifact_id)
        finally:
            if not prepared:
                if payload:
                    from .decision_authorization import finish
                    finish(workflow,payload,'canceled')
                journal.unlink(missing_ok=True)
                if staging and staging.exists():shutil.rmtree(staging)


def recover_html_decisions(workflow):
    base=Path(workflow.settings.data_dir).absolute()/'generated'
    if not base.exists():return
    if any(p.is_symlink() for p in (base,*base.parents)):raise ValueError('Unsafe HTML recovery root')
    for root in base.iterdir():
        if root.is_symlink() or not root.is_dir():continue
        for journal in root.glob('.ART_*.html-decision.json'):
            artifact_id=journal.name.removeprefix('.').removesuffix('.html-decision.json')
            if len(artifact_id)!=10 or not artifact_id.startswith('ART_') or not artifact_id[4:].isdigit():raise ValueError('Invalid HTML recovery ID')
            with version_lock(root,artifact_id):recover(workflow,root,artifact_id)
