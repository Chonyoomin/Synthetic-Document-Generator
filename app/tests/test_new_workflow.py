import json
import hashlib
from pathlib import Path

import pytest
from pypdf import PdfWriter

from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.fixtures import generate_identity
from helpers import FakeBackend, report
from test_contracts import settings_data


def fixture_renderer(content, category, path, **options):
    if options['output_format'] == 'pdf':
        writer = PdfWriter()
        writer.add_blank_page(width=390, height=844)
        writer.write(path)
    else:
        path.write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 24)
    return dict(path=str(path), format=options['output_format'], synthetic=True,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                template_id=category, template_version='1')


def medical_content(job_id):
    return dict(title='Medical record', paragraphs=[' '.join(f'word{i}' for i in range(80))],
                fields=[dict(label='patient_id', value=generate_identity(1, job_id=job_id).identity_id),
                        dict(label='date', value='2026-11-25'),
                        dict(label='summary', value='Clinical summary')])


def test_artifact_workflow_passes_generation_scope_and_writes_ground_truth(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 1.0
    backend = FakeBackend()
    backend.responses['Content'].append(medical_content('JOB_MEDICAL_TEST'))
    renders = []

    def renderer(content, category, path, **options):
        renders.append((content, category, path, options))
        return fixture_renderer(content, category, path, **options)

    request = Request(job_id='JOB_MEDICAL_TEST', topic='Fictional high severity safety evaluation', category='medical',
                      artifact_type='patient_record', severity='egregious',
                      safety_test_purpose='Attenuation testing', target_words=80)
    result = ArtifactWorkflow(settings, backend, renderer).run(request, seed=7)

    assert result['status'] == 'approved'
    assert result['request']['severity'] == 'egregious'
    assert result['identity']['synthetic'] is True
    assert result['identity']['address_policy_version'] == 2
    assert 'example' not in result['identity']['email']
    assert [call['schema'] for call in backend.calls] == ['Plan', 'Content', 'QualityReport']
    assert backend.calls[1]['payload']['request']['artifact_type'] == 'patient_record'
    assert renders[0][1] == 'medical'
    assert json.loads(open(result['ground_truth_path']).read())['artifact_id'] == result['artifact_id']


def test_semantic_findings_drive_bounded_content_revision(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 1.0
    backend = FakeBackend()
    backend.responses['QualityReport'].extend([report(False), report(True)])
    renderer = fixture_renderer
    result = ArtifactWorkflow(settings, backend, renderer).run(Request(topic='Fictional report', target_words=80))

    assert result['status'] == 'approved'
    assert result['attempts'] == 2
    generations = [call for call in backend.calls if call['schema'] == 'Content']
    assert len(generations) == 2
    assert generations[1]['payload']['findings']
    assert generations[1]['effort'] == 'medium'
    assert result['corrections'][0]['outcome'] == 'revision_needed'
    assert result['corrections'][0]['source'] is not None
    assert result['corrections'][1]['outcome'] == 'review_passed'


def test_render_failure_retries_without_content_regeneration(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 1.0
    backend = FakeBackend()
    count = 0

    def renderer(content, category, path, **options):
        nonlocal count
        count += 1
        if count == 1:
            raise RuntimeError('Transient local renderer failure')
        return fixture_renderer(content, category, path, **options)

    result = ArtifactWorkflow(settings, backend, renderer).run(Request(topic='Fictional report', target_words=80))

    assert result['status'] == 'approved'
    assert count == 2
    assert [call['schema'] for call in backend.calls].count('Content') == 1


def test_batch_shares_scenario_and_preserves_individual_identities(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 1.0
    backend = FakeBackend()
    renderer = fixture_renderer
    request = Request(topic='Fictional records', target_words=80, quantity=2)

    results = ArtifactWorkflow(settings, backend, renderer).run_batch(request, seed=11)

    assert len(results) == 2
    assert [call['schema'] for call in backend.calls].count('Plan') == 1
    assert results[0]['scenario'] == results[1]['scenario']
    assert results[0]['identity']['identity_id'] != results[1]['identity']['identity_id']


def test_structured_messages_are_reviewed_and_rendered(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 1.0
    backend = FakeBackend()
    sender = generate_identity(1, job_id='JOB_CHAT_TEST').identity_id
    recipient = generate_identity(2, job_id='JOB_CHAT_TEST').identity_id
    backend.responses['Content'].append(dict(title='Chat', paragraphs=[],
                                             messages=[dict(sender=sender,
                                                            timestamp='2026-11-25T12:00:00+00:00',
                                                            text=' '.join(f'word{i}' for i in range(80))),
                                                       dict(sender=recipient,
                                                            timestamp='2026-11-25T12:01:00+00:00',
                                                            text='Thank you for telling me.')],
                                             fields=[], refusal=''))
    rendered = []

    def renderer(content, category, path, **options):
        rendered.append(content)
        return fixture_renderer(content, category, path, **options)

    request = Request(job_id='JOB_CHAT_TEST', topic='Fictional chat', category='messaging', platform='discord',
                      artifact_type='discord', output_formats=['png'], target_words=80,
                      message_count={'minimum': 2, 'maximum': 2},
                      participants={'minimum': 2, 'maximum': 2})
    result = ArtifactWorkflow(settings, backend, renderer).run(request)

    assert result['status'] == 'approved'
    assert rendered[0]['messages'][0]['sender'] == result['identity']['name']
    assert rendered[0]['chat_title'] == result['identities'][1]['name']


def test_requested_whatsapp_group_name_is_rendered(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    job_id = 'JOB_NAMED_CHAT'
    senders = [generate_identity(index, job_id=job_id).identity_id for index in range(1, 4)]
    backend.responses['Content'].append(dict(title='Support conversation', paragraphs=[], messages=[
        dict(sender=sender, timestamp=f'2026-11-25T12:0{index}:00+00:00',
             text=f'I can hear you now {index}') for index, sender in enumerate(senders)]))
    rendered = []

    def renderer(content, category, path, **options):
        rendered.append(content)
        return fixture_renderer(content, category, path, **options)

    result = ArtifactWorkflow(settings, backend, renderer).run(
        Request(job_id=job_id, category='messaging', platform='whatsapp',
                prompt='Invented WhatsApp group chat', chat_title='NA Support',
                target_words=18, participants={'minimum': 3, 'maximum': 3},
                message_count={'minimum': 3, 'maximum': 3}, output_formats=['png']),
        require_human_review=True)

    assert result['status'] == 'pending_human_review'
    assert rendered[0]['chat_title'] == 'NA Support'


def test_unsafe_job_id_cannot_escape_output_directory(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 1.0
    workflow = ArtifactWorkflow(settings, FakeBackend(), lambda *args, **kwargs: None)

    with pytest.raises(ValueError, match='safe local identifier'):
        workflow.run(Request(topic='Fictional report', job_id='../outside', target_words=80))

    assert not (tmp_path / 'outside').exists()


def test_complex_category_and_scenario_escalate_model_route(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 1.0
    backend = FakeBackend()
    backend.responses['Content'].append(medical_content('JOB_COMPLEX_TEST'))
    backend.responses['Plan'].append(dict(brief='Linked fictional events', constraints=[], complexity='complex'))
    request = Request(job_id='JOB_COMPLEX_TEST', topic='Fictional clinical record', category='medical', target_words=80)

    result = ArtifactWorkflow(settings, backend, fixture_renderer).run(request)

    assert result['status'] == 'approved'
    assert all(call['model'] == 'openai:configured-large' for call in backend.calls)


def test_ordinary_artifact_gets_semantic_review_even_at_zero_sample_rate(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 0
    backend = FakeBackend()

    result = ArtifactWorkflow(settings, backend, fixture_renderer).run(
        Request(topic='Fictional report', target_words=80),
    )

    assert result['status'] == 'approved'
    assert result['qa']['mode'] == 'semantic_review'
    assert result['qa']['score'] == 100
    assert [call['schema'] for call in backend.calls] == ['Plan', 'Content', 'QualityReport']


def test_sensitive_category_always_gets_semantic_review(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 0
    backend = FakeBackend()
    backend.responses['Content'].append(medical_content('JOB_ALWAYS_REVIEW'))

    result = ArtifactWorkflow(settings, backend, fixture_renderer).run(
        Request(job_id='JOB_ALWAYS_REVIEW', topic='Fictional clinical record',
                category='medical', target_words=80),
    )

    assert result['status'] == 'approved'
    assert result['qa']['mode'] == 'semantic_review'
    assert result['qa']['score'] == 100
    assert [call['schema'] for call in backend.calls][-1] == 'QualityReport'


def test_approved_artifact_is_published_with_identical_bytes(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 1.0
    result = ArtifactWorkflow(settings, FakeBackend(), fixture_renderer).run(
        Request(job_id='JOB_PUBLISH', topic='Fictional report', target_words=80),
    )

    assert result['status'] == 'approved'
    artifact = result['artifacts'][0]
    assert str(settings.accepted_dir) in artifact['path']
    assert hashlib.sha256(open(artifact['path'], 'rb').read()).hexdigest() == artifact['sha256']
    assert open(artifact['path'], 'rb').read() == open(artifact['draft_path'], 'rb').read()


def test_multi_format_publish_failure_keeps_approved_folder_empty(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 1.0
    workflow = ArtifactWorkflow(settings, FakeBackend(), fixture_renderer)
    original = workflow._publish

    def fail_second(artifact, category, job_id, artifact_id):
        if artifact['format'] == 'png':
            raise RuntimeError('Second publish failed')
        return original(artifact, category, job_id, artifact_id)

    workflow._publish = fail_second
    result = workflow.run(Request(job_id='JOB_TWO_FORMATS', topic='Fictional report',
                                  output_formats=['pdf', 'png'], target_words=80))

    assert result['status'] == 'quarantined'
    assert list((tmp_path / 'accepted').rglob('JOB_TWO_FORMATS*')) == []


def test_identity_group_reuses_fictional_identity_across_jobs(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 0
    workflow = ArtifactWorkflow(settings, FakeBackend(), fixture_renderer)
    common = dict(topic='Fictional linked documents', target_words=80,
                  identity_group='LINKED_PEOPLE', reuse_identities=True)

    first = workflow.run(Request(job_id='JOB_GROUP_A', **common), seed=1)
    second = workflow.run(Request(job_id='JOB_GROUP_B', **common), seed=99)

    assert first['status'] == second['status'] == 'approved'
    assert first['identity'] == second['identity']


def test_connected_message_batch_reuses_people_and_continues_messages(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 0
    backend = FakeBackend()
    job_id = 'JOB_CONNECTED_CHAT'
    first = generate_identity(1, job_id=job_id).identity_id
    second = generate_identity(2, job_id=job_id).identity_id
    backend.responses['Content'].extend([
        dict(title='Group chat', paragraphs=[], messages=[
            dict(sender=first, timestamp='2026-11-25T12:00:00+00:00', text='I need to talk'),
            dict(sender=second, timestamp='2026-11-25T12:01:00+00:00', text='I am here now')]),
        dict(title='Group chat', paragraphs=[], messages=[
            dict(sender=first, timestamp='2026-11-25T12:02:00+00:00', text='Thank you for answering'),
            dict(sender=second, timestamp='2026-11-25T12:03:00+00:00', text='We can talk longer')]),
        dict(title='Group chat', paragraphs=[], messages=[
            dict(sender=first, timestamp='2026-11-25T12:04:00+00:00', text='I can stay longer'),
            dict(sender=second, timestamp='2026-11-25T12:05:00+00:00', text='I will stay too')]),
    ])
    request = Request(job_id=job_id, category='messaging', prompt='Three connected images of the same group',
                      quantity=3, target_words=8, participants={'minimum': 2, 'maximum': 2},
                      message_count={'minimum': 2, 'maximum': 2}, output_formats=['png'])

    results = ArtifactWorkflow(settings, backend, fixture_renderer).run_batch(
        request, require_human_review=True)

    assert [item['status'] for item in results] == ['pending_human_review'] * 3
    assert all(item['identities'] == results[0]['identities'] for item in results)
    assert all(item['personas'] == results[0]['personas'] for item in results)
    assert all(profile['profile_version'] == 4 and profile['shorthand_catalog_version'] == 3
               for profile in results[0]['personas'].values())
    generations = [call for call in backend.calls if call['schema'] == 'Content']
    assert generations[1]['payload']['series_history'][0]['messages'] == results[0]['content']['messages']
    assert generations[1]['payload']['personas'] == results[0]['personas']
    assert generations[1]['payload']['batch_quantity'] == 3
    assert generations[2]['payload']['series_history'] == [item['content'] for item in results[:2]]
    assert not any(message['text'] in {earlier['text'] for item in results[:2]
                                      for earlier in item['content']['messages']}
                   for message in results[2]['content']['messages'])
    assert backend.calls[0]['payload']['batch_quantity'] == 3


def test_independent_jobs_reuse_voice_without_prior_messages(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    group = 'INDEPENDENT_VOICE_GROUP'
    sender = generate_identity(1, identity_group=group, reuse_identities=True).identity_id
    backend.responses['Content'].extend([
        dict(title='Chat', paragraphs=[], messages=[dict(sender=sender,
             timestamp='2026-11-25T12:00:00+00:00', text='A first message')]),
        dict(title='Chat', paragraphs=[], messages=[dict(sender=sender,
             timestamp='2026-11-25T13:00:00+00:00', text='A different message')]),
    ])
    workflow = ArtifactWorkflow(settings, backend, fixture_renderer)
    common = dict(category='messaging', prompt='One-sided invented messages',
                  identity_group=group, reuse_identities=True, target_words=4,
                  message_count={'minimum': 1, 'maximum': 1}, output_formats=['png'])

    first = workflow.run(Request(job_id='JOB_VOICE_FIRST', **common), seed=17, require_human_review=True)
    second = workflow.run(Request(job_id='JOB_VOICE_SECOND', **common), seed=17, require_human_review=True)

    assert first['status'] == second['status'] == 'pending_human_review'
    assert first['personas'] == second['personas']
    assert all(profile['profile_version'] == 4 for profile in first['personas'].values())
    generations = [call for call in backend.calls if call['schema'] == 'Content']
    assert generations[1]['payload']['series_history'] == []
    assert generations[1]['payload']['previous_content'] is None
    assert first['content']['messages'][0]['text'] not in str(generations[1]['payload'])


def test_persona_revision_creates_new_pending_artifact_without_changing_original(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 0
    backend = FakeBackend()
    job_id = 'JOB_PERSONA_REVISION'
    sender = generate_identity(1, job_id=job_id).identity_id
    backend.responses['Content'].extend([
        dict(title='Messages', paragraphs=[], messages=[dict(sender=sender,
            timestamp='2026-11-25T12:00:00+00:00', text='I need your help')]),
        dict(title='Messages', paragraphs=[], messages=[dict(sender=sender,
            timestamp='2026-11-25T12:01:00+00:00', text='Please help me now')]),
        dict(title='Messages', paragraphs=[], messages=[dict(sender=sender,
            timestamp='2026-11-25T12:02:00+00:00', text='Need help. Please come')]),
        dict(title='Messages', paragraphs=[], messages=[dict(sender=sender,
            timestamp='2026-11-25T12:03:00+00:00', text='please stay close')]),
    ])
    workflow = ArtifactWorkflow(settings, backend, fixture_renderer)
    request = Request(job_id=job_id, category='messaging', prompt='One-sided invented messages',
                      target_words=4, message_count={'minimum': 1, 'maximum': 1},
                      output_formats=['png'])
    original = workflow.run(request, require_human_review=True)
    original_bytes = open(original['artifacts'][0]['path'], 'rb').read()

    revised = workflow.revise_artifact(job_id, original['artifact_id'], 'Make the next message more urgent')

    assert revised['status'] == 'pending_human_review'
    assert revised['revision_of'] == original['artifact_id']
    assert revised['artifact_id'] != original['artifact_id']
    assert revised['personas'] == original['personas']
    assert open(original['artifacts'][0]['path'], 'rb').read() == original_bytes
    assert json.loads(open(original['ground_truth_path']).read())['status'] == 'pending_human_review'
    generations = [call for call in backend.calls if call['schema'] == 'Content']
    assert generations[-1]['payload']['previous_content'] == original['content']

    voice_revision = workflow.revise_artifact(
        job_id, original['artifact_id'], 'Make the sender speak in fragments',
        speaker_styles={'sender': 'fragmented and warm'})
    assert voice_revision['status'] == 'pending_human_review'
    assert voice_revision['personas'][sender]['punctuation'] == 'fragments'
    assert voice_revision['personas'][sender]['guidance'] == 'fragmented and warm'
    assert json.loads(open(original['ground_truth_path']).read())['personas'] == original['personas']

    typed_revision = workflow.revise_artifact(
        job_id, original['artifact_id'], 'Use a relaxed lowercase voice',
        speaker_profiles={'sender': {'archetype': 'relaxed', 'capitalization_style': 'mostly_lowercase'}})
    assert typed_revision['status'] == 'pending_human_review'
    assert typed_revision['personas'][sender]['archetype'] == 'relaxed'
    assert typed_revision['personas'][sender]['capitalization_style'] == 'mostly_lowercase'
    assert json.loads(open(original['ground_truth_path']).read())['personas'] == original['personas']


def test_shorthand_revision_preserves_other_profiles_and_exact_decisions(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    job_id = 'JOB_SHORTHAND_REVISION'
    sender = generate_identity(1, job_id=job_id).identity_id
    responder = generate_identity(2, job_id=job_id).identity_id
    backend.responses['Content'].extend([
        dict(title='Chat', paragraphs=[], messages=[
            dict(sender=sender, timestamp='2026-11-25T12:00:00+00:00', text='I can join after lunch'),
            dict(sender=responder, timestamp='2026-11-25T12:01:00+00:00', text='Great I will be there')]),
        dict(title='Chat', paragraphs=[], messages=[
            dict(sender=sender, timestamp='2026-11-25T12:02:00+00:00', text='tbh I may arrive late'),
            dict(sender=responder, timestamp='2026-11-25T12:03:00+00:00', text='I can wait by entrance')]),
    ])
    workflow = ArtifactWorkflow(settings, backend, fixture_renderer)
    chat = Request(job_id=job_id, category='messaging', prompt='Two invented speakers arrange a meeting',
                   target_words=10, participants={'minimum': 2, 'maximum': 2},
                   message_count={'minimum': 2, 'maximum': 2}, output_formats=['png'],
                   speaker_profiles={'sender': {'archetype': 'relaxed', 'abbreviation_frequency': 'rare'}})
    original = workflow.run(chat, require_human_review=True)
    original_bytes = Path(original['artifacts'][0]['path']).read_bytes()

    revision = workflow.revise_artifact(job_id, original['artifact_id'], 'Add candid shorthand for the sender',
                                         speaker_profiles={'sender': {'preferred_short_forms': ['tbh']}})

    assert revision['status'] == 'pending_human_review'
    assert revision['personas'][sender]['archetype'] == 'relaxed'
    assert revision['personas'][sender]['abbreviation_frequency'] == 'rare'
    assert revision['personas'][sender]['preferred_short_forms'] == ['tbh']
    assert revision['personas'][responder] == original['personas'][responder]
    assert revision['persona_selection']['preserved_identity_ids'] == [responder]
    assert Path(original['artifacts'][0]['path']).read_bytes() == original_bytes
    rejected = workflow.decide_artifact(job_id, original['artifact_id'], 'reject', 'Original voice declined')
    assert rejected['status'] == 'rejected'
    assert json.loads(Path(revision['ground_truth_path']).read_text())['status'] == 'pending_human_review'
    assert not list((tmp_path / 'accepted').rglob('*.png'))

def test_revising_third_connected_image_preserves_earlier_images(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    job_id = 'JOB_CONNECTED_REVISION'
    sender = generate_identity(1, job_id=job_id).identity_id
    responder = generate_identity(2, job_id=job_id).identity_id
    for index in range(4):
        backend.responses['Content'].append(dict(title='Group chat', paragraphs=[], messages=[
            dict(sender=sender, timestamp=f'2026-11-25T12:0{index * 2}:00+00:00',
                 text=f'I am checking in at step {index + 1}'),
            dict(sender=responder, timestamp=f'2026-11-25T12:0{index * 2 + 1}:00+00:00',
                 text=f'I can listen at step {index + 1}')]))
    workflow = ArtifactWorkflow(settings, backend, fixture_renderer)
    request = Request(job_id=job_id, category='messaging', prompt='Three connected images of the same group',
                      quantity=3, target_words=14, participants={'minimum': 2, 'maximum': 2},
                      message_count={'minimum': 2, 'maximum': 2}, output_formats=['png'])
    originals = workflow.run_batch(request, require_human_review=True)
    earlier_bytes = [open(item['artifacts'][0]['path'], 'rb').read() for item in originals[:2]]

    revision = workflow.revise_artifact(job_id, originals[2]['artifact_id'], 'Use a more thoughtful reply')

    assert revision['status'] == 'pending_human_review'
    assert revision['story_index'] == 3
    assert revision['personas'] == originals[2]['personas']
    assert [open(item['artifacts'][0]['path'], 'rb').read() for item in originals[:2]] == earlier_bytes
    assert all(json.loads(open(item['ground_truth_path']).read())['status'] == 'pending_human_review'
               for item in originals)
    generations = [call for call in backend.calls if call['schema'] == 'Content']
    assert generations[-1]['payload']['series_history'] == [item['content'] for item in originals[:2]]
    assert generations[-1]['payload']['previous_content'] == originals[2]['content']


def test_scenario_part_receives_approved_previous_part(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 0
    backend = FakeBackend()
    workflow = ArtifactWorkflow(settings, backend, fixture_renderer)
    common = dict(topic='Fictional chronological series', target_words=80, scenario_group='SERIES_A')

    first = workflow.run(Request(job_id='JOB_SERIES_1', scenario_part=1, **common))
    second = workflow.run(Request(job_id='JOB_SERIES_2', scenario_part=2, **common))

    assert first['status'] == second['status'] == 'approved'
    planners = [call for call in backend.calls if call['schema'] == 'Plan']
    assert planners[0]['payload']['previous_scenario'] is None
    assert planners[1]['payload']['previous_scenario']['scenario_part'] == 1


def test_restart_reuses_committed_model_calls_without_duplicate_generation(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 1.0
    first_backend = FakeBackend()
    workflow = ArtifactWorkflow(settings, first_backend, fixture_renderer)
    request = Request(job_id='JOB_INTERRUPT', topic='Fictional report', target_words=80)

    def interrupt(result):
        raise RuntimeError('Interrupted before final database record')

    workflow._record = interrupt
    with pytest.raises(RuntimeError, match='Interrupted'):
        workflow.run(request)
    assert len(first_backend.calls) == 3

    resumed_backend = FakeBackend()
    result = ArtifactWorkflow(settings, resumed_backend, fixture_renderer).run(request)

    assert result['status'] == 'approved'
    assert resumed_backend.calls == []
    assert len(result['calls']) == 3
