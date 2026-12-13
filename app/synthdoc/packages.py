import hashlib
import json
import io
from pathlib import Path


def source_file(path, expected, root, format, role='deliverable'):
    path=Path(path)
    root=Path(root).resolve()
    if not path.is_absolute() or any(item.is_symlink() for item in (path,*path.parents)) or not path.is_file() or not path.resolve().is_relative_to(root):
        raise ValueError('Package source path is unsafe or outside its owner')
    raw=path.read_bytes()
    actual=hashlib.sha256(raw).hexdigest()
    if expected is not None and actual!=expected:
        raise ValueError('Package source hash does not match reviewed bytes')
    try:
        if format=='pdf':
            from pypdf import PdfReader
            if not raw.startswith(b'%PDF-') or not PdfReader(io.BytesIO(raw),strict=True).pages:
                raise ValueError('Invalid PDF')
        elif format=='png':
            from PIL import Image
            with Image.open(io.BytesIO(raw)) as image:
                if image.format!='PNG':
                    raise ValueError('Invalid PNG')
                image.verify()
        elif format=='html':
            from .html_export import validate_saved_html
            validate_saved_html(raw)
        elif format=='json':
            json.loads(raw)
        else:
            raise ValueError('Unsupported format')
    except Exception as error:
        raise ValueError('Package file is not valid '+format) from error
    return dict(path=str(path.resolve()),format=format,sha256=actual,role=role)


def pdf_members(store,run,settings):
    members=[]
    for version in store.versions(run['id']):
        member=dict(document_id=version['document_id'],version=version['version'],index=version['index']+1,
                    generation_status=version['status'],review_state=version.get('decision',{}).get('action','pending'),files=[])
        if version['status']=='pending_human_review':
            root=Path(settings.data_dir)/'drafts'/version['document_id']/str(version['version'])
            member['files']=[source_file(version['pdf_path'],version['pdf_hash'],root,'pdf')]
        members.append(member)
    return members


def artifact_member(result,job_id,root,package_id,allow_revision=False):
    if result['job_id']!=job_id or result.get('package_id')!=package_id or result.get('revision_of') and not allow_revision:
        raise ValueError('Package artifact belongs to a different job or package')
    member=dict(artifact_id=result['artifact_id'],index=result['story_index'],generation_status=result['status'],
                review_state=(result.get('decision') or {}).get('action','pending'),files=[])
    if result['status']!='pending_human_review':
        return member
    source=Path(result['ground_truth_path'])
    if source.name!=result['artifact_id']+'.json':
        raise ValueError('Package artifact source record does not match its ID')
    member['source_record']=source_file(str(source),None,root,'json','internal')
    saved=json.loads(source.read_text())
    if any(saved.get(key)!=result.get(key) for key in ('job_id','artifact_id','package_id','status','request','artifacts','capture_manifest','batch_quantity','story_index')):
        raise ValueError('Package source record disagrees with exact generated member')
    if result.get('capture_manifest'):
        from .phone_review import validate_capture_set
        validate_capture_set(result)
        capture=result['capture_manifest']
        member['capture_manifest']=source_file(capture['path'],capture['sha256'],root,'json','internal')
    for file in result['artifacts']:
        path=Path(file['path'])
        expected_root=Path(root)/f"{result['artifact_id']}.capture-set" if result.get('capture_manifest') else Path(root)
        if path.parent.resolve()!=expected_root.resolve() or not path.name.startswith(result['artifact_id']):
            raise ValueError('Package file does not belong to its exact artifact')
        member['files'].append(source_file(file['path'],file['sha256'],root,file.get('format','png'),file.get('role','deliverable')))
    if not member['files']:
        raise ValueError('Package member has no deliverable files')
    return member
