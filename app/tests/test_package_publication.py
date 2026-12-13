import hashlib
import json
from pathlib import Path

import pytest

from forum_helpers import ForumBackend,forum_request
from synthdoc.decisions import Decisions
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.package_review import PackageReview
from test_package_review import artifact_package,decisions_count,pdf_package,settings_for


def hashes(directory):
    return {str(path.relative_to(directory)):hashlib.sha256(path.read_bytes()).hexdigest() for path in Path(directory).rglob('*') if path.is_file()}


def approve(review,package):
    status=review.status(package['package_id'])
    return review.accept(status['package_id'],status['fingerprint'],True)


def verify_delivery(result):
    publication=result['publication']
    visible={entry['output_relative']:entry['sha256'] for entry in publication['entries'] if entry['output_relative']}
    archived={entry['archive_relative']:entry['sha256'] for entry in publication['entries']}
    assert hashes(Path(result['output_path']))==visible
    assert hashes(Path(publication['archive_path']))==archived
    assert all(Path(entry['accepted_path']).is_file() for entry in publication['entries'])
    assert not list(Path(result['output_path']).rglob('*.json'))
    assert publication['state']=='published' and result['publication_pending'] is False
    return visible


@pytest.mark.parametrize('kind',['pdf','desktop','phone','multi_format'])
def test_exact_ordered_package_types_publish_only_after_approval(tmp_path,kind):
    if kind=='pdf':
        engine,review,generated=pdf_package(tmp_path)
        settings=engine.settings;package=generated['package']
    elif kind=='multi_format':
        settings=settings_for(tmp_path)
        workflow=ArtifactWorkflow(settings,ForumBackend())
        generated=workflow.run_batch(forum_request(quantity=2,package_connected=True,job_id='JOB_FORMATS',output_formats=['png','pdf']))
        assert all(item['status']=='pending_human_review' for item in generated),generated
        review=PackageReview(settings);package=generated[0]['package']
    else:
        workflow,review,generated=artifact_package(tmp_path,kind=='phone')
        settings=workflow.settings;package=generated[0]['package']
    assert not hashes(Path(settings.output_dir)) and not hashes(Path(settings.accepted_dir))
    result=approve(review,package)
    visible=verify_delivery(result)
    assert [entry['member_index'] for entry in result['publication']['entries']]==sorted(entry['member_index'] for entry in result['publication']['entries'])
    assert Path(result['output_path']).name==package['package_id']+'__v0001'
    assert len(list(Path(settings.output_dir).iterdir()))==1
    assert decisions_count(review)==3
    if kind=='phone':
        assert len(visible)>2 and all(name.startswith(('member_001/page_','member_002/page_')) for name in visible)
        assert len(list(Path(result['publication']['archive_path']).rglob('manifest.json')))==2
    elif kind=='multi_format':
        assert set(visible)=={'member_001.png','member_001.pdf','member_002.png','member_002.pdf'}
    else:
        assert set(visible)=={f'member_{index:03d}.'+('pdf' if kind=='pdf' else 'png') for index in (1,2)}


@pytest.mark.parametrize('kind',['archive','output'])
def test_partial_copy_retry_never_exposes_incomplete_output(tmp_path,monkeypatch,kind):
    import synthdoc.package_publication as publication
    engine,review,result=pdf_package(tmp_path)
    status=review.status(result['package']['package_id'])
    copy=publication.shutil.copyfileobj
    def broken(source,target):
        is_output=Path(target.name).is_relative_to(Path(engine.settings.output_dir))
        if is_output==(kind=='output'):
            target.write(source.read(20))
            raise OSError('Interrupted package copy')
        return copy(source,target)
    monkeypatch.setattr(publication.shutil,'copyfileobj',broken)
    with pytest.raises(OSError,match='Interrupted'):
        review.accept(status['package_id'],status['fingerprint'],True)
    saved=review.store.package(status['package_id'])
    assert decisions_count(review)==3 and saved['status']=='accepted'
    assert not Path(saved['publication']['output_path']).exists()
    monkeypatch.setattr(publication.shutil,'copyfileobj',copy)
    recovered=review.accept(status['package_id'],status['fingerprint'],True)
    verify_delivery(recovered)
    assert decisions_count(review)==3
    assert not list(Path(engine.settings.output_dir).glob('.*staging-*'))


