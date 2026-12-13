import ctypes
import errno
import json
import os
import re
import shutil
import sys
import uuid
from pathlib import Path

from .packages import source_file
from .pdf import validate_pdf
from .phone_review import relocate,sync_directory,validate_capture_set


def safe_directory(value):
    if not value or '..' in Path(value).parts:
        raise ValueError('Package publication requires a safe configured output directory')
    path=Path(value).absolute()
    if any(item.is_symlink() for item in (path,*path.parents)) or path.exists() and not path.is_dir():
        raise ValueError('Package publication directory is unsafe or a symlink')
    return path


def identity(path):
    stat=path.stat()
    return [stat.st_dev,stat.st_ino]


def rename_exclusive(source,destination):
    library=ctypes.CDLL(None,use_errno=True)
    if sys.platform=='darwin':
        operation=library.renamex_np
        operation.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint]
        result=operation(os.fsencode(source),os.fsencode(destination),4)
    elif sys.platform.startswith('linux') and hasattr(library,'renameat2'):
        operation=library.renameat2
        operation.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
        result=operation(-100,os.fsencode(source),-100,os.fsencode(destination),1)
    else:
        raise OSError(errno.ENOTSUP,'Atomic exclusive directory publication is unavailable')
    if result:
        error=ctypes.get_errno()
        raise OSError(error,os.strerror(error),str(destination))


def member_name(package,index):
    width=max(3,len(str(len(package['slots']))))
    return f'member_{index:0{width}d}'


def plan(review,package):
    from .package_review import fingerprint
    output=safe_directory(review.settings.output_dir)
    accepted=safe_directory(review.settings.accepted_dir)
    archive=safe_directory(accepted/'packages')
    source=safe_directory(package['source_root'])
    if output==accepted or output.is_relative_to(accepted) or accepted.is_relative_to(output) or output==source or output.is_relative_to(source) or source.is_relative_to(output):
        raise ValueError('Package output, accepted archive and source directories must be separate')
    values=review._validate(package)
    for value,path in values:
        config=review.store.run(value['run_id'])['config']
        if safe_directory(config.get('output_dir'))!=output or safe_directory(config.get('accepted_dir'))!=accepted:
            raise ValueError('Recover package publication with its original output and accepted-folder configuration')
    version=package.get('package_version',1)
    if not re.fullmatch(r'PKG_[a-f0-9]{32}',package['package_id']) or type(version) is not int or version<1:
        raise ValueError('Package publication ID or version is unsafe')
    name=package['package_id']+'__v'+str(version).zfill(4)
    entries=[]
    for member,(value,path) in zip(package['members'],values):
        prefix=member_name(package,member['index'])
        formats=[file['format'] for file in member['files']]
        for index,file in enumerate(member['files'],1):
            filename=Path(file['path']).name
            archived=str(Path(prefix)/filename)
            if member.get('capture_manifest'):
                item=value['artifacts'][index-1]
                if item['role']=='companion':
                    visible=str(Path(prefix)/'conversation.html')
                else:
                    role='page' if item['role']=='capture' else 'mockup'
                    visible=str(Path(prefix)/f"{role}_{item['page_index']:03d}.png")
            else:
                suffix=f'_{index:02d}' if formats.count(file['format'])>1 else ''
                visible=prefix+suffix+'.'+file['format']
            entries.append(dict(member_index=member['index'],source_path=file['path'],sha256=file['sha256'],format=file['format'],role=file['role'],archive_relative=archived,output_relative=visible))
        if member.get('capture_manifest'):
            file=member['capture_manifest']
            entries.append(dict(member_index=member['index'],source_path=file['path'],sha256=file['sha256'],format='json',role='internal',archive_relative=str(Path(prefix)/'manifest.json'),output_relative=None))
    for key in ('archive_relative','output_relative'):
        names=[item[key] for item in entries if item[key] is not None]
        if len(set(names))!=len(names) or any(Path(name).is_absolute() or '..' in Path(name).parts for name in names):
            raise ValueError('Package publication contains duplicate or unsafe filenames')
    result=dict(fingerprint=fingerprint(package),output_root=str(output),archive_root=str(archive),output_path=str(output/name),archive_path=str(archive/name),entries=entries)
    for item in result['entries']:
        item['accepted_path']=str(Path(result['archive_path'])/item['archive_relative'])
        item['output_path']=str(Path(result['output_path'])/item['output_relative']) if item['output_relative'] else None
    saved=package.get('publication')
    if saved:
        if any(saved.get(key)!=value for key,value in result.items()):
            raise ValueError('Package publication mapping or output configuration changed')
    else:
        for key in ('output_path','archive_path'):
            target=Path(result[key])
            if target.exists() or target.is_symlink():
                raise ValueError('Package publication destination already exists')
    return result


