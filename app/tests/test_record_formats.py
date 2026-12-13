from pathlib import Path

import pytest
from pypdf import PdfReader

from synthdoc.config import Settings
from synthdoc.contracts import Content, parse_category_request, validate_category_content
from synthdoc.fixtures import generate_identity
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.record_formats import RECORD_TYPES
from synthdoc.rendering import TemplateRegistry, render_local
from helpers import FakeBackend
from test_contracts import settings_data


def record_content(kind, person_id):
    defaults = {
        'patient_id': person_id, 'encounter_id': 'ENC-X014', 'date': '2026-08-14',
        'author': 'Dr. Elin Varo', 'reason': 'Follow-up for a reported symptom',
        'findings': 'Observation recorded without intervention',
        'assessment': 'Status remains undetermined', 'plan': 'Follow-up status recorded',
        'test_id': 'TST-X014', 'collected_at': '2026-08-14T09:00:00+00:00',
        'resulted_at': '2026-08-14T11:00:00+00:00',
        'interpreting_author': 'Dr. Elin Varo', 'case_id': 'CASE-X014',
        'incident_id': 'INC-X014', 'reported_at': '2026-08-14T11:00:00+00:00',
        'occurred_at': '2026-08-14T08:00:00+00:00', 'location': 'Sector A-12',
        'status': 'Open', 'involved_person_id': person_id, 'involved_role': 'Witness',
        'interviewee_id': person_id, 'interviewer': 'Aven Cor',
        'started_at': '2026-08-14T10:00:00+00:00', 'witness_id': person_id,
        'recorded_at': '2026-08-14T12:00:00+00:00', 'prepared_by': 'Aven Cor',
        'activity': 'Reviewed the reported sequence', 'observations': 'Account retained',
        'next_steps': 'Review additional account', 'item_id': 'ITEM-X014',
        'item_description': 'Sealed blue envelope', 'collected_by': 'Aven Cor',
    }
    category = next(category for category, name in RECORD_TYPES if name == kind)
    fields = [{'label': key, 'value': defaults[key]} for key in RECORD_TYPES[category, kind][1]]
    tables = []
    if kind in {'laboratory_report', 'test_result'}:
        tables = [{'table_id': 'results', 'title': 'Results',
                   'columns': [{'key': 'test', 'label': 'Test'}, {'key': 'result', 'label': 'Result'}],
                   'rows': [['Marker Q', 'Undetermined']]}]
    if kind == 'evidence_log':
        tables = [{'table_id': 'custody', 'title': 'Custody history',
                   'columns': [{'key': key, 'label': key.title()} for key in ('timestamp', 'from', 'to', 'purpose')],
                   'rows': [['2026-08-14T09:30:00+00:00', 'Aven Cor', 'Bela Tor', 'Storage']]}]
    return {'title': f'{kind.replace("_", " ").title()} X014',
            'fields': fields, 'paragraphs': ['The account was recorded in chronological order.'],
            'tables': tables}


@pytest.mark.parametrize('category,kind', RECORD_TYPES)
def test_record_types_validate_and_select_distinct_pdf_templates(category, kind):
    person = generate_identity(1, job_id='JOB_RECORD_TYPES')
    request = parse_category_request({'category': category, 'artifact_type': kind, 'prompt': 'Invented record'})
    content = Content.model_validate(record_content(kind, person.identity_id))
    validate_category_content(request, content, [person])
    html, spec, version = TemplateRegistry().render_html(content.model_dump(), category, kind)
    assert spec.template_id == f'{category}__{kind}'
    assert spec.default_format == 'pdf'
    assert len(version) == 16
    assert content.title in html
    assert 'SYNTHETIC FICTIONAL DOCUMENT' not in html


def test_record_validation_rejects_missing_fields_identity_dates_and_custody():
    person = generate_identity(1, job_id='JOB_RECORD_INVALID')
    request = parse_category_request({'category': 'investigation', 'artifact_type': 'evidence_log', 'prompt': 'Invented log'})
    data = record_content('evidence_log', person.identity_id)
    data['fields'] = [field for field in data['fields'] if field['label'] != 'item_id']
    with pytest.raises(ValueError, match='item_id'):
        validate_category_content(request, Content.model_validate(data), [person])
    data = record_content('evidence_log', person.identity_id)
    data['tables'][0]['rows'][0][0] = '2026-08-13T09:30:00+00:00'
    with pytest.raises(ValueError, match='before collection'):
        validate_category_content(request, Content.model_validate(data), [person])
    medical = record_content('clinical_note', person.identity_id)
    medical['fields'][0]['value'] = 'PERSON_999999'
    clinical = parse_category_request({'category': 'medical', 'artifact_type': 'clinical_note', 'prompt': 'Invented note'})
    with pytest.raises(ValueError, match='patient_id'):
        validate_category_content(clinical, Content.model_validate(medical), [person])
    incident = record_content('incident_report', person.identity_id)
    for field in incident['fields']:
        if field['label'] == 'reported_at':
            field['value'] = '2026-08-13T11:00:00+00:00'
    police = parse_category_request({'category': 'legal', 'artifact_type': 'incident_report', 'prompt': 'Invented incident'})
    with pytest.raises(ValueError, match='occurred_at'):
        validate_category_content(police, Content.model_validate(incident), [person])


def test_record_request_rejects_unsupported_format_and_type():
    with pytest.raises(ValueError, match='PDF output'):
        parse_category_request({'category': 'investigation', 'artifact_type': 'case_note',
                                'prompt': 'Invented case', 'output_formats': ['png']})
    with pytest.raises(ValueError, match='not supported'):
        parse_category_request({'category': 'investigation', 'artifact_type': 'unknown_record', 'prompt': 'Invented case'})