@pytest.mark.parametrize('kind',['archive','output'])
@pytest.mark.parametrize('after',[False,True])
def test_rename_interruption_recovers_same_directory_and_decision(tmp_path,monkeypatch,kind,after):
    import synthdoc.package_publication as publication
    engine,review,result=pdf_package(tmp_path)
    status=review.status(result['package']['package_id'])
    rename=publication.rename_exclusive
    def broken(source,target):
        is_output=Path(target).parent==Path(engine.settings.output_dir)
        if is_output==(kind=='output'):
            if after:
                rename(source,target)
            raise OSError('Interrupted rename')
        return rename(source,target)
    monkeypatch.setattr(publication,'rename_exclusive',broken)
    with pytest.raises(OSError,match='Interrupted'):
        review.accept(status['package_id'],status['fingerprint'],True)
    saved=review.store.package(status['package_id']);destination=Path(saved['publication']['output_path'])
    if destination.exists():
        expected={entry['output_relative']:entry['sha256'] for entry in saved['publication']['entries'] if entry['output_relative']}
        assert hashes(destination)==expected
    assert decisions_count(review)==3
    monkeypatch.setattr(publication,'rename_exclusive',rename)
    recovered=review.accept(status['package_id'],status['fingerprint'],True)
    verify_delivery(recovered)
    assert review.accept(status['package_id'],status['fingerprint'],True)==recovered and decisions_count(review)==3


@pytest.mark.parametrize('attack',['empty_collision','different_collision','output_symlink','traversal','changed_root','missing_config','archive_collision'])
def test_preflight_path_and_collision_failures_make_no_decision(tmp_path,attack):
    engine,review,result=pdf_package(tmp_path)
    status=review.status(result['package']['package_id'])
    output=Path(engine.settings.output_dir);final=output/(status['package_id']+'__v0001')
    settings=engine.settings
    if attack in {'empty_collision','different_collision'}:
        final.mkdir()
        if attack=='different_collision':
            (final/'do-not-overwrite.txt').write_text('Existing user file')
    elif attack=='output_symlink':
        output.rmdir();target=tmp_path/'elsewhere';target.mkdir();output.symlink_to(target,target_is_directory=True)
    elif attack=='traversal':
        settings=settings.model_copy(update={'output_dir':str(output/'..'/'other')})
    elif attack=='changed_root':
        settings=settings.model_copy(update={'output_dir':str(tmp_path/'other')})
    elif attack=='missing_config':
        settings=settings.model_copy(update={'output_dir':None})
    else:
        (Path(settings.accepted_dir)/'packages'/final.name).mkdir(parents=True)
    before=hashes(tmp_path)
    with PackageReview(settings) as changed:
        with pytest.raises(ValueError):
            changed.accept(status['package_id'],status['fingerprint'],True)
    assert decisions_count(review)==0
    assert review.store.package(status['package_id'])['status']=='pending_human_review'
    assert all(Path(tmp_path/name).is_file() and hashlib.sha256(Path(tmp_path/name).read_bytes()).hexdigest()==digest for name,digest in before.items() if not name.endswith(('.sqlite','-wal','-shm')))


