from pathlib import Path

import pytest
from pypdf import PdfReader

from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.decisions import Decisions
from synthdoc.engine import Engine
from synthdoc.pdf import digest,validate_pdf
from helpers import FakeBackend
from test_contracts import settings_data


def clean_engine(tmp_path):
    data=settings_data(tmp_path)
    data.update(native_library_dir=str(Path('.runtime/pdf/lib').resolve()),visible_synthetic_marker=False)
    backend=FakeBackend()
    backend.responses['Content'].append(dict(title='Incident Report',paragraphs=[' '.join(f'word{i}' for i in range(80))],refusal=''))
    return Engine(Settings.model_validate(data),backend)


def test_unmarked_pdf_has_no_banner_footer_or_embedded_provenance(tmp_path):
    engine=clean_engine(tmp_path)
    run_id=engine.submit(Request(topic='Invented incident',target_words=80))
    version=engine.execute(run_id)['documents'][0]
    assert version['status']=='pending_human_review'
    reader=PdfReader(version['pdf_path'])
    text='\n'.join(p.extract_text() for p in reader.pages)
    assert 'SYNTHETIC FICTIONAL DOCUMENT' not in text
    assert version['document_id'] not in text
    assert 'Version 1' not in text
    assert dict(reader.metadata)=={'/Title':'Incident Report'}
    assert '/Metadata' not in reader.trailer['/Root']
    raw=Path(version['pdf_path']).read_bytes()
    for marker in (b'/Synthetic',b'/RunID',b'/ContentHash',b'/TemplateVersion',b'Synthetic Document System',b'WeasyPrint'):
        assert marker not in raw
    assert version['provenance_location']=='internal'
    assert version['content_sha256']
    assert engine.store.events(run_id,'review')
    assert validate_pdf(version['pdf_path'],version)==1
    assert list(Path(engine.settings.accepted_dir).iterdir())==[]
    accepted=Decisions(engine).accept(version['document_id'],1)
    assert digest(accepted['decision']['accepted_path'])==version['pdf_hash']


def test_internal_provenance_validation_still_checks_content_and_metadata(tmp_path):
    engine=clean_engine(tmp_path)
    run_id=engine.submit(Request(topic='Invented incident',target_words=80))
    version=engine.execute(run_id)['documents'][0]
    modified=dict(version,content_sha256='wrong')
    with pytest.raises(ValueError,match='Internal content'):
        validate_pdf(version['pdf_path'],modified)
    from pypdf import PdfWriter

    writer=PdfWriter(clone_from=version['pdf_path'])
    writer.add_metadata({'/Author':'Synthetic Document System'})
    path=tmp_path/'changed.pdf'
    writer.write(path)
    with pytest.raises(ValueError,match='generation metadata'):
        validate_pdf(path,version)


def test_marker_preference_instructs_codex_prose_presentation(tmp_path):
    engine=clean_engine(tmp_path)
    captured=[]
    original=engine.router.backend.invoke
    def invoke(spec,effort,schema,messages,output_tokens):
        captured.append(messages[0]['content'])
        return original(spec,effort,schema,messages,output_tokens)
    engine.router.backend.invoke=invoke
    run_id=engine.submit(Request(topic='Invented incident',target_words=80))
    engine.execute(run_id)
    assert len(captured)==3
    assert all('omit synthetic/fictional/fabrication labels' in message for message in captured)