def tree(directory,entries,key,complete=True):
    safe_directory(directory)
    expected={item[key]:item for item in entries if item[key] is not None}
    directories={str(parent) for name in expected for parent in Path(name).parents if str(parent)!='.'}
    actual={}
    for path in directory.rglob('*'):
        relative=str(path.relative_to(directory))
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError('Unsafe object in package publication directory')
        if path.is_dir():
            if relative not in directories:
                raise ValueError('Unexpected directory in package publication')
        else:
            actual[relative]=path
    if set(actual)-set(expected) or complete and set(actual)!=set(expected):
        raise ValueError('Package publication contains missing or unexpected files')
    if complete:
        for name,path in actual.items():
            item=expected[name]
            source_file(str(path),item['sha256'],directory,item['format'],item['role'])
    return actual


def save(review,package):
    with review.store.transaction():
        current=review.store.package(package['package_id'])
        if current.get('decision')!=package.get('decision') or current['slots']!=package['slots']:
            raise ValueError('Package changed during publication')
        review._save(package)


def roots(review,package):
    publication=package['publication']
    for key in ('output_root','archive_root'):
        path=safe_directory(publication[key])
        recorded=publication.get(key+'_identity')
        if recorded and (not path.exists() or identity(path)!=recorded):
            raise ValueError('Package publication root was replaced or removed')
        if not recorded:
            path.mkdir(parents=True,exist_ok=True)
            publication[key+'_identity']=identity(path)
            save(review,package)


def archive_content(review,package,directory):
    for member,(value,path) in zip(package['members'],review._validate(package)):
        folder=directory/member_name(package,member['index'])
        if member.get('capture_manifest'):
            validate_capture_set(relocate(value,folder),folder)
        elif 'document_id' in member:
            validate_pdf(folder/Path(member['files'][0]['path']).name,value)


def validate_saved(review,package):
    publication=package.get('publication')
    if not publication:
        return
    plan(review,package)
    for key in ('output_root','archive_root'):
        path=safe_directory(publication[key])
        if publication.get(key+'_identity') and (not path.exists() or identity(path)!=publication[key+'_identity']):
            raise ValueError('Package publication root was replaced or removed')
    for kind in ('archive','output'):
        if publication.get(kind+'_state')=='published':
            path=Path(publication[kind+'_path'])
            if not path.is_dir() or path.is_symlink() or identity(path)!=publication[kind+'_identity']:
                raise ValueError('Published package directory is missing or changed')
            tree(path,publication['entries'],kind+'_relative')
            if kind=='archive':
                archive_content(review,package,path)