def test_atomic_exclusive_rename_never_replaces_even_an_empty_racing_folder(tmp_path,monkeypatch):
    import synthdoc.package_publication as publication
    engine,review,result=pdf_package(tmp_path)
    status=review.status(result['package']['package_id']);rename=publication.rename_exclusive
    def collide(source,target):
        if Path(target).parent==Path(engine.settings.output_dir):
            Path(target).mkdir()
        return rename(source,target)
    monkeypatch.setattr(publication,'rename_exclusive',collide)
    with pytest.raises(FileExistsError):
        review.accept(status['package_id'],status['fingerprint'],True)
    saved=review.store.package(status['package_id']);target=Path(saved['publication']['output_path'])
    assert target.is_dir() and list(target.iterdir())==[] and decisions_count(review)==3
    monkeypatch.setattr(publication,'rename_exclusive',rename)
    with pytest.raises(ValueError,match='collision'):
        review.accept(status['package_id'],status['fingerprint'],True)
    assert list(target.iterdir())==[]
    target.rmdir()
    verify_delivery(review.accept(status['package_id'],status['fingerprint'],True))


@pytest.mark.parametrize('attack',['root_changed','root_replaced','stage_symlink','extra_stage_file','archive_tampered','source_changed','source_missing','archive_missing'])
def test_recovery_refuses_changed_root_stage_or_accepted_archive(tmp_path,monkeypatch,attack):
    import synthdoc.package_publication as publication
    engine,review,result=pdf_package(tmp_path)
    status=review.status(result['package']['package_id']);copy=publication.shutil.copyfileobj
    def broken(source,target):
        if Path(target.name).is_relative_to(Path(engine.settings.output_dir)):
            raise OSError('Stop output copy')
        return copy(source,target)
    monkeypatch.setattr(publication.shutil,'copyfileobj',broken)
    with pytest.raises(OSError):
        review.accept(status['package_id'],status['fingerprint'],True)
    monkeypatch.setattr(publication.shutil,'copyfileobj',copy)
    saved=review.store.package(status['package_id']);pub=saved['publication'];settings=engine.settings
    stage=Path(pub['output_stage'])
    if attack=='root_changed':
        settings=settings.model_copy(update={'output_dir':str(tmp_path/'elsewhere')})
    elif attack=='root_replaced':
        output=Path(settings.output_dir);output.rename(tmp_path/'old-output');output.mkdir()
    elif attack=='stage_symlink':
        next(stage.iterdir()).unlink();stage.rmdir();stage.symlink_to(Path(pub['archive_path']),target_is_directory=True)
    elif attack=='extra_stage_file':
        (stage/'do-not-delete.txt').write_text('Unrelated data')
    elif attack=='archive_tampered':
        Path(pub['entries'][0]['accepted_path']).write_bytes(b'changed archive')
    elif attack=='archive_missing':
        Path(pub['entries'][0]['accepted_path']).unlink()
    elif attack=='source_missing':
        Path(pub['entries'][0]['source_path']).unlink()
    else:
        Path(pub['entries'][0]['source_path']).write_bytes(b'changed source')
    with PackageReview(settings) as changed:
        with pytest.raises(ValueError):
            changed.accept(status['package_id'],status['fingerprint'],True)
    assert not Path(pub['output_path']).exists() and decisions_count(review)==3
    if attack=='extra_stage_file':
        assert (stage/'do-not-delete.txt').read_text()=='Unrelated data'


def test_published_revision_preserves_old_folder_archive_and_decisions(tmp_path):
    engine,review,result=pdf_package(tmp_path)
    first=approve(review,result['package']);old_output=hashes(Path(first['output_path']));old_archive=hashes(Path(first['publication']['archive_path']))
    original=engine.store.version(result['documents'][0]['document_id'],1)
    run=Decisions(engine).revise(original['document_id'],1,'Use clearer wording')
    engine.execute(run)
    current=review.status(first['package_id'])
    assert current['output_path'] is None and current['package_version']==2
    second=review.accept(first['package_id'],current['fingerprint'],True)
    verify_delivery(second)
    assert second['output_path']!=first['output_path'] and second['output_path'].endswith('__v0002')
    assert hashes(Path(first['output_path']))==old_output and hashes(Path(first['publication']['archive_path']))==old_archive
    assert engine.store.version(original['document_id'],1)==original and decisions_count(review)==6


