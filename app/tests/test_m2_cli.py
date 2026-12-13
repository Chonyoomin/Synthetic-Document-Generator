import json
from pathlib import Path

import pytest

import synthdoc.__main__ as cli
import synthdoc.intent_agent as intent_module
import synthdoc.new_workflow as workflow_module
from synthdoc.config import Settings
from test_contracts import settings_data
from test_m1_message_counts import route_renderer
from test_message_counts import CountBackend


def gate():
    return {'status': 'confirmation_required', 'confirmation_id': 'COUNT_001',
            'fingerprint': 'a' * 64, 'selected_counts': [21], 'job_id': 'JOB_001',
            'artifacts': [], 'artifact_id': None, 'ground_truth_path': None}


@pytest.mark.parametrize('command', ['generate', 'orchestrate'])
def test_prompt_intent_precedes_count_gate(command, capsys, monkeypatch):
    seen = []

    class Intent:
        def __init__(self, settings):
            pass

        def plan(self, prompt):
            seen.append('intent')
            return {'route': 'artifact', 'request_fields': {'category': 'messaging',
                    'prompt': prompt, 'message_count': {'minimum': 21, 'maximum': 21}, 'output_formats': ['png']}}

    class Workflow:
        def __init__(self, settings):
            pass

        def run_batch(self, request, require_human_review=False):
            seen.append('workflow')
            assert request.message_count.minimum == request.message_count.maximum == 21
            assert require_human_review
            return [gate()]

    monkeypatch.setattr(intent_module, 'IntentAgent', Intent)
    monkeypatch.setattr(workflow_module, 'ArtifactWorkflow', Workflow)
    code = cli.main([command, '--prompt', 'Invent a 21 message exchange'])
    output = json.loads(capsys.readouterr().out)
    assert code == 0
    assert seen == ['intent', 'workflow']
    assert output['status'] == 'confirmation_required'
    assert output['selected_counts'] == [21]
    assert output['actions']['confirm'].endswith('--fingerprint ' + 'a' * 64)
    assert output['intent']['route'] == 'artifact'


@pytest.mark.parametrize('command', ['generate', 'generate-v2'])
def test_structured_count_gate_skips_intent(command, tmp_path, capsys, monkeypatch):
    class Settings:
        def check_request(self, request):
            return request

        def require_codex_only(self):
            pass

    class Workflow:
        def __init__(self, settings):
            pass

        def run_batch(self, request, **kwargs):
            assert request.category == 'messaging'
            return [gate()]

    monkeypatch.setattr(cli, 'load_settings', lambda path: Settings())
    monkeypatch.setattr(intent_module.IntentAgent, 'plan',
                        lambda self, prompt: (_ for _ in ()).throw(AssertionError('intent must not run')))
    monkeypatch.setattr(workflow_module, 'ArtifactWorkflow', Workflow)
    request = tmp_path / 'request.yaml'
    request.write_text('category: messaging\nplatform: discord\nprompt: Invented group exchange\nmessage_count:\n  minimum: 21\n  maximum: 21\nvisual_parameters:\n  surface: desktop_web\n')
    code = cli.main([command, '--request', str(request)])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    output = json.loads(captured.out)
    assert output['status'] == 'confirmation_required'
    assert output['confirmation_id'] == 'COUNT_001'
    assert output['artifacts'] == []


@pytest.mark.parametrize('command,expected', [('confirm-count', 'confirm'),
                                             ('cancel-count', 'cancel'),
                                             ('count-status', 'status')])
def test_count_actions_use_separate_workflow_calls(command, expected, capsys, monkeypatch):
    seen = []

    class Workflow:
        def __init__(self, settings):
            pass

        def confirm_count(self, identifier, fingerprint):
            seen.append(('confirm', identifier, fingerprint))
            return [{'status': 'pending_human_review', 'job_id': 'JOB_001', 'artifact_id': 'ART_001'}]

        def cancel_count(self, identifier, fingerprint=None):
            seen.append(('cancel', identifier, fingerprint))
            return {'status': 'cancelled', 'confirmation_id': identifier}

        def count_status(self, identifier):
            seen.append(('status', identifier))
            return gate()

    monkeypatch.setattr(workflow_module, 'ArtifactWorkflow', Workflow)
    argv = [command, 'COUNT_001']
    if command == 'confirm-count':
        argv.extend(['--fingerprint', 'a' * 64])
    code = cli.main(argv)
    output = json.loads(capsys.readouterr().out)
    assert code == 0
    assert seen[0][0] == expected
    assert seen[0][1] == 'COUNT_001'
    if command == 'confirm-count':
        assert seen[0][2] == 'a' * 64
        assert output['status'] == 'pending_human_review'
        assert output['documents'][0]['artifact_id'] == 'ART_001'
    elif command == 'cancel-count':
        assert seen[0][2] is None
        assert output['status'] == 'cancelled'
    else:
        assert output['status'] == 'confirmation_required'


