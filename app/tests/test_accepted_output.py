from pathlib import Path

import pytest

from synthdoc.config import Settings,load_settings
from synthdoc.contracts import Request
from synthdoc.decisions import Decisions
from synthdoc.engine import Engine
from synthdoc.pdf import digest
from helpers import FakeBackend
from test_contracts import settings_data


@pytest.fixture
def engine(tmp_path):
    data=settings_data(tmp_path)
    data.update(output_dir=str(tmp_path/'output'),native_library_dir=str(Path('.runtime/pdf/lib').resolve()))
    instance=Engine(Settings.model_validate(data),FakeBackend())
    yield instance
    instance.store.close()


def generate(engine):
    return engine.execute(engine.submit(Request(topic='Invented account',target_words=80)))['documents'][0]


def test_only_human_acceptance_exports_identical_bytes_and_repeats_are_idempotent(engine):
    doc=generate(engine)
    output=Path(engine.settings.output_dir)
    assert doc['status']=='pending_human_review'
    assert not list(output.iterdir())
    decisions=Decisions(engine)
    accepted=decisions.accept(doc['document_id'],1)
    target=Path(accepted['output_path'])
    assert target.parent==output
    assert target.name==f"{doc['document_id']}__1.pdf"
    assert target.read_bytes()==Path(doc['pdf_path']).read_bytes()
    assert digest(target)==doc['pdf_hash']==digest(accepted['decision']['accepted_path'])
    assert decisions.accept(doc['document_id'],1)==accepted
    assert len(engine.store.events(doc['run_id'],'decision'))==1
    assert len(engine.store.events(doc['run_id'],'accepted_output_published'))==1


def test_pending_and_rejected_versions_cannot_export(engine):
    doc=generate(engine)
    with pytest.raises(ValueError,match='human-accepted'):
        Decisions(engine).publish_output(doc)
    rejected=Decisions(engine).reject(doc['document_id'],1)
    with pytest.raises(ValueError,match='human-accepted'):
        Decisions(engine).publish_output(rejected)
    assert not list(Path(engine.settings.output_dir).iterdir())


def test_output_collision_never_overwrites_and_can_recover_without_another_decision(engine):
    doc=generate(engine)
    target=Path(engine.settings.output_dir)/f"{doc['document_id']}__1.pdf"
    target.write_bytes(b'existing unrelated bytes')
    with pytest.raises(ValueError,match='different bytes'):
        Decisions(engine).accept(doc['document_id'],1)
    assert target.read_bytes()==b'existing unrelated bytes'
    assert engine.store.version(doc['document_id'],1)['status']=='accepted'
    target.unlink()
    recovered=Decisions(engine).accept(doc['document_id'],1)
    assert digest(recovered['output_path'])==doc['pdf_hash']
    assert len(engine.store.events(doc['run_id'],'decision'))==1


def test_export_failure_after_human_decision_is_recoverable(engine,monkeypatch):
    doc=generate(engine)
    import synthdoc.decisions as module
    original=module.os.link
    output=Path(engine.settings.output_dir)
    def interrupted(source,destination):
        if Path(destination).parent==output:
            raise OSError('Interrupted output export')
        return original(source,destination)
    monkeypatch.setattr(module.os,'link',interrupted)
    with pytest.raises(OSError,match='Interrupted output'):
        Decisions(engine).accept(doc['document_id'],1)
    assert engine.store.version(doc['document_id'],1)['status']=='accepted'
    assert not list(output.iterdir())
    monkeypatch.setattr(module.os,'link',original)
    recovered=Decisions(engine).accept(doc['document_id'],1)
    assert Path(recovered['output_path']).is_file()
    assert len(engine.store.events(doc['run_id'],'decision'))==1


def test_previously_accepted_document_can_be_exported_without_a_new_decision(engine):
    engine.settings.output_dir=None
    doc=generate(engine)
    accepted=Decisions(engine).accept(doc['document_id'],1)
    old_path=accepted['decision']['accepted_path']
    decision=accepted['decision'].copy()
    engine.settings.output_dir=str(Path(engine.settings.data_dir).parent/'new-output')
    exported=Decisions(engine).accept(doc['document_id'],1)
    assert exported['decision']==decision
    assert digest(old_path)==digest(exported['output_path'])==doc['pdf_hash']
    assert len(engine.store.events(doc['run_id'],'decision'))==1


def test_draft_and_accepted_tampering_prevent_output_publication(engine):
    doc=generate(engine)
    Path(doc['pdf_path']).write_bytes(b'changed')
    with pytest.raises(ValueError,match='changed'):
        Decisions(engine).accept(doc['document_id'],1)
    assert not list(Path(engine.settings.output_dir).iterdir())
    doc=generate(engine)
    accepted=Decisions(engine).accept(doc['document_id'],1)
    Path(accepted['output_path']).unlink()
    Path(accepted['decision']['accepted_path']).write_bytes(b'changed')
    with pytest.raises(ValueError,match='changed'):
        Decisions(engine).accept(doc['document_id'],1)
    assert not list(Path(engine.settings.output_dir).iterdir())


def test_unsafe_output_paths_and_symlinks_are_rejected(tmp_path):
    for output in (tmp_path,tmp_path/'data',tmp_path/'data'/'drafts',tmp_path/'data'/'drafts'/'exports'):
        with pytest.raises(ValueError,match='Output cannot'):
            Settings.model_validate(dict(settings_data(tmp_path),output_dir=str(output)))
    real=tmp_path/'real'
    real.mkdir()
    link=tmp_path/'linked'
    link.symlink_to(real,target_is_directory=True)
    settings=Settings.model_validate(dict(settings_data(tmp_path),output_dir=str(link)))
    with pytest.raises(ValueError,match='symlinks'):
        settings.prepare()


def test_normal_config_publishes_to_output_while_explicit_fixtures_stay_isolated(tmp_path):
    from synthdoc.fixtures import fixture_settings
    settings=load_settings(Path('app/synthdoc/codex.yaml'))
    assert Path(settings.output_dir)==Path('output')
    assert fixture_settings(tmp_path/'demo').output_dir is None