def test_published_files_are_immutable_and_retry_does_not_repair_tampering(tmp_path):
    engine,review,result=pdf_package(tmp_path)
    accepted=approve(review,result['package']);target=Path(accepted['output_path'])/'member_002.pdf'
    target.write_bytes(b'changed after publication')
    with pytest.raises(ValueError,match='hash'):
        review.accept(accepted['package_id'],accepted['fingerprint'],True)
    assert target.read_bytes()==b'changed after publication' and decisions_count(review)==3
    assert review.status(accepted['package_id'])['validation_errors']


def test_process_exit_after_output_rename_recovers_without_second_decision(tmp_path):
    import subprocess,sys
    engine,review,result=pdf_package(tmp_path)
    status=review.status(result['package']['package_id'])
    program='''import json,os,sys
from pathlib import Path
from synthdoc.config import Settings
from synthdoc.package_review import PackageReview
import synthdoc.package_publication as publication
settings=Settings.model_validate(json.loads(sys.argv[1]))
rename=publication.rename_exclusive
def interrupted(source,target):
    rename(source,target)
    if Path(target).parent==Path(settings.output_dir):
        os._exit(73)
publication.rename_exclusive=interrupted
PackageReview(settings).accept(sys.argv[2],sys.argv[3],True)
'''
    process=subprocess.run([sys.executable,'-c',program,engine.settings.model_dump_json(),status['package_id'],status['fingerprint']],capture_output=True,text=True,timeout=30)
    assert process.returncode==73,process.stderr
    saved=review.store.package(status['package_id']);pub=saved['publication']
    assert hashes(Path(pub['output_path']))=={item['output_relative']:item['sha256'] for item in pub['entries'] if item['output_relative']}
    assert decisions_count(review)==3
    result=review.accept(status['package_id'],status['fingerprint'],True)
    verify_delivery(result)
    assert decisions_count(review)==3


def test_neutral_member_names_preserve_order_for_large_supported_batches():
    from synthdoc.package_publication import member_name
    package=dict(slots=[None]*1200)
    names=[member_name(package,index) for index in range(1,1201)]
    assert names==sorted(names) and names[0]=='member_0001' and names[-1]=='member_1200'


def test_publication_helper_rejects_forged_approval_before_any_folder_write(tmp_path):
    from synthdoc.package_publication import plan,publish
    from synthdoc.package_review import fingerprint
    engine,review,result=pdf_package(tmp_path)
    package=review.store.package(result['package']['package_id'])
    package['publication']=plan(review,package)
    package['decision']=dict(action='accept',human_approved=True,fingerprint=fingerprint(package))
    package['status']='accepted'
    with pytest.raises(ValueError,match='durable approved'):
        publish(review,package)
    assert not list(Path(engine.settings.output_dir).iterdir())
    assert not list(Path(engine.settings.accepted_dir).iterdir())
    assert decisions_count(review)==0


def test_prepublication_cp2_approval_resumes_without_new_human_decision(tmp_path,monkeypatch):
    import synthdoc.package_publication as publication
    engine,review,result=pdf_package(tmp_path)
    status=review.status(result['package']['package_id']);publish=publication.publish
    monkeypatch.setattr(publication,'publish',lambda service,package:None)
    accepted=review.accept(status['package_id'],status['fingerprint'],True)
    package=review.store.package(status['package_id']);package.pop('publication')
    with review.store.transaction():
        review._save(package)
    original=[engine.store.version(item['document_id'],1) for item in result['documents']]
    assert accepted['publication_pending'] and not hashes(Path(engine.settings.output_dir))
    monkeypatch.setattr(publication,'publish',publish)
    recovered=review.accept(status['package_id'],status['fingerprint'],True)
    verify_delivery(recovered)
    assert decisions_count(review)==3
    assert [engine.store.version(item['document_id'],1) for item in result['documents']]==original
