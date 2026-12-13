import hashlib
import json
import shutil
from pathlib import Path

from .phone_review import durable_json,validate_capture_set


def attach_phone_html(rendered,request,render_html):
    directory=Path(rendered['capture_manifest']['path']).parent
    manifest=rendered['capture_manifest']['manifest']
    identifier=manifest['artifact_id']
    if directory.name!=identifier+'.capture-set' or directory.is_symlink():
        raise ValueError('Unsafe phone companion directory')
    try:
        companion=render_html(directory/(identifier+'.html'))
        for key in ('template_id','template_version','device','device_profile','os_family','raster_scale','request_version','viewport','platform','surface','requested_alias','captured_at'):
            if companion.get(key)!=manifest.get(key):raise ValueError('Phone companion differs from its capture set: '+key)
        if companion.get('avatars',{}).get('assets')!=manifest.get('avatars',{}).get('assets'):
            raise ValueError('Phone companion avatars differ from the capture set')
        companion=dict(companion,file=identifier+'.html',role='companion')
        original=list(rendered['artifacts'])
        artifacts=[companion,*original] if request.output_formats[0]=='html' else [*original,companion]
        manifest=dict(manifest,companion_version=1,output_formats=request.output_formats,
                      artifacts=[{key:value for key,value in item.items() if key!='path'} for item in artifacts])
        durable_json(directory/'manifest.json',manifest)
        record=dict(path=str((directory/'manifest.json').resolve()),sha256=hashlib.sha256((directory/'manifest.json').read_bytes()).hexdigest(),manifest=manifest)
        result=dict(rendered,artifacts=artifacts,capture_manifest=record)
        validate_capture_set(dict(result,request=request.model_dump(),artifact_id=identifier),directory)
        return result
    except BaseException:
        shutil.rmtree(directory)
        raise


def validate_review_binding(workflow,result,require_reviewable=True):
    from .storage import Store
    store=Store(workflow._database_path())
    try:
        candidates=[json.loads(row['data']) for row in store.db.execute('SELECT data FROM runs')]
        owners=[run for run in candidates if run.get('job_id')==result.get('job_id') and run.get('artifact_id')==result.get('artifact_id') and 'html' in run['request'].get('output_formats',[])]
        if not owners and 'html' not in result.get('request',{}).get('output_formats',[]):return
        if len(owners)!=1 or owners[0]['id']!=result.get('run_id'):raise ValueError('HTML version no longer matches its durable owner')
        run=owners[0]
        from .html_lifecycle import validate_graph_binding
        validate_graph_binding(result,run)
        allowed={'pending_human_review','accepted','rejected'} if require_reviewable else {'pending_human_review','accepted','rejected','quarantined'}
        if run['status'] not in allowed:raise ValueError('HTML version is not durably reviewable')
        if run.get('decision') and run['decision']!=result.get('decision'):raise ValueError('HTML decision conflicts with its durable version')
        if hasattr(workflow,'settings') and any((Path(run['config'][key]).absolute() if run['config'][key] else None)!=(Path(getattr(workflow.settings,key)).absolute() if getattr(workflow.settings,key) else None) for key in (('data_dir','accepted_dir','output_dir') if run.get('html_graph_review') else ('data_dir','accepted_dir'))):
            raise ValueError('HTML review requires its original storage configuration')
        original=store.records('artifacts',result['run_id'])
        if run.get('job_id')!=result['job_id'] or run.get('artifact_id')!=result['artifact_id'] or run['request']!=result['request']:
            raise ValueError('HTML version no longer matches its durable request')
        keys=('sha256','format','template_id','template_version','file','role','device','viewport')
        if [{key:item.get(key) for key in keys} for item in original]!=[{key:item.get(key) for key in keys} for item in result['artifacts']]:
            raise ValueError('HTML deliverables no longer match their durable reviewed version')
        binding=run.get('html_review_manifest')
        if binding is not None and binding!=(result.get('capture_manifest') or {}).get('sha256'):
            raise ValueError('HTML phone manifest no longer matches its durable reviewed version')
    finally:store.close()


def begin_html_render(root,artifact_id,request):
    marker=root/('.'+artifact_id+'.html-render.json')
    binding=dict(artifact_id=artifact_id,request=request.model_dump())
    if marker.is_symlink():raise ValueError('Unsafe HTML render journal')
    if marker.exists():
        if json.loads(marker.read_text())!=binding:raise ValueError('Interrupted HTML render belongs to another request')
        clear_html_render(root,artifact_id,request)
    elif any((root/(artifact_id+'.'+kind)).exists() for kind in request.output_formats) or (root/(artifact_id+'.capture-set')).exists():
        raise ValueError('HTML render destination already contains unowned files')
    durable_json(marker,binding)
    return marker


def clear_html_render(root,artifact_id,request):
    for kind in request.output_formats:
        path=root/(artifact_id+'.'+kind)
        if path.is_symlink():raise ValueError('Unsafe interrupted HTML render file')
        path.unlink(missing_ok=True)
    directory=root/(artifact_id+'.capture-set')
    if directory.is_symlink():raise ValueError('Unsafe interrupted phone directory')
    if directory.exists():shutil.rmtree(directory)
