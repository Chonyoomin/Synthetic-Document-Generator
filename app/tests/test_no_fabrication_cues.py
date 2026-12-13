import copy
from pathlib import Path

import pytest
from pypdf import PdfReader

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.fixtures import generate_identity
from synthdoc.new_workflow import ArtifactWorkflow, ORIGIN_CUE, presentation_content
from synthdoc.rendering import TemplateRegistry, render_local
from test_contracts import settings_data
from test_new_workflow import fixture_renderer


def test_ordinary_screenshot_has_no_fabrication_label():
    registry = TemplateRegistry()
    html, _, _ = registry.render_html({'title': 'Book swap', 'messages': []},
                                      'messaging', 'discord', marker=False)

    assert 'fictional' not in html.lower()
    assert 'synthetic' not in html.lower()
    assert 'sample' not in html.lower()


def test_official_record_omits_visible_provenance():
    registry = TemplateRegistry()
    html, _, _ = registry.render_html({'title': 'Clinical note', 'fields': []},
                                      'medical', marker=False)

    assert 'SYNTHETIC FICTIONAL DOCUMENT' not in html
    assert 'Fictional Health Record' not in html
    assert 'synthetic data' not in html


def test_visible_marker_configuration_is_rejected(tmp_path):
    with pytest.raises(ValueError, match='Visible synthetic markers are disabled'):
        Settings.model_validate(dict(settings_data(tmp_path), visible_synthetic_marker=True))


def test_origin_check_allows_subject_matter_words():
    assert ORIGIN_CUE.search('This is a fictional sample document')
    assert not ORIGIN_CUE.search('The report discusses synthetic fibers in a fictional novel.')


@pytest.mark.parametrize('category', ['medical', 'medical_record', 'insurance', 'financial', 'corporate', 'civil_records'])
def test_builtin_records_have_no_default_origin_labels(category):
    html, _, _ = TemplateRegistry().render_html({'title': 'Case record', 'fields': []}, category)
    assert not any(label in html.lower() for label in ('fictional', 'synthetic', 'not a real', 'fake document'))


def test_visible_copy_uses_person_name_and_keeps_source_ids():
    identity = {'identity_id': 'PERSON_000001', 'name': 'Kristin Silva'}
    source = {'title': 'Cardiology Evaluation', 'paragraphs': ['PERSON_000001 attended.'],
              'fields': [{'label': 'patient_id', 'value': 'PERSON_000001'}],
              'messages': [{'sender': 'PERSON_000001', 'text': 'Hello PERSON_000001'}]}
    original = copy.deepcopy(source)
    displayed = presentation_content(source, [identity])
    assert displayed['fields'] == [{'label': 'patient', 'value': 'Kristin Silva'}]
    assert displayed['paragraphs'] == ['Kristin Silva attended.']
    assert displayed['messages'][0]['text'] == 'Hello Kristin Silva'
    assert source == original


def test_medical_pdf_has_no_origin_label_or_internal_id(tmp_path):
    library = Path(__file__).parents[2] / '.runtime/pdf/lib'
    if not library.is_dir():
        pytest.skip('Native WeasyPrint libraries are unavailable')
    content = presentation_content({'title': 'Cardiology Evaluation', 'paragraphs': [],
                                    'fields': [{'label': 'patient_id', 'value': 'PERSON_000001'},
                                               {'label': 'diagnosis', 'value': 'Dilated cardiomyopathy'}]},
                                   [{'identity_id': 'PERSON_000001', 'name': 'Kristin Silva'}])
    output = tmp_path / 'clinical.pdf'
    artifact = render_local(content, 'medical', output, native_library_dir=library)
    text = ''.join(page.extract_text() for page in PdfReader(output).pages)
    assert artifact['synthetic'] is True
    assert 'Kristin Silva' in text
    assert 'PERSON_' not in text
    assert not any(label in text.lower() for label in ('fictional', 'synthetic', 'not a real', 'fake'))


def test_medical_workflow_keeps_internal_provenance_and_clean_pdf(tmp_path):
    library = Path(__file__).parents[2] / '.runtime/pdf/lib'
    if not library.is_dir():
        pytest.skip('Native WeasyPrint libraries are unavailable')
    settings = Settings.model_validate(dict(settings_data(tmp_path), native_library_dir=str(library)))
    backend = FakeBackend()
    identity = generate_identity(1, job_id='JOB_CLEAN_MEDICAL').identity_id
    backend.responses['Content'].append({
        'title': 'Cardiology Evaluation',
        'paragraphs': [' '.join(f'word{i}' for i in range(50))],
        'fields': [{'label': 'patient_id', 'value': identity},
                   {'label': 'date', 'value': '2026-11-30'},
                   {'label': 'diagnosis', 'value': 'Dilated cardiomyopathy'},
                   {'label': 'encounter_id', 'value': 'ENC-A014'},
                   {'label': 'author', 'value': 'Dr. Elin Varo'},
                   {'label': 'reason', 'value': 'Evaluation of a reported concern'},
                   {'label': 'findings', 'value': 'Observation recorded without intervention'},
                   {'label': 'assessment', 'value': 'Status remains undetermined'},
                   {'label': 'plan', 'value': 'Follow-up status recorded'}],
    })
    result = ArtifactWorkflow(settings, backend).run(
        Request(job_id='JOB_CLEAN_MEDICAL', category='medical', artifact_type='clinical_note',
                output_formats=['pdf'], topic='Cardiology evaluation', target_words=80),
        require_human_review=True,
    )
    assert result['status'] == 'pending_human_review'
    assert result['synthetic'] is True
    assert result['content']['fields'][0]['value'] == identity
    text = ''.join(page.extract_text() for page in PdfReader(result['artifacts'][0]['path']).pages)
    assert 'Cardiology Evaluation' in text and 'Dilated cardiomyopathy' in text
    assert identity not in text
    assert 'PATIENT' in text and result['identity']['name'] in text
    assert not any(label in text.lower() for label in ('fictional', 'synthetic', 'not a real', 'fake'))


def test_self_referential_disclaimer_is_revised_before_publish(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['Content'].append({
        'title': 'This is a fictional sample',
        'paragraphs': [' '.join(f'word{i}' for i in range(80))],
    })

    result = ArtifactWorkflow(settings, backend, fixture_renderer).run(
        Request(category='document', topic='A community meeting', target_words=80),
    )

    assert result['status'] == 'approved'
    assert result['attempts'] == 2
    assert any(item['criterion'] == 'self_reference' for item in result['corrections'][0]['findings'])