def test_dataset_preserves_count_gate_status(tmp_path, capsys, monkeypatch):
    import synthdoc.dataset as dataset_module

    monkeypatch.setattr(dataset_module, 'run_dataset', lambda plan, settings: {
        'quarantined_artifacts': 0, 'pending_confirmations': [gate()]})
    plan = tmp_path / 'plan.yaml'
    plan.write_text('requests: []\n')
    code = cli.main(['dataset-v2', '--plan', str(plan)])
    output = json.loads(capsys.readouterr().out)
    assert code == 0
    assert output['status'] == 'confirmation_required'
    assert output['pending_confirmations'][0]['confirmation_id'] == 'COUNT_001'


def test_dataset_cancellation_never_reports_approval(tmp_path, capsys, monkeypatch):
    import synthdoc.dataset as dataset_module

    monkeypatch.setattr(dataset_module, 'run_dataset', lambda plan, settings: {
        'quarantined_artifacts': 0, 'pending_confirmations': [],
        'canceled_confirmations': [dict(gate(), status='canceled')]})
    plan = tmp_path / 'plan.yaml'
    plan.write_text('requests: []\n')
    code = cli.main(['dataset-v2', '--plan', str(plan)])
    output = json.loads(capsys.readouterr().out)
    assert code == 0
    assert output['status'] == 'canceled'
    assert output['canceled_confirmations'][0]['confirmation_id'] == 'COUNT_001'


@pytest.mark.parametrize('entry', ['generate-prompt', 'generate-request', 'orchestrate'])
def test_offline_cli_gate_precedes_generation_and_confirm_resumes(tmp_path, capsys, monkeypatch, entry):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = CountBackend()
    rendered = []
    actual_intent = intent_module.IntentAgent
    actual_workflow = workflow_module.ArtifactWorkflow

    def renderer(*args, **kwargs):
        rendered.append((args, kwargs))
        return route_renderer(*args, **kwargs)

    monkeypatch.setattr(cli, 'load_settings', lambda path: settings)
    monkeypatch.setattr(intent_module, 'IntentAgent', lambda value: actual_intent(value, backend))
    monkeypatch.setattr(workflow_module, 'ArtifactWorkflow',
                        lambda value: actual_workflow(value, backend, renderer))
    prompt = 'Create a Discord desktop chat with 21 messages'
    if entry == 'generate-request':
        request = tmp_path / 'request.yaml'
        request.write_text('category: messaging\nplatform: discord\nprompt: ' + prompt +
                           '\ntarget_words: 24\nmessage_count:\n  minimum: 21\n  maximum: 21\n'
                           'visual_parameters:\n  surface: desktop_app\n')
        argv = ['generate', '--request', str(request)]
    else:
        backend.responses['IntentSlots'].append({
            'category': 'messaging', 'platform': 'discord', 'target_words': 24,
            'message_count': {'minimum': 21, 'maximum': 21},
            'visual_parameters': {'surface': 'desktop_app'}})
        argv = ['generate' if entry == 'generate-prompt' else 'orchestrate', '--prompt', prompt]
    assert cli.main(argv) == 0
    pending = json.loads(capsys.readouterr().out)
    assert pending['status'] == 'confirmation_required'
    assert pending['selected_counts'] == [21]
    assert pending['artifacts'] == [] and pending['ground_truth_path'] is None
    assert [call['schema'] for call in backend.calls] == ([] if entry == 'generate-request' else ['IntentSlots'])
    assert not backend.generations and not backend.reviews and not rendered
    assert not list(Path(settings.accepted_dir).rglob('*.png'))
    identifier = pending['confirmation_id']
    fingerprint = pending['fingerprint']
    assert cli.main(['count-status', identifier]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status['status'] == 'confirmation_required'
    assert status['fingerprint'] == fingerprint
    assert cli.main(['confirm-count', identifier, '--fingerprint', fingerprint]) == 0
    confirmed = json.loads(capsys.readouterr().out)
    assert confirmed['status'] == 'pending_human_review'
    assert len(confirmed['documents']) == 1
    assert len(confirmed['documents'][0]['content']['messages']) == 21
    assert backend.generations and backend.reviews and rendered
    assert not list(Path(settings.accepted_dir).rglob('*.png'))


def test_offline_cli_cancel_is_durable_and_never_generates(tmp_path, capsys, monkeypatch):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = CountBackend()
    actual_workflow = workflow_module.ArtifactWorkflow
    rendered = []

    def renderer(*args, **kwargs):
        rendered.append((args, kwargs))
        return route_renderer(*args, **kwargs)

    monkeypatch.setattr(cli, 'load_settings', lambda path: settings)
    monkeypatch.setattr(workflow_module, 'ArtifactWorkflow',
                        lambda value: actual_workflow(value, backend, renderer))
    request = tmp_path / 'request.yaml'
    request.write_text('category: messaging\nplatform: discord\nprompt: Archive chat\n'
                       'target_words: 24\nmessage_count:\n  minimum: 21\n  maximum: 21\n'
                       'visual_parameters:\n  surface: desktop_app\n')
    assert cli.main(['generate', '--request', str(request)]) == 0
    pending = json.loads(capsys.readouterr().out)
    assert cli.main(['cancel-count', pending['confirmation_id']]) == 0
    canceled = json.loads(capsys.readouterr().out)
    assert canceled['status'] == 'canceled'
    assert cli.main(['count-status', pending['confirmation_id']]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status['status'] == 'canceled'
    assert not backend.calls and not backend.generations and not rendered
    assert not list(Path(settings.accepted_dir).rglob('*.png'))
