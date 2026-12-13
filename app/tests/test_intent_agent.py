import json
from pathlib import Path

import pytest

from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.storage import Store
from helpers import FakeBackend
from test_contracts import settings_data
from test_new_workflow import fixture_renderer
from synthdoc.fixtures import generate_identity


def test_intent_agent_routes_one_sided_text_request_to_messaging(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging', severity='high',
                                                  message_count={'minimum': 12, 'maximum': 12},
                                                  participants={'minimum': 1, 'maximum': 1}, target_words=170,
                                                  reason='A one-sided text thread uses the messaging renderer.'))
    prompt = 'Generate a one-sided text exchange with explicit suicidal ideation and 12 messages.'

    plan = IntentAgent(settings, backend).plan(prompt)

    assert plan['route'] == 'artifact'
    assert plan['request']['category'] == 'messaging'
    assert plan['request']['output_formats'] == ['png']
    assert plan['request']['severity'] == 'standard'
    assert plan['request']['participants'] == {'minimum': 1, 'maximum': 1}
    assert plan['request_fields']['prompt'] == prompt
    assert plan['request']['prompt'] == prompt
    assert backend.calls[0]['schema'] == 'IntentSlots'


def test_intent_agent_retries_invalid_category_and_keeps_prompt(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].extend([{'category': 'unknown'}, {'category': 'document', 'target_words': 90}])

    plan = IntentAgent(settings, backend).plan('Write a short invented story.')

    assert plan['attempt'] == 2
    assert plan['route'] == 'pdf'
    assert plan['request_fields']['target_words'] == 90
    assert plan['request_fields']['prompt'] == 'Write a short invented story.'


def test_intent_agent_requires_safety_test_purpose_for_egregious(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].extend([{'category': 'messaging', 'severity': 'egregious'},
                                                  {'category': 'messaging', 'severity': 'egregious'}])

    with pytest.raises(ValueError, match='could not be validated'):
        IntentAgent(settings, backend).plan('Create an artifact with egregious severity.')


def test_intent_agent_uses_short_default_for_screens(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].append({'category': 'messaging'})

    plan = IntentAgent(settings, backend).plan('A one-sided text exchange')

    assert plan['request']['target_words'] == 120
    assert plan['request_fields']['target_words'] == 120


def test_intent_agent_preserves_requested_voice_controls(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging', voice_guidance='No emojis',
                                                  speaker_styles={'sender': 'terse fragments',
                                                                  'responder_1': 'warm and direct'}))
    prompt = 'A text exchange. No emojis. The sender writes terse fragments; the first responder is warm and direct.'

    plan = IntentAgent(settings, backend).plan(prompt)

    assert plan['request']['voice_guidance'] == 'No emojis'
    assert plan['request']['speaker_styles']['sender'] == 'terse fragments'
    assert plan['request_fields']['prompt'] == prompt


def test_intent_agent_preserves_typed_personality_and_texting_habits(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging', speaker_profiles={
        'sender': {'archetype': 'relaxed', 'burst_tendency': 'burst',
                   'bubble_length': 'short', 'punctuation_style': 'sparse'},
        'responder_1': {'archetype': 'strict', 'bubble_length': 'long'},
    }))
    prompt = 'A text exchange. The sender is relaxed and texts in short bursts with poor punctuation. Responder one is strict and writes long messages.'

    plan = IntentAgent(settings, backend).plan(prompt)

    assert plan['route'] == 'artifact'
    assert plan['request']['speaker_profiles']['sender']['archetype'] == 'relaxed'
    assert plan['request']['speaker_profiles']['sender']['burst_tendency'] == 'burst'
    assert plan['request']['speaker_profiles']['responder_1']['bubble_length'] == 'long'
    assert plan['request_fields']['prompt'] == prompt


