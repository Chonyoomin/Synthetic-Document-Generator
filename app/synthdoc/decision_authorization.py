import hashlib
import json
from pathlib import Path

from .config import public_data
from .storage import Store


def fingerprint(value):
    return hashlib.sha256(json.dumps(public_data(value),sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()


def location(value):
    path=Path(value).absolute()
    if any(item.is_symlink() for item in (path,*path.parents)):
        raise ValueError('Decision authorization contains a symbolic path')
    return str(path)


def roots(workflow):
    return {key:location(value) if (value:=getattr(workflow.settings,key)) else None for key in ('data_dir','accepted_dir','output_dir')}


def authorize(workflow,root,artifact_id,kind,copying,prepared):
    result=prepared['result'];operation=result['decision']['operation_id']
    prepared=dict(prepared,phase='prepared',authorization_id=operation)
    copying=dict(copying,phase='copying',authorization_id=operation) if copying else None
    path=root/(artifact_id+'.json')
    record=dict(operation_id=operation,kind=kind,job_id=root.name,artifact_id=artifact_id,run_id=result['run_id'],
                decision=result['decision'],roots=roots(workflow),version_root=location(root),source_record_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                reviewed_source=result.get('html_graph_review'),manifest_sha256=(result.get('capture_manifest') or {}).get('sha256'),
                files=[dict(name=Path(item['path']).name,format=item['format'],sha256=item['sha256']) for item in result['artifacts']],
                journal_hashes={key:fingerprint(value) for key,value in (('copying',copying),('prepared',prepared)) if value})
    store=Store(workflow._database_path())
    try:
        with store.transaction():
            run=store.run(result['run_id'])
            if run.get('job_id')!=root.name or run.get('artifact_id')!=artifact_id or run['status']!='pending_human_review' or run.get('decision'):
                raise ValueError('Decision authorization requires its pending durable owner')
            if run['request']!=result['request']:
                raise ValueError('Decision authorization request changed')
            store.db.execute("UPDATE artifact_decision_authorizations SET state='superseded' WHERE run_id=? AND state='authorized'",(run['id'],))
            store.db.execute('INSERT INTO artifact_decision_authorizations VALUES (?,?,?,?)',(operation,run['id'],'authorized',json.dumps(record)))
    finally:store.close()
    return copying,prepared


def verify(workflow,root,artifact_id,kind,saved):
    operation=saved.get('authorization_id')
    if not isinstance(operation,str):raise ValueError('Decision recovery lacks durable operator authorization')
    store=Store(workflow._database_path())
    try:
        row=store.db.execute('SELECT state,data FROM artifact_decision_authorizations WHERE id=?',(operation,)).fetchone()
        if row is None or row['state'] not in {'authorized','completed'}:
            raise ValueError('Decision recovery authorization is unknown or inactive')
        authorization=json.loads(row['data']);result=saved['result']
        if any(authorization[key]!=value for key,value in dict(operation_id=operation,kind=kind,job_id=root.name,artifact_id=artifact_id,run_id=result.get('run_id'),roots=roots(workflow),version_root=location(root)).items()):
            raise ValueError('Decision recovery authorization owner or roots changed')
        if authorization['journal_hashes'].get(saved.get('phase'))!=fingerprint(saved):
            raise ValueError('Decision recovery journal differs from its operator authorization')
        for key in ('staging','final'):
            if saved.get(key):location(saved[key])
        run=store.run(authorization['run_id']);path=root/(artifact_id+'.json')
        if path.is_symlink() or not path.is_file():raise ValueError('Decision recovery source record is unsafe')
        current=json.loads(path.read_text())
        if run['status']=='pending_human_review' and not run.get('decision'):
            if row['state']!='authorized' or hashlib.sha256(path.read_bytes()).hexdigest()!=authorization['source_record_sha256']:
                raise ValueError('Decision recovery pending version changed')
            return None
        if run['status']!=result['status'] or run.get('decision')!=authorization['decision'] or saved.get('phase')!='prepared':
            raise ValueError('Decision recovery conflicts with its durable decision')
        if current.get('status')==run['status'] and current.get('decision')==run['decision']:
            return current
        if row['state']=='completed' or hashlib.sha256(path.read_bytes()).hexdigest()!=authorization['source_record_sha256']:
            raise ValueError('Decision recovery committed version changed')
        return None
    finally:store.close()


def finish(workflow,saved,state='completed'):
    store=Store(workflow._database_path())
    try:
        with store.transaction():
            store.db.execute('UPDATE artifact_decision_authorizations SET state=? WHERE id=?',(state,saved['authorization_id']))
    finally:store.close()