def expose(review,package,kind):
    publication=package['publication']
    root=safe_directory(publication[kind+'_root'])
    if identity(root)!=publication[kind+'_root_identity']:
        raise ValueError('Package publication root was replaced')
    destination=Path(publication[kind+'_path'])
    key=kind+'_relative'
    stage_key=kind+'_stage'
    state_key=kind+'_state'
    if destination.exists() or destination.is_symlink():
        if destination.is_symlink() or not destination.is_dir() or identity(destination)!=publication.get(kind+'_identity'):
            raise ValueError('Package destination collision; existing directory will not be overwritten')
        tree(destination,publication['entries'],key)
        if kind=='archive':
            archive_content(review,package,destination)
        publication[state_key]='published'
        save(review,package)
        return
    if publication.get(state_key)=='published':
        raise ValueError('Published package directory is missing')
    stage=Path(publication[stage_key]) if publication.get(stage_key) else None
    if stage is None:
        stage=root/('.'+destination.name+'.staging-'+uuid.uuid4().hex)
        stage.mkdir(mode=0o700)
        publication[stage_key]=str(stage)
        publication[kind+'_identity']=identity(stage)
        publication[state_key]='copying'
        save(review,package)
    if stage.parent!=root or not stage.name.startswith('.'+destination.name+'.staging-') or stage.is_symlink() or not stage.is_dir() or identity(stage)!=publication[kind+'_identity']:
        raise ValueError('Package staging directory is missing or unsafe')
    if publication[state_key]=='copying':
        actual=tree(stage,publication['entries'],key,complete=False)
        for path in actual.values():
            path.unlink()
        for item in publication['entries']:
            relative=item[key]
            if relative is None:
                continue
            source=Path(item['source_path']) if kind=='archive' else Path(publication['archive_path'])/item['archive_relative']
            source_file(str(source),item['sha256'],source.parent,item['format'],item['role'])
            target=stage/relative
            target.parent.mkdir(parents=True,exist_ok=True)
            with source.open('rb') as original,target.open('xb') as copied:
                shutil.copyfileobj(original,copied)
                copied.flush()
                os.fsync(copied.fileno())
            source_file(str(target),item['sha256'],stage,item['format'],item['role'])
        tree(stage,publication['entries'],key)
        if kind=='archive':
            archive_content(review,package,stage)
        for directory in [path for path in stage.rglob('*') if path.is_dir()]+[stage]:
            sync_directory(directory)
        publication[state_key]='ready'
        save(review,package)
    tree(stage,publication['entries'],key)
    review._validate(package)
    if kind=='output':
        tree(Path(publication['archive_path']),publication['entries'],'archive_relative')
        archive_content(review,package,Path(publication['archive_path']))
    if safe_directory(root)!=root or identity(root)!=publication[kind+'_root_identity']:
        raise ValueError('Package publication root was replaced')
    rename_exclusive(stage,destination)
    sync_directory(root)
    publication[state_key]='published'
    save(review,package)


def publish(review,package):
    from .package_review import fingerprint
    if review.store.package(package['package_id'])!=package:
        raise ValueError('Publication requires the exact durable approved package record')
    decision=package.get('decision') or {}
    if decision.get('action')!='accept' or decision.get('human_approved') is not True or decision.get('fingerprint')!=fingerprint(package):
        raise ValueError('Only the exact human-approved package can be published')
    expected=plan(review,package)
    if not package.get('publication'):
        package['publication']=expected
        save(review,package)
    for previous in package.get('history',[]):
        if previous.get('publication'):
            validate_saved(review,previous)
    roots(review,package)
    validate_saved(review,package)
    expose(review,package,'archive')
    expose(review,package,'output')
    package.update(output_path=package['publication']['output_path'],publication_pending=False)
    package['publication']['state']='published'
    with review.store.transaction():
        review._save(package)
        identifier=package['package_id']+':output:'+str(package.get('package_version',1))
        event=dict(id=identifier,kind='package_output_published',package_id=package['package_id'],package_version=package.get('package_version',1),fingerprint=fingerprint(package),output_path=package['output_path'],archive_path=package['publication']['archive_path'])
        review.store.db.execute('INSERT OR IGNORE INTO events VALUES (?,?,?,?)',(identifier,event['kind'],package['owner_id'],json.dumps(event)))