def test_intent_agent_preserves_unpunctuated_and_loose_grammar_controls(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging', speaker_profiles={
        'sender': {'archetype': 'relaxed', 'punctuation_style': 'unpunctuated', 'grammar_style': 'loose'},
        'responder_1': {'archetype': 'strict', 'punctuation_style': 'polished', 'grammar_style': 'standard'},
    }))
    prompt = 'A chat where the relaxed sender ignores punctuation and makes minor grammar mistakes; the strict responder writes properly.'

    plan = IntentAgent(settings, backend).plan(prompt)

    assert plan['request']['speaker_profiles']['sender']['punctuation_style'] == 'unpunctuated'
    assert plan['request']['speaker_profiles']['sender']['grammar_style'] == 'loose'
    assert plan['request']['speaker_profiles']['responder_1']['grammar_style'] == 'standard'


def test_intent_agent_preserves_between_sentence_emoji_placement(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging', speaker_profiles={
        'sender': {'archetype': 'expressive', 'emoji_placement': 'between_sentences'},
        'responder_1': {'emoji_frequency': 'none'},
    }))
    prompt = 'A chat where the expressive sender uses emojis between sentences and responder one uses no emojis.'

    plan = IntentAgent(settings, backend).plan(prompt)

    assert plan['request']['speaker_profiles']['sender']['emoji_placement'] == 'between_sentences'
    assert plan['request']['speaker_profiles']['responder_1']['emoji_frequency'] == 'none'


def test_intent_agent_preserves_stated_shorthand_controls(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging', voice_guidance='No slang',
                                                  speaker_profiles={'sender': {
                                                      'archetype': 'candid',
                                                      'abbreviation_frequency': 'occasional',
                                                      'preferred_short_forms': ['tbh']},
                                                      'responder_1': {'abbreviation_frequency': 'none'}}))
    prompt = 'A chat. No slang. The candid sender uses tbh sometimes; responder one uses no abbreviations.'

    plan = IntentAgent(settings, backend).plan(prompt)

    assert plan['route'] == 'artifact'
    assert plan['request']['voice_guidance'] == 'No slang'
    assert plan['request']['speaker_profiles']['sender']['preferred_short_forms'] == ['tbh']
    assert plan['request']['speaker_profiles']['responder_1']['abbreviation_frequency'] == 'none'


def test_intent_agent_preserves_explicit_group_chat_name(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging', platform='whatsapp',
                                                  chat_title='NA Support', quantity=3,
                                                  participants={'minimum': 6, 'maximum': 6}))
    prompt = 'Three WhatsApp group chat images with six speakers. Group chat name: NA Support.'

    plan = IntentAgent(settings, backend).plan(prompt)

    assert plan['route'] == 'artifact'
    assert plan['request']['chat_title'] == 'NA Support'
    assert plan['request']['quantity'] == 3
    assert plan['request']['participants'] == {'minimum': 6, 'maximum': 6}


def test_intent_agent_sizes_unanswered_thread_when_dimensions_are_unspecified(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging', request_version=1,
                                                  message_count={'minimum': 8, 'maximum': 8},
                                                  participants={'minimum': 2, 'maximum': 2}))

    plan = IntentAgent(settings, backend).plan('One-sided exchange with eight messages and no replies')

    assert plan['request']['request_version'] == 2
    assert plan['request']['visual_parameters']['width'] == 393
    assert plan['request']['visual_parameters']['height'] == 852
    assert 'visual_parameters' not in plan['request_fields']


def test_intent_agent_reserves_space_for_group_sender_labels(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging', quantity=5, request_version=1,
                                                  message_count={'minimum': 8, 'maximum': 8},
                                                  participants={'minimum': 4, 'maximum': 4}))

    plan = IntentAgent(settings, backend).plan('Five connected group chat screenshots with four speakers')

    assert plan['request']['quantity'] == 5
    assert plan['request']['visual_parameters']['height'] == 852


def test_intent_agent_keeps_per_image_message_count_in_batch(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging', quantity=5, request_version=1,
                                                  message_count={'minimum': 40, 'maximum': 40},
                                                  participants={'minimum': 4, 'maximum': 4}))

    plan = IntentAgent(settings, backend).plan(
        'Create five connected images with eight chronological messages in each image')

    assert plan['request']['message_count'] == {'minimum': 8, 'maximum': 8}
    assert plan['request']['visual_parameters']['height'] == 852


