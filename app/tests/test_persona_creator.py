import json

import pytest

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.persona_creator import CHOICES, PersonaCreatorAgent, apply_saved_personas, library, run_creator, save_batch
from test_contracts import settings_data


@pytest.fixture
def setup(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['PersonaSamples'].extend([{'messages': ['see you soon', 'sounds good to me']} for _ in range(30)])
    return settings, backend


def test_random_profiles_are_complete_and_varied(setup):
    settings, backend = setup
    agent = PersonaCreatorAgent(settings, backend)
    drafts = [agent.draft('Invented-' + str(i)) for i in range(5)]
    assert len({json.dumps(d['profile'], sort_keys=True) for d in drafts}) == 5
    for draft in drafts:
        assert all(draft['profile'][key] in values or (key == 'emoji_placement'
                   and draft['profile']['emoji_frequency'] == 'none' and draft['profile'][key] is None)
                   for key, values in CHOICES.items())
    assert not library(settings)


def test_description_then_custom_override(setup):
    settings, backend = setup
    backend.responses['DescriptionProfile'].append({'traits': {'emoji_frequency': 'rare', 'bubble_length': 'short'}})
    draft = PersonaCreatorAgent(settings, backend).draft('Velira', 'custom', 'Quiet with short replies', {'emoji_frequency': 'none'})
    assert draft['profile']['bubble_length'] == 'short'
    assert draft['profile']['emoji_frequency'] == 'none'
    assert [call['schema'] for call in backend.calls] == ['DescriptionProfile', 'PersonaSamples']


def test_invalid_profile_and_backend_failure_never_save(setup):
    settings, backend = setup
    agent = PersonaCreatorAgent(settings, backend)
    with pytest.raises(ValueError, match='conflict'):
        agent.draft('Velira', 'custom', traits={'burst_tendency': 'burst', 'bubble_length': 'long'})
    backend.responses['PersonaSamples'].clear()
    backend.responses['PersonaSamples'].append(RuntimeError('model unavailable'))
    with pytest.raises(ValueError, match='unavailable'):
        agent.draft('Velira')
    assert not library(settings)


def test_batch_save_and_roundtrip(setup):
    settings, backend = setup
    answers = iter(['save'])
    result = run_creator(settings, count=3, mode='randomized', backend=backend, read=lambda _: next(answers), write=lambda _: None)
    assert result['status'] == 'saved'
    saved = library(settings)
    assert len(saved) == 3
    assert len({p['name'] for p in saved}) == 3
    assert all(p['decision'] == 'saved_by_user' and len(p['profile_hash']) == 64 for p in saved)
    request = Request(prompt='Invented conversation', category='messaging', speaker_profiles={'sender': {'emoji_frequency': 'none'}})
    applied = apply_saved_personas(settings, request, ['sender=' + saved[0]['id']])
    assert applied.speaker_profiles['sender'].emoji_frequency == 'none'
    assert applied.speaker_profiles['sender'].archetype == saved[0]['profile']['archetype']
    with pytest.raises(ValueError, match='Unknown saved'):
        apply_saved_personas(settings, request, ['sender=missing'])
    with pytest.raises(ValueError, match='unique'):
        apply_saved_personas(settings, request, ['sender=' + saved[0]['id']] * 2)


def test_cancel_eof_and_noninteractive_do_not_save(setup, monkeypatch):
    settings, backend = setup
    result = run_creator(settings, count=2, mode='randomized', backend=backend, read=lambda _: 'cancel', write=lambda _: None)
    assert result['status'] == 'canceled'
    def ended(_):
        raise EOFError()
    assert run_creator(settings, read=ended)['status'] == 'canceled'
    monkeypatch.setattr('sys.stdin.isatty', lambda: False)
    assert run_creator(settings)['status'] == 'interaction_required'
    assert not library(settings)


def test_count_limits_and_budget(setup):
    settings, backend = setup
    for count in (0, -1, settings.limits.batch_size + 1):
        with pytest.raises(ValueError, match='count'):
            run_creator(settings, count=count, mode='randomized', backend=backend, read=lambda _: '', write=lambda _: None)
    agent = PersonaCreatorAgent(settings, backend)
    agent.spent = settings.limits.token_budget
    with pytest.raises(ValueError, match='budget'):
        agent.draft('Velira')
    assert not backend.calls


def test_atomic_batch_validation(setup):
    settings, backend = setup
    draft = PersonaCreatorAgent(settings, backend).draft('Velira')
    bad = dict(draft, profile={})
    with pytest.raises(ValueError):
        save_batch(settings, [draft, bad])
    assert not library(settings)


def test_intent_persona_route_and_document_mentions(setup):
    from synthdoc.intent_agent import IntentAgent

    settings, backend = setup
    backend.responses['IntentSlots'].append(dict(action='create_persona', persona_mode='randomized', persona_count=5))
    plan = IntentAgent(settings, backend).plan('Make five random personas')
    assert plan['route'] == 'persona_creator'
    assert plan['count'] == 5
    assert 'request_fields' not in plan
    backend.responses['IntentSlots'].append(dict(action='generate', category='document'))
    plan = IntentAgent(settings, backend).plan('Write a story about someone who asks to create a persona')
    assert plan['route'] == 'pdf'
    assert 'action' not in plan['request_fields']
    assert [call['schema'] for call in backend.calls] == ['IntentSlots', 'IntentSlots']


def test_cli_intent_dispatch_and_plan_only(setup, monkeypatch, capsys):
    import synthdoc.__main__ as cli
    import synthdoc.intent_agent as intent
    import synthdoc.persona_creator as creator

    settings, backend = setup
    monkeypatch.setattr(cli, 'load_settings', lambda _: settings)
    original = intent.IntentAgent
    monkeypatch.setattr(intent, 'IntentAgent', lambda settings: original(settings, backend))
    calls = []
    def create(settings, **kwargs):
        calls.append(kwargs)
        return dict(status='canceled')
    monkeypatch.setattr(creator, 'run_creator', create)
    for command in ('generate', 'orchestrate'):
        backend.responses['IntentSlots'].append(dict(action='create_persona', persona_mode='randomized', persona_count=3))
        assert cli.main([command, '--prompt', 'Create 3 randomized personas']) == 0
        result = json.loads(capsys.readouterr().out)
        assert result['status'] == 'canceled'
        assert result['intent']['route'] == 'persona_creator'
    assert [call['count'] for call in calls] == [3, 3]
    backend.responses['IntentSlots'].append(dict(action='create_persona'))
    assert cli.main(['orchestrate', '--prompt', 'Create a persona', '--plan-only']) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'planned'
    assert len(calls) == 2
    assert not library(settings)


def test_cli_saved_list_show_and_noninteractive(setup, monkeypatch, capsys):
    import synthdoc.__main__ as cli

    settings, backend = setup
    monkeypatch.setattr(cli, 'load_settings', lambda _: settings)
    monkeypatch.setattr('sys.stdin.isatty', lambda: False)
    assert cli.main(['persona-create', '--mode', 'randomized', '--count', '4']) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'interaction_required'
    assert cli.main(['persona-list']) == 0
    assert json.loads(capsys.readouterr().out)['personas'] == []
    saved = save_batch(settings, [PersonaCreatorAgent(settings, backend).draft('Velira')])['personas'][0]
    assert cli.main(['persona-show', saved['id']]) == 0
    assert json.loads(capsys.readouterr().out)['name'] == 'Velira'


def test_edit_and_regenerate_require_new_preview(setup):
    settings, backend = setup
    answers = iter(['Velira', 'edit', '', *['ending' if field == 'emoji_placement' else '' for field in CHOICES], '', 'regenerate', 'save'])
    previews = []
    result = run_creator(settings, count=1, mode='randomized', backend=backend,
                         read=lambda _: next(answers), write=previews.append)
    assert result['status'] == 'saved'
    assert len([call for call in backend.calls if call['schema'] == 'PersonaSamples']) == 3
    assert len([item for item in previews if item.startswith('{')]) == 3
    assert len(library(settings)) == 1


def test_intent_rejects_unsupported_batch_count(setup):
    from synthdoc.intent_agent import IntentAgent

    settings, backend = setup
    backend.responses['IntentSlots'].extend([dict(action='create_persona', persona_count=settings.limits.batch_size + 1)] * 2)
    with pytest.raises(ValueError, match='batch limit'):
        IntentAgent(settings, backend).plan('Create lots of random personas')


def test_no_emojis_has_no_placement(setup):
    settings, backend = setup
    draft = PersonaCreatorAgent(settings, backend).draft(
        'Velira', 'custom', traits={'emoji_frequency': 'none', 'emoji_placement': 'mixed'})
    assert draft['profile']['emoji_frequency'] == 'none'
    assert draft['profile']['emoji_placement'] is None
