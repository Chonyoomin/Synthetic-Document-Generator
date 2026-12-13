from pathlib import Path

import pytest
from pypdf import PdfReader

from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.decisions import Decisions
from synthdoc.engine import Engine
from synthdoc.pdf import digest
from helpers import FakeBackend
from test_contracts import settings_data


@pytest.fixture
def pdf_engine(tmp_path):
    data=settings_data(tmp_path)
    data['native_library_dir']=str(Path('.runtime/pdf/lib').resolve())
    engine=Engine(Settings.model_validate(data),FakeBackend())
    return engine


def generated(engine,words=80):
    run_id=engine.submit(Request(topic='Fictional account',target_words=words))
    result=engine.execute(run_id)
    version=result['documents'][0]
    assert version['status']=='pending_human_review',version['issues']
    return version


def test_completed_pdf_waits_for_human_acceptance(pdf_engine):
    engine=pdf_engine
    version=generated(engine)
    reader=PdfReader(version['pdf_path'])
    assert dict(reader.metadata)=={'/Title':version['content']['title']}
    assert version['provenance_location']=='internal'
    assert list(Path(engine.settings.accepted_dir).iterdir())==[]
    decision=Decisions(engine)
    accepted=decision.accept(version['document_id'],version['version'])
    path=Path(accepted['decision']['accepted_path'])
    assert path.exists()
    assert digest(path)==version['pdf_hash']
    assert decision.accept(version['document_id'],1)==accepted
    assert len(engine.store.events(version['run_id'],'decision'))==1


def test_tampered_or_unfinished_pdf_cannot_be_accepted(pdf_engine):
    version=generated(pdf_engine)
    Path(version['pdf_path']).write_bytes(b'changed')
    with pytest.raises(ValueError,match='changed'):
        Decisions(pdf_engine).accept(version['document_id'],1)
    assert list(Path(pdf_engine.settings.accepted_dir).iterdir())==[]
    unfinished=pdf_engine.store.create_version(version['run_id'])
    with pytest.raises(ValueError,match='completed PDF'):
        Decisions(pdf_engine).accept(unfinished['document_id'],1)


def test_approval_recovers_after_publish_before_database_commit(pdf_engine,monkeypatch):
    version=generated(pdf_engine)
    decisions=Decisions(pdf_engine)
    commit=pdf_engine.store.commit_decision
    def broken(*args,**kwargs):
        raise OSError('Database unavailable after PDF publish')
    monkeypatch.setattr(pdf_engine.store,'commit_decision',broken)
    with pytest.raises(OSError):
        decisions.accept(version['document_id'],1)
    assert pdf_engine.store.version(version['document_id'],1)['status']=='approval_in_progress'
    assert len(list(Path(pdf_engine.settings.accepted_dir).glob('*.pdf')))==1
    monkeypatch.setattr(pdf_engine.store,'commit_decision',commit)
    assert decisions.accept(version['document_id'],1)['status']=='accepted'
    assert len(pdf_engine.store.events(version['run_id'],'decision'))==1


def test_reject_and_revision_preserve_exact_version(pdf_engine):
    original=generated(pdf_engine)
    decisions=Decisions(pdf_engine)
    accepted=decisions.accept(original['document_id'],1)
    old_hash=digest(accepted['decision']['accepted_path'])
    run_id=decisions.revise(original['document_id'],1,'Improve the ending')
    revised=pdf_engine.execute(run_id)['documents'][0]
    assert revised['version']==2 and revised['parent_version']==1
    assert revised['status']=='pending_human_review'
    assert revised['feedback']=='Improve the ending'
    assert digest(accepted['decision']['accepted_path'])==old_hash
    assert decisions.reject(original['document_id'],2)['status']=='rejected'
    with pytest.raises(ValueError):
        decisions.accept(original['document_id'],2)
    assert len(list(Path(pdf_engine.settings.accepted_dir).glob('*.pdf')))==1


def test_render_failure_is_bounded_and_never_pending(pdf_engine,monkeypatch):
    import weasyprint
    def broken(*args,**kwargs):
        raise ValueError('Renderer failed')
    monkeypatch.setattr(weasyprint.HTML,'write_pdf',broken)
    run_id=pdf_engine.submit(Request(topic='fiction',target_words=80))
    version=pdf_engine.execute(run_id)['documents'][0]
    assert version['status']=='failed'
    assert version['render_attempts']==2
    assert len(pdf_engine.store.events(run_id,'render_failed'))==2
    pdf_engine.execute(run_id)
    assert len(pdf_engine.store.events(run_id,'render_failed'))==2
    assert list(Path(pdf_engine.settings.accepted_dir).iterdir())==[]


def test_generated_html_is_escaped_and_remote_assets_are_blocked(pdf_engine,tmp_path):
    pdf_engine.router.backend.responses['Content'].append(dict(title='<script>literal title</script>',paragraphs=[' '.join(f'word{i}' for i in range(80))],refusal=''))
    version=generated(pdf_engine)
    assert '<script>literal title</script>' in PdfReader(version['pdf_path']).pages[0].extract_text()
    root=tmp_path/'templates'
    root.mkdir()
    (root/'style.css').write_text('body {font-size: 10pt}')
    (root/'narrative.html').write_text('<img src="https://example.invalid/image.png"><h1>{{ content.title }}</h1>{% for p in content.paragraphs %}<p>{{ p }}</p>{% endfor %}')
    pdf_engine.settings.templates_dir=str(root)
    run_id=pdf_engine.submit(Request(topic='fiction',target_words=80))
    bad=pdf_engine.execute(run_id)['documents'][0]
    assert bad['status']=='failed'
    assert 'external asset' in bad['issues'][-1]['fix']


def test_resume_recovers_interrupted_version_initialization(pdf_engine):
    request=Request(topic='fiction',target_words=80,quantity=2)
    run=pdf_engine.store.create_run(request.model_dump(),pdf_engine.settings.model_dump())
    pdf_engine.store.create_version(run['id'])
    result=pdf_engine.execute(run['id'])
    assert len(result['documents'])==2
    assert result['run']['counts']=={'pending_human_review':2}


def test_long_paragraph_survives_page_breaks_and_footer_validation(pdf_engine):
    pdf_engine.settings.models['large'].output_tokens=16000
    version=generated(pdf_engine,2000)
    assert len(PdfReader(version['pdf_path']).pages)>1
    assert version['status']=='pending_human_review'