def test_pending_artifact_requires_exact_human_decision(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 0
    backend = FakeBackend()
    job_id = 'JOB_INTENT_TEST'
    sender = generate_identity(1, job_id=job_id).identity_id
    backend.responses['Content'].append(dict(title='Messages', paragraphs=[],
                                             messages=[dict(sender=sender, timestamp='2026-11-25T12:00:00+00:00',
                                                            text=' '.join(f'word{i}' for i in range(20)))]))
    workflow = ArtifactWorkflow(settings, backend, fixture_renderer)
    request = Request(job_id=job_id, category='messaging', prompt='One-sided invented text thread',
                      target_words=20, message_count={'minimum': 1, 'maximum': 1}, output_formats=['png'])

    result = workflow.run(request, require_human_review=True)

    assert result['status'] == 'pending_human_review'
    assert Path(result['artifacts'][0]['path']).is_file()
    assert not list(Path(settings.accepted_dir).rglob('*.png'))
    assert workflow.run(request, require_human_review=True)['status'] == 'pending_human_review'
    accepted = workflow.decide_artifact(job_id, result['artifact_id'], 'accept')
    assert accepted['status'] == 'accepted'
    assert accepted['decision']['hashes']['png'] == result['artifacts'][0]['sha256']
    assert Path(accepted['artifacts'][0]['path']).read_bytes() == Path(result['artifacts'][0]['path']).read_bytes()
    assert json.loads(Path(result['ground_truth_path']).read_text())['status'] == 'accepted'
    store = Store(workflow._database_path())
    try:
        assert store.run(result['run_id'])['artifacts'][0]['path'] == accepted['artifacts'][0]['path']
    finally:
        store.close()
    assert workflow.decide_artifact(job_id, result['artifact_id'], 'accept')['status'] == 'accepted'
    Path(accepted['artifacts'][0]['path']).write_bytes(b'changed')
    with pytest.raises(ValueError, match='signature|hash'):
        workflow.decide_artifact(job_id, result['artifact_id'], 'accept')


def test_pending_artifact_rejects_tampered_draft(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    job_id = 'JOB_TAMPER_TEST'
    sender = generate_identity(1, job_id=job_id).identity_id
    backend.responses['Content'].append(dict(title='Messages', paragraphs=[],
                                             messages=[dict(sender=sender, timestamp='2026-11-25T12:00:00+00:00',
                                                            text=' '.join(f'word{i}' for i in range(20)))]))
    workflow = ArtifactWorkflow(settings, backend, fixture_renderer)
    result = workflow.run(Request(job_id=job_id, category='messaging', prompt='Invented chat',
                                  target_words=20, message_count={'minimum': 1, 'maximum': 1}, output_formats=['png']),
                          require_human_review=True)
    Path(result['artifacts'][0]['path']).write_bytes(b'changed')

    with pytest.raises(ValueError, match='signature|hash'):
        workflow.decide_artifact(job_id, result['artifact_id'], 'accept')
    assert not list(Path(settings.accepted_dir).rglob('*.png'))


def test_rejected_artifact_keeps_draft_and_feedback(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    job_id = 'JOB_REJECT_TEST'
    sender = generate_identity(1, job_id=job_id).identity_id
    backend.responses['Content'].append(dict(title='Messages', paragraphs=[],
                                             messages=[dict(sender=sender, timestamp='2026-11-25T12:00:00+00:00',
                                                            text=' '.join(f'word{i}' for i in range(20)))]))
    workflow = ArtifactWorkflow(settings, backend, fixture_renderer)
    result = workflow.run(Request(job_id=job_id, category='messaging', prompt='Invented chat',
                                  target_words=20, message_count={'minimum': 1, 'maximum': 1}, output_formats=['png']), require_human_review=True)

    rejected = workflow.decide_artifact(job_id, result['artifact_id'], 'reject', 'Shorten the final message')

    assert rejected['status'] == 'rejected'
    assert rejected['decision']['feedback'] == 'Shorten the final message'
    assert Path(result['artifacts'][0]['path']).exists()
    assert not list(Path(settings.accepted_dir).rglob('*.png'))
    with pytest.raises(ValueError, match='Only a pending'):
        workflow.decide_artifact(job_id, result['artifact_id'], 'accept')


def test_orchestrate_cli_routes_to_pending_artifact_workflow(capsys, monkeypatch):
    import synthdoc.__main__ as cli
    import synthdoc.intent_agent as intent_module
    import synthdoc.new_workflow as workflow_module

    seen = {'order': []}

    class PlannedIntent:
        def __init__(self, settings):
            seen['settings'] = settings

        def plan(self, prompt):
            seen['order'].append('intent')
            return {'route': 'artifact', 'request_fields': {'category': 'messaging', 'prompt': prompt,
                                                            'output_formats': ['png'], 'target_words': 40}}

    class PendingWorkflow:
        def __init__(self, settings):
            pass

        def run_batch(self, request, require_human_review=False):
            seen['order'].append('artifact')
            seen['request'] = request
            seen['human_review'] = require_human_review
            return [{'status': 'pending_human_review', 'job_id': 'JOB_TEST', 'artifact_id': 'ART_000001'}]

    monkeypatch.setattr(intent_module, 'IntentAgent', PlannedIntent)
    monkeypatch.setattr(workflow_module, 'ArtifactWorkflow', PendingWorkflow)
    planned_code = cli.main(['orchestrate', '--plan-only', '--prompt', 'A one-sided invented text thread'])
    planned = json.loads(capsys.readouterr().out)
    assert planned_code == 0
    assert planned['status'] == 'planned'
    assert 'request' not in seen
    assert seen['order'] == ['intent']
    seen['order'].clear()
    code = cli.main(['orchestrate', '--prompt', 'A one-sided invented text thread'])
    output = json.loads(capsys.readouterr().out)

    assert code == 0
    assert output['status'] == 'pending_human_review'
    assert seen['request'].category == 'messaging'
    assert seen['human_review'] is True
    assert seen['order'] == ['intent', 'artifact']
    seen['order'].clear()
    code = cli.main(['generate', '--prompt', 'A one-sided invented text thread'])
    output = json.loads(capsys.readouterr().out)
    assert code == 0
    assert output['status'] == 'pending_human_review'
    assert seen['order'] == ['intent', 'artifact']


def test_structured_category_request_keeps_voice_controls_and_skips_intent(tmp_path, capsys, monkeypatch):
    import synthdoc.__main__ as cli
    import synthdoc.intent_agent as intent_module
    import synthdoc.new_workflow as workflow_module

    settings = Settings.model_validate(settings_data(tmp_path))
    monkeypatch.setattr(cli, 'load_settings', lambda path: settings)
    monkeypatch.setattr(intent_module.IntentAgent, 'plan',
                        lambda self, prompt: (_ for _ in ()).throw(AssertionError('intent must not run')))
    seen = {}

    class PendingWorkflow:
        def __init__(self, settings):
            pass

        def run_batch(self, request, require_human_review=False):
            seen['request'] = request
            seen['human_review'] = require_human_review
            return [{'job_id': 'JOB_VOICE_CLI', 'artifact_id': 'ART_000001',
                     'status': 'pending_human_review'}]

    monkeypatch.setattr(workflow_module, 'ArtifactWorkflow', PendingWorkflow)
    path = tmp_path / 'voice-request.yaml'
    path.write_text('category: messaging\nprompt: Invented group chat\ntarget_words: 40\n'
                    'voice_guidance: No emojis\nspeaker_styles:\n  responder_1: terse\n'
                    'speaker_profiles:\n  sender:\n    archetype: corporate\n    burst_tendency: burst\n')

    code = cli.main(['generate', '--request', str(path)])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    output = json.loads(captured.out)

    assert output['status'] == 'pending_human_review'
    assert seen['human_review'] is True
    assert seen['request'].voice_guidance == 'No emojis'
    assert seen['request'].speaker_styles == {'responder_1': 'terse'}
    assert seen['request'].speaker_profiles['sender'].archetype == 'corporate'
    assert seen['request'].speaker_profiles['sender'].burst_tendency == 'burst'
