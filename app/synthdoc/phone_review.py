import fcntl
import hashlib
import json
import os
import shutil
import struct
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .config import public_data
from .contracts import parse_category_request
from .storage import Store


def durable_json(path, value):
    path = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(public_data(value), stream, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary,path)
        sync_directory(path.parent)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def sync_directory(path):
    descriptor = os.open(path,os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


@contextmanager
def version_lock(root, artifact_id):
    path = Path(root) / f'.{artifact_id}.decision.lock'
    descriptor = os.open(path,os.O_CREAT | os.O_RDWR | getattr(os,'O_NOFOLLOW',0),0o600)
    try:
        fcntl.flock(descriptor,fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(descriptor,fcntl.LOCK_UN)
        os.close(descriptor)


def validate_capture_set(result, directory=None):
    request = parse_category_request(result['request'])
    record = result.get('capture_manifest')
    if not record:
        raise ValueError('Phone artifact lacks its exact capture manifest')
    manifest_path = Path(record['path'])
    if directory is not None and manifest_path.parent.resolve() != Path(directory).resolve():
        raise ValueError('Phone manifest path does not match its version directory')
    if manifest_path.name != 'manifest.json' or any(path.is_symlink() for path in (manifest_path,*manifest_path.parents)):
        raise ValueError('Phone manifest path is unsafe')
    raw = manifest_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != record['sha256']:
        raise ValueError('Phone manifest changed after review')
    manifest = json.loads(raw)
    if manifest != record['manifest'] or manifest['artifact_id'] != result['artifact_id']:
        raise ValueError('Phone manifest does not match its saved version')
    device = request.visual_parameters.device
    if manifest['device'] != device.model_dump() or manifest['request_version'] != 2:
        raise ValueError('Phone manifest device does not match request')
    expected_template = f'phone-v2:{request.category}:{request.platform or "generic"}:{device.profile}'
    if manifest.get('template_id') != expected_template or manifest.get('platform') != request.platform or manifest.get('surface') != 'mobile' or manifest.get('requested_alias') != request.requested_alias:
        raise ValueError('Phone manifest route does not match request')
    entries = manifest['artifacts']
    avatars = manifest.get('avatars', dict(enabled=False,assets=[]))
    if avatars.get('enabled') != request.visual_parameters.profile_pictures:
        raise ValueError('Avatar metadata does not match the requested profile-picture setting')
    if avatars.get('enabled') and (not avatars.get('assets') or any(not item.get('recipe_id') or not item.get('sha256') or not item.get('placements') for item in avatars['assets'])):
        raise ValueError('Avatar metadata is incomplete')
    if result.get('decision'):
        decision = result['decision']
        if decision.get('manifest_sha256') != record['sha256'] or decision.get('hashes') != {item['file']: item['sha256'] for item in entries}:
            raise ValueError('Phone manifest does not match its original decision')
    if not entries or len(entries) != len(result['artifacts']):
        raise ValueError('Phone capture set is incomplete')
    names = [item['file'] for item in entries]
    if len(names) != len(set(names)) or any(Path(name).name != name for name in names):
        raise ValueError('Phone manifest contains duplicate or unsafe filenames')
    captures = [item for item in entries if item['role'] == 'capture']
    mockups = [item for item in entries if item['role'] == 'mockup']
    companions=[item for item in entries if item['role']=='companion']
    wants_html='html' in request.output_formats
    if len(companions)!=(1 if wants_html else 0) or len(captures)+len(mockups)+len(companions)!=len(entries):
        raise ValueError('Phone companion or capture roles do not match request')
    if wants_html and (manifest.get('companion_version')!=1 or manifest.get('output_formats')!=request.output_formats or list(dict.fromkeys(item.get('format') for item in entries))!=request.output_formats):
        raise ValueError('Phone companion format order does not match request')
    if [item['page_index'] for item in captures] != list(range(1,len(captures)+1)) or len(captures) != manifest['capture_count']:
        raise ValueError('Phone pages are missing or reordered')
    if request.capture_count and len(captures) != request.capture_count:
        raise ValueError('Phone capture count does not match request')
    if len(mockups) != (len(captures) if request.mockup else 0):
        raise ValueError('Phone mockup set is incomplete')
    if {item['id'] for item in manifest['lines']} != {line for item in captures for line in item['coverage']}:
        raise ValueError('Phone manifest coverage is incomplete')
    expected_files = {'manifest.json',*names}
    if {item.name for item in manifest_path.parent.iterdir()} != expected_files:
        raise ValueError('Phone version directory contains an unexpected or missing file')
    for entry, artifact in zip(entries,result['artifacts']):
        expected = manifest_path.parent / entry['file']
        if any(artifact.get(key) != value for key,value in entry.items()) or Path(artifact['path']).resolve() != expected.resolve():
            raise ValueError('Phone files were changed, reordered or duplicated')
        if expected.is_symlink() or not expected.is_file():
            raise ValueError('Phone image is missing or unsafe')
        raw = expected.read_bytes()
        if entry['role']=='companion':
            from .html_export import validate_saved_html
            if hashlib.sha256(raw).hexdigest()!=entry['sha256'] or entry.get('format')!='html' or expected.name!=result['artifact_id']+'.html':
                raise ValueError('Phone companion hash or format changed')
            for key in ('template_id','template_version','device','device_profile','os_family','raster_scale','request_version','viewport','platform','surface','requested_alias','captured_at'):
                if entry.get(key)!=manifest.get(key):raise ValueError('Phone companion route or device changed')
            validate_saved_html(raw)
            continue
        if entry.get('format','png')!='png' or hashlib.sha256(raw).hexdigest() != entry['sha256'] or raw[:8] != b'\x89PNG\r\n\x1a\n':
            raise ValueError('Phone image hash or signature changed')
        pixels = entry['pixel_dimensions']
        if struct.unpack('>II',raw[16:24]) != (pixels['width'],pixels['height']):
            raise ValueError('Phone image dimensions changed')
        native = (device.width*device.raster_scale,device.height*device.raster_scale)
        if entry['role'] == 'capture' and (pixels['width'],pixels['height']) != native:
            raise ValueError('Phone native dimensions do not match profile')
        if entry['role'] == 'mockup':
            capture = captures[entry['page_index']-1]
            if entry['capture_sha256'] != capture['sha256'] or pixels['width'] <= native[0] or pixels['height'] <= native[1]:
                raise ValueError('Phone mockup does not match its native capture')
    return manifest


def relocate(result, directory):
    result = dict(result, artifacts=[dict(item,path=str((directory/item['file']).resolve())) for item in result['artifacts']],
                  capture_manifest=dict(result['capture_manifest'],path=str((directory/'manifest.json').resolve())))
    return result


def _commit(workflow, result):
    if result.get('run_id'):
        store = Store(workflow._database_path())
        try:
            store.update_run(result['run_id'],status=result['status'],decision=public_data(result['decision']),
                             artifacts=public_data(result['artifacts']),capture_manifest=public_data(result['capture_manifest']))
        finally:
            store.close()


def phone_package(workflow,job_id,artifact_id,*records):
    store=Store(workflow._database_path())
    try:
        identifier=store.member_package(job_id=job_id,artifact_id=artifact_id)
    finally:
        store.close()
    for record in records:
        if record.get('job_id')!=job_id or record.get('artifact_id')!=artifact_id:
            raise ValueError('Phone record does not match the requested version')
        if record.get('package_id') is not None and record['package_id']!=identifier:
            raise ValueError('Phone package membership conflicts with durable records; use accept-package')
    return identifier


def recover_decision(workflow, root, artifact_id):
    journal = root / f'.{artifact_id}.decision.json'
    if not journal.exists():
        return None
    if journal.is_symlink():
        raise ValueError('Unsafe phone recovery journal')
    saved = json.loads(journal.read_text())
    result = saved['result']
    final = Path(saved['final']) if saved.get('final') else None
    staging = Path(saved['staging']) if saved.get('staging') else None
    if result.get('job_id') != root.name or result.get('artifact_id') != artifact_id:
        raise ValueError('Phone recovery journal belongs to another version')
    path=root / f'{artifact_id}.json'
    if path.is_symlink():
        raise ValueError('Unsafe phone recovery source record')
    records=[result]
    if path.exists():
        records.append(json.loads(path.read_text()))
    if phone_package(workflow,root.name,artifact_id,*records):
        raise ValueError('This member requires accept-package with its reviewed package fingerprint; independent phone recovery is blocked')
    from .decision_authorization import verify,finish
    completed=verify(workflow,root,artifact_id,'phone',saved)
    from .html_artifacts import validate_review_binding
    validate_review_binding(workflow,result)
    request = parse_category_request(result['request'])
    parent = Path(workflow.settings.accepted_dir).absolute() / request.category
    expected = parent / f'{root.name}_{artifact_id}'
    if final and final != expected or staging and (staging.parent != parent or not staging.name.startswith('.phone-accept-')):
        raise ValueError('Unsafe phone recovery destination')
    if saved.get('phase') == 'copying':
        if final and final.exists():
            raise ValueError('Unexpected exposed version during phone copy recovery')
        if staging and staging.exists():
            if staging.is_symlink():
                raise ValueError('Unsafe phone staging directory')
            shutil.rmtree(staging)
        finish(workflow,saved,'canceled')
        journal.unlink()
        sync_directory(root)
        return None
    if final:
        if not final.exists():
            if not staging or not staging.exists():
                raise ValueError('Phone recovery staging is missing')
            validate_capture_set(relocate(result,staging),staging)
            os.replace(staging,final)
            sync_directory(final.parent)
        validate_capture_set(result,final)
    else:
        validate_capture_set(result)
    if completed is not None:
        validate_capture_set(completed);result=completed
    else:
        _commit(workflow,result)
        durable_json(root / f'{artifact_id}.json',result)
    finish(workflow,saved)
    journal.unlink()
    sync_directory(root)
    return result


def decide_phone(workflow, job_id, artifact_id, decision, feedback=''):
    root = workflow._output_root(job_id)
    path = root / f'{artifact_id}.json'
    if decision not in {'accept','reject'}:
        raise ValueError('Decision must be accept or reject')
    with version_lock(root,artifact_id):
        if path.is_symlink() or not path.is_file():
            raise ValueError('Phone source record is missing or unsafe')
        result = json.loads(path.read_text())
        package_id=phone_package(workflow,job_id,artifact_id,result)
        if package_id:
            if decision=='accept':
                raise ValueError('This member requires accept-package with its reviewed package fingerprint')
            from .package_review import PackageReview
            with PackageReview(workflow.settings) as review:
                return review.reject_member(package_id,artifact_id=artifact_id,feedback=feedback)
        recover_decision(workflow,root,artifact_id)
        result = json.loads(path.read_text())
        from .html_artifacts import validate_review_binding
        validate_review_binding(workflow,result)
        desired = 'accepted' if decision == 'accept' else 'rejected'
        if result['status'] == desired:
            directory = (Path(workflow.settings.accepted_dir).absolute() / result['request']['category'] / f'{job_id}_{artifact_id}'
                         if desired == 'accepted' else root / f'{artifact_id}.capture-set')
            validate_capture_set(result,directory)
            return result
        if result['status'] != 'pending_human_review':
            raise ValueError('Only a pending artifact can receive a human decision')
        from .html_artifacts import validate_review_binding
        validate_review_binding(workflow,result)
        validate_capture_set(result,root / f'{artifact_id}.capture-set')
        request = parse_category_request(result['request'])
        result['status'] = desired
        result['decision'] = dict(action=decision,feedback=feedback,manifest_sha256=result['capture_manifest']['sha256'],
            hashes={item['file']:item['sha256'] for item in result['artifacts']},operation_id=uuid.uuid4().hex,decided_at=datetime.now(timezone.utc).isoformat())
        final = None
        staging = None
        prepared = False
        payload = None
        journal = root / f'.{artifact_id}.decision.json'
        try:
            if decision == 'accept':
                parent = Path(workflow.settings.accepted_dir).absolute() / request.category
                if any(item.is_symlink() for item in (parent,*parent.parents)):
                    raise ValueError('Accepted phone directory cannot use symlinks')
                parent.mkdir(parents=True,exist_ok=True)
                final = parent / f'{job_id}_{artifact_id}'
                if final.exists() or final.is_symlink():
                    raise ValueError('Accepted phone version destination already exists')
                staging = Path(tempfile.mkdtemp(prefix='.phone-accept-',dir=parent))
            from .decision_authorization import authorize
            copying,payload=authorize(workflow,root,artifact_id,'phone',
                dict(result=result,staging=str(staging),final=str(final)) if staging else None,
                dict(result=relocate(result,final) if staging else result,staging=str(staging) if staging else None,final=str(final) if staging else None))
            if staging:
                durable_json(journal,copying)
                source = Path(result['capture_manifest']['path']).parent
                for name in ['manifest.json',*[item['file'] for item in result['artifacts']]]:
                    shutil.copyfile(source/name,staging/name)
                    with (staging/name).open('rb') as stream:
                        os.fsync(stream.fileno())
                sync_directory(staging)
                validate_capture_set(relocate(result,staging),staging)
                result = relocate(result,final)
            durable_json(journal,payload)
            prepared = True
            return recover_decision(workflow,root,artifact_id)
        finally:
            if not prepared:
                if payload:
                    from .decision_authorization import finish
                    finish(workflow,payload,'canceled')
                journal.unlink(missing_ok=True)
            if staging and staging.exists() and not journal.exists():
                shutil.rmtree(staging)


def recover_phone_decisions(workflow):
    base = Path(workflow.settings.data_dir).absolute() / 'generated'
    if not base.exists():
        return
    if any(path.is_symlink() for path in (base,*base.parents)):
        raise ValueError('Unsafe generated directory during phone recovery')
    for root in base.iterdir():
        if root.is_symlink() or not root.is_dir():
            continue
        for journal in root.glob('.ART_*.decision.json'):
            artifact_id = journal.name.removeprefix('.').removesuffix('.decision.json')
            if len(artifact_id) != 10 or not artifact_id.startswith('ART_') or not artifact_id[4:].isdigit():
                raise ValueError('Invalid phone recovery artifact ID')
            with version_lock(root,artifact_id):
                recover_decision(workflow,root,artifact_id)
