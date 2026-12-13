import hashlib
import json
from pathlib import Path

import pytest
from pypdf import PdfWriter

from helpers import FakeBackend, report
from synthdoc.config import Settings
from synthdoc.contracts import Request, parse_category_request
from synthdoc.fixtures import generate_identity
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.storage import Store
from test_contracts import settings_data
from test_new_workflow import fixture_renderer


def local_renderer(content, category, path, **options):
    writer = PdfWriter()
    writer.add_blank_page(width=390, height=844)
    writer.write(path)
    return dict(path=str(path), format=options['output_format'], synthetic=True,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                template_id=category, template_version='1')


def test_empty_category_output_formats_are_rejected_before_generation():
    with pytest.raises(ValueError):
        parse_category_request({
            'category': 'medical', 'topic': 'Fictional record', 'output_formats': [],
        })


def test_invalid_message_identity_timestamp_and_counts_cannot_pass_semantic_approval(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    invalid = dict(title='Fictional chat', paragraphs=[], fields=[], messages=[dict(
        sender='UNKNOWN_PERSON', timestamp='not a timestamp',
        text=' '.join(f'word{i}' for i in range(80)),
    )])
    backend.responses['Content'].extend([invalid] * settings.limits.attempts)
    request = Request(
        category='messaging', topic='Fictional chat', target_words=80,
        participants={'minimum': 2, 'maximum': 4},
        message_count={'minimum': 5, 'maximum': 20},
    )

    result = ArtifactWorkflow(settings, backend, local_renderer).run(request)

    assert result['status'] == 'quarantined'
    assert result['findings']
    assert result['artifacts'] == []


def test_one_sided_messages_pass_with_two_identities_and_one_sender(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 1.0
    backend = FakeBackend()
    job_id = 'JOB_ONE_SIDED'
    sender = generate_identity(1, job_id=job_id).identity_id
    messages = [dict(sender=sender, timestamp=f'2026-11-25T12:{index:02d}:00+00:00',
                     text=f'Message {index} asks for help now') for index in range(8)]
    backend.responses['Plan'].append(dict(brief='Fictional unanswered thread', constraints=[],
                                          complexity='simple'))
    backend.responses['Content'].append(dict(title='Messages', paragraphs=[], messages=messages))
    request = Request(job_id=job_id, category='messaging', prompt='One-sided text exchange with no replies',
                      target_words=sum(len(message['text'].split()) for message in messages),
                      participants={'minimum': 2, 'maximum': 2},
                      message_count={'minimum': 8, 'maximum': 8}, output_formats=['png'])

    result = ArtifactWorkflow(settings, backend, fixture_renderer).run(request, require_human_review=True)

    assert result['status'] == 'pending_human_review'
    assert result['attempts'] == 1
    assert result['findings'] == []
    assert len(result['identities']) == 2
    assert len({message['sender'] for message in result['content']['messages']}) == 1
    assert Path(result['artifacts'][0]['path']).is_file()


def test_unanswered_final_question_keeps_two_active_speakers(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    job_id = 'JOB_OPEN_QUESTION_TWO_SENDERS'
    first = generate_identity(1, job_id=job_id).identity_id
    second = generate_identity(2, job_id=job_id).identity_id
    backend.responses['Content'].append(dict(title='Messages', paragraphs=[], messages=[
        dict(sender=first, timestamp='2026-11-25T12:00:00+00:00', text='The cake has tipped again'),
        dict(sender=second, timestamp='2026-11-25T12:01:00+00:00', text='Should I bring more frosting?'),
    ]))
    chat = Request(job_id=job_id, category='messaging',
                   prompt='Two friends exchange messages and end on an unanswered question',
                   target_words=11, participants={'minimum': 2, 'maximum': 2},
                   message_count={'minimum': 2, 'maximum': 2}, output_formats=['png'])

    result = ArtifactWorkflow(settings, backend, fixture_renderer).run(chat, require_human_review=True)

    assert result['status'] == 'pending_human_review'
    assert {message['sender'] for message in result['content']['messages']} == {first, second}
    assert len(result['turn_plan']['turns']) == 2


def test_multi_sender_request_still_requires_requested_sender_count(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    job_id = 'JOB_TWO_SENDERS'
    sender = generate_identity(1, job_id=job_id).identity_id
    message = dict(sender=sender, timestamp='2026-11-25T12:00:00+00:00', text='Please answer now')
    backend.responses['Content'].extend([dict(title='Messages', paragraphs=[], messages=[message])] * settings.limits.attempts)

    with pytest.raises(ValueError, match='active participants'):
        ArtifactWorkflow(settings, backend, fixture_renderer).run(dict(
            job_id=job_id, category='messaging', prompt='Exchange between two active senders',
            target_words=3, participants={'minimum': 2, 'maximum': 2},
            message_count={'minimum': 1, 'maximum': 1}, output_formats=['png']))
    assert backend.calls == []


def test_invalid_content_schema_receives_bounded_correction(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['Content'].append({'paragraphs': ['missing required title']})

    result = ArtifactWorkflow(settings, backend, local_renderer).run(
        Request(topic='Fictional report', target_words=80),
    )

    assert result['status'] == 'approved'
    assert result['attempts'] == 2
    calls = [call for call in backend.calls if call['schema'] == 'Content']
    assert len(calls) == 2
    assert calls[1]['payload']['findings']


def test_reported_usage_above_allowance_stops_further_calls(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.usage = {'input_tokens': 1000000, 'output_tokens': 1000000, 'total_tokens': 2000000}

    result = ArtifactWorkflow(settings, backend, local_renderer).run(
        Request(topic='Fictional report', target_words=80),
    )

    assert result['status'] == 'quarantined'
    assert len(backend.calls) == 1
    assert result['calls'][0]['charged_tokens'] >= 2000000


def test_batch_shares_one_job_token_budget(tmp_path):
    data = settings_data(tmp_path)
    data['limits'] = {'token_budget': 45000}
    settings = Settings.model_validate(data)
    settings.evaluation.semantic_sample_rate = 1.0
    backend = FakeBackend()
    backend.usage = {'input_tokens': 5000, 'output_tokens': 5000, 'total_tokens': 10000}

    results = ArtifactWorkflow(settings, backend, local_renderer).run_batch(
        Request(topic='Fictional reports', target_words=80, quantity=2),
    )

    assert any(result['status'] == 'quarantined' for result in results)


def test_cached_approved_artifact_is_revalidated_when_file_disappears(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    request = Request(job_id='JOB_REVIEW_CACHE', topic='Fictional report', target_words=80)
    workflow = ArtifactWorkflow(settings, FakeBackend(), local_renderer)
    first = workflow.run(request)
    assert first['status'] == 'approved'
    Path(first['artifacts'][0]['path']).unlink()

    second = workflow.run(request)

    assert second['status'] != 'approved' or all(
        Path(artifact['path']).is_file() for artifact in second['artifacts']
    )
    assert json.loads(Path(second['ground_truth_path']).read_text())['status'] == 'quarantined'
    store = Store(Path(settings.data_dir) / 'system.sqlite')
    try:
        assert store.run(first['run_id'])['status'] == 'quarantined'
    finally:
        store.close()


def test_workflow_does_not_write_through_database_symlink(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    external = tmp_path / 'outside.sqlite'
    external.write_bytes(b'')
    data = Path(settings.data_dir)
    data.mkdir()
    (data / 'system.sqlite').symlink_to(external)
    workflow = ArtifactWorkflow(settings, FakeBackend(), local_renderer)

    try:
        result = workflow.run(Request(topic='Fictional report', target_words=80))
    except ValueError:
        result = {'status': 'quarantined'}

    assert external.read_bytes() == b''
    assert result['status'] != 'approved'


def test_successful_correction_keeps_original_source_and_attempt_history(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 1.0
    backend = FakeBackend()
    backend.responses['QualityReport'].extend([report(False), report(True)])

    result = ArtifactWorkflow(settings, backend, local_renderer).run(
        Request(topic='Fictional report', target_words=80),
    )

    assert result['status'] == 'approved'
    store = Store(Path(settings.data_dir) / 'system.sqlite')
    try:
        corrections = store.records('corrections', result['run_id'])
        for table in ('identities', 'scenarios', 'artifacts', 'templates', 'evaluations', 'token_usage', 'ground_truth'):
            assert store.records(table, result['run_id'])
    finally:
        store.close()
    assert [item['attempt'] for item in corrections] == [1, 2]
    assert corrections[0]['source']
    assert corrections[0]['findings']
    assert corrections[0]['outcome'] == 'revision_needed'
    assert corrections[1]['outcome'] == 'review_passed'


def test_critical_failure_overrides_high_weighted_quality_score(tmp_path):
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), FakeBackend(), local_renderer)
    state = dict(
        evaluation=report(), identity={'synthetic': True, 'provenance': 'faker'},
        artifacts=[{'path': 'fixture.pdf'}], scenario={'brief': 'Fictional scenario'},
        findings=[{'criterion': 'identity', 'evidence': 'Unknown participant', 'fix': 'Use generated identities'}],
    )

    score = workflow._score(state)

    assert score['score'] == 100
    assert score['passed'] is False
    assert score['critical_failures'] == ['identity']


def test_template_metadata_mismatch_quarantines_rendered_artifact(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))

    def mismatched_renderer(content, category, path, **options):
        artifact = local_renderer(content, category, path, **options)
        artifact['template_id'] = 'wrong-category'
        return artifact

    result = ArtifactWorkflow(settings, FakeBackend(), mismatched_renderer).run(
        Request(topic='Fictional report', target_words=80),
    )

    assert result['status'] == 'quarantined'
    assert 'template' in result['error'].lower()
def test_non_english_request_receives_semantic_language_review(tmp_path):
    from synthdoc.config import Settings
    from synthdoc.contracts import Request
    from synthdoc.new_workflow import ArtifactWorkflow
    from helpers import FakeBackend
    from test_contracts import settings_data
    from test_new_workflow import fixture_renderer

    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 0
    backend = FakeBackend()

    result = ArtifactWorkflow(settings, backend, fixture_renderer).run(
        Request(topic='Un informe ficticio', category='document', language='es', target_words=80),
    )

    assert result['qa']['mode'] == 'semantic_review'
    assert any(call['schema'] == 'QualityReport' for call in backend.calls)