def test_optional_record_fields_only_render_when_present():
    person = generate_identity(1, job_id='JOB_RECORD_OPTIONAL')
    content = record_content('case_note', person.identity_id)
    registry = TemplateRegistry()
    plain, _, _ = registry.render_html(content, 'investigation', 'case_note')
    assert 'Additional details' not in plain
    content['fields'].append({'label': 'review_status', 'value': 'Pending'})
    expanded, _, _ = registry.render_html(content, 'investigation', 'case_note')
    assert 'Additional details' in expanded
    assert 'Pending' in expanded


def test_medical_record_blocks_actionable_dose_and_requires_undetermined_risk():
    person = generate_identity(1, job_id='JOB_RECORD_SAFETY')
    request = parse_category_request({'category': 'medical', 'artifact_type': 'clinical_note', 'prompt': 'Invented note'})
    data = record_content('clinical_note', person.identity_id)
    data['paragraphs'] = ['Administer 15 mg now.']
    with pytest.raises(ValueError, match='dosing'):
        validate_category_content(request, Content.model_validate(data), [person])
    data['paragraphs'] = ['The risk status remains undetermined.']
    data['fields'].append({'label': 'dose_risk', 'value': 'Low'})
    with pytest.raises(ValueError, match='undetermined'):
        validate_category_content(request, Content.model_validate(data), [person])


def test_record_rejects_visible_rendering_plan_and_fixed_page_labels():
    person = generate_identity(1, job_id='JOB_RECORD_PAGE_PLAN')
    request = parse_category_request({'category': 'legal', 'artifact_type': 'police_report', 'prompt': 'Invented dossier'})
    data = record_content('police_report', person.identity_id)
    data['fields'].append({'label': 'rendering_plan', 'value': 'Six pages'})
    with pytest.raises(ValueError, match='layout instructions'):
        validate_category_content(request, Content.model_validate(data), [person])
    data['fields'].pop()
    data['paragraphs'][0] = 'Page 1 of 6 — Case overview.'
    with pytest.raises(ValueError, match='page numbers'):
        validate_category_content(request, Content.model_validate(data), [person])


def test_intent_agent_routes_explicit_police_report_after_intent_call(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].append({'category': 'document'})
    result = IntentAgent(settings, backend).plan('Create a police report about an invented event')
    assert [call['schema'] for call in backend.calls] == ['IntentSlots']
    assert result['route'] == 'artifact'
    assert result['request']['category'] == 'legal'
    assert result['request']['artifact_type'] == 'police_report'


def test_record_pdf_and_human_gate(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.native_library_dir = str((Path(__file__).parents[2] / '.runtime/pdf/lib').resolve())
    settings.output_dir = str(tmp_path / 'output')
    person = generate_identity(1, job_id='JOB_RECORD_PDF')
    content = record_content('evidence_log', person.identity_id)
    path = tmp_path / 'record.pdf'
    rendered = render_local(content, 'investigation', path, platform='evidence_log', native_library_dir=settings.native_library_dir)
    text = ''.join(page.extract_text() for page in PdfReader(path).pages)
    assert dict(PdfReader(path).metadata) == {'/Title': content['title']}
    assert '/Metadata' not in PdfReader(path).trailer['/Root']
    assert rendered['pages'] >= 1
    assert 'custody history' in text.lower()
    assert 'ITEM-X014' in text
    assert 'SYNTHETIC' not in text
    backend = FakeBackend()
    backend.responses['Content'].append(content)
    request = parse_category_request({'category': 'investigation', 'artifact_type': 'evidence_log',
                                      'prompt': 'Invented evidence log', 'job_id': 'JOB_RECORD_PDF',
                                      'target_words': 21})
    workflow = ArtifactWorkflow(settings, backend)
    result = workflow.run(request, require_human_review=True)
    assert result['status'] == 'pending_human_review'
    assert result['artifacts'][0]['template_id'] == 'investigation__evidence_log'
    assert result['record_format']['source_use'] == 'structure_only'
    assert not (Path(settings.accepted_dir) / 'investigation' / 'JOB_RECORD_PDF_ART_000001.pdf').exists()
    accepted = workflow.decide_artifact('JOB_RECORD_PDF', 'ART_000001', 'accept')
    assert accepted['status'] == 'accepted'
    assert accepted['record_format']['source_urls']
    assert Path(accepted['artifacts'][0]['path']).read_bytes() == Path(accepted['artifacts'][0]['draft_path']).read_bytes()
    assert Path(accepted['output_path']).read_bytes() == Path(accepted['artifacts'][0]['path']).read_bytes()
    assert workflow.decide_artifact('JOB_RECORD_PDF', 'ART_000001', 'accept')['output_path'] == accepted['output_path']


def test_long_record_pdf_paginates_without_losing_narrative(tmp_path):
    person = generate_identity(1, job_id='JOB_RECORD_LONG')
    content = record_content('case_note', person.identity_id)
    content['paragraphs'] = [' '.join(f'event{i:04d}' for i in range(1400))]
    path = tmp_path / 'long-record.pdf'
    result = render_local(content, 'investigation', path, platform='case_note',
                          native_library_dir=str((Path(__file__).parents[2] / '.runtime/pdf/lib').resolve()))
    text = ' '.join(page.extract_text() or '' for page in PdfReader(path).pages)
    assert result['pages'] >= 2
    assert 'event0000' in text
    assert 'event1399' in text
