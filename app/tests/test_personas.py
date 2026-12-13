import json
from pathlib import Path

import pytest

from synthdoc.contracts import Request
from synthdoc.config import Settings
from synthdoc.fixtures import generate_identity
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.personas import PERSONA_PRESETS, PersonaProfile, assign_personas, plan_turns, personas_enabled, voice_findings
from synthdoc.storage import Store
from synthdoc.shorthand import SHORTHAND_CATALOG, SHORTHAND_CATALOG_VERSION
from synthdoc.shorthand import serious_context, shorthand_findings, shorthand_guide
from helpers import FakeBackend
from test_contracts import settings_data
from test_new_workflow import fixture_renderer


def identities(group='VOICE_GROUP', count=4):
    return [generate_identity(index, identity_group=group, reuse_identities=True).model_dump()
            for index in range(1, count + 1)]


def request(**changes):
    values=dict(category='messaging', prompt='Four connected speakers', target_words=80,
                identity_group='VOICE_GROUP', reuse_identities=True)
    values.update(changes)
    return Request(**values)


def test_seeded_personas_are_distinct_and_stable():
    people = identities()
    first, selection = assign_personas(people, request(), 1, 'JOB_A')
    repeated, _ = assign_personas(people, request(), 1, 'JOB_B')
    changed, _ = assign_personas(people, request(), 2, 'JOB_B')

    assert first == repeated
    assert first != changed
    assert selection['seed'] == 1
    assert selection['catalog_version'] == 4
    assert set(first) == {person['identity_id'] for person in people}
    traits = [tuple(profile[key] for key in ('emotional_expressiveness', 'directness',
                                               'cadence', 'punctuation', 'vocabulary_register',
                                               'emoji_preference')) for profile in first.values()]
    assert len(set(traits)) == 4


def test_legacy_catalog_remains_and_new_assignment_uses_eighteen_archetypes():
    old_traits = {
        ('reserved', 'indirect', 'brief', 'minimal', 'casual', 'none'),
        ('open', 'balanced', 'measured', 'complete', 'gentle', 'rare'),
        ('steady', 'direct', 'brief', 'complete', 'precise', 'none'),
        ('reflective', 'indirect', 'detailed', 'questions', 'plain', 'none'),
        ('open', 'direct', 'detailed', 'complete', 'casual', 'occasional'),
        ('reserved', 'balanced', 'measured', 'fragments', 'precise', 'none'),
        ('steady', 'indirect', 'detailed', 'minimal', 'gentle', 'rare'),
        ('reflective', 'direct', 'brief', 'questions', 'casual', 'none'),
    }
    people = identities(count=18)
    profiles, selection = assign_personas(people, request(), 19, 'JOB_A')
    repeated, _ = assign_personas(people, request(), 19, 'JOB_B')

    assert len(PERSONA_PRESETS) == 18
    assert not any(tuple(preset[2:]) in old_traits for preset in PERSONA_PRESETS[:8])
    assert profiles == repeated
    assert len({profile['archetype'] for profile in profiles.values()}) == 18
    assert all(profile['profile_version'] == 4 and profile['preset_id'] == ''
               for profile in profiles.values())
    assert len({tuple(profile[key] for key in ('burst_tendency', 'bubble_length',
                                               'emoji_frequency', 'punctuation_style',
                                               'capitalization_style', 'spelling_error_tendency',
                                               'grammar_style', 'swearing_level')) for profile in profiles.values()}) > 1
    assert all(PersonaProfile.model_validate(profile).personality for profile in profiles.values())
    assert selection['catalog_version'] == 4


def test_saved_profiles_from_previous_catalog_remain_valid():
    legacy = dict(identity_id='PERSON_000001', role='sender',
                  emotional_expressiveness='reserved', directness='indirect',
                  cadence='brief', punctuation='minimal',
                  vocabulary_register='casual', emoji_preference='none')

    profile = PersonaProfile.model_validate(legacy)

    assert profile.preset_id == ''
    assert profile.personality == ''
    assert profile.profile_version == 2
    assert profile.burst_tendency is None
    assert profile.emoji_placement is None


def test_shorthand_catalog_and_new_profile_contract_are_versioned():
    people = identities(count=2)
    profiles, selection = assign_personas(people, request(), 12, 'JOB_A')
    first = profiles[people[0]['identity_id']]
    assert selection['catalog_version'] == 4
    assert selection['shorthand_catalog_version'] == SHORTHAND_CATALOG_VERSION == 3
    assert first['profile_version'] == 4
    assert first['shorthand_catalog_version'] == 3
    assert first['abbreviation_frequency'] in {'none', 'rare', 'occasional'}
    assert first['slang_frequency'] in {'none', 'rare', 'occasional'}
    assert all(set(value) == {'meaning', 'family', 'kind', 'contexts', 'ambiguous', 'sensitive'}
               for value in SHORTHAND_CATALOG.values())
    assert all(value['meaning'] and value['contexts'] for value in SHORTHAND_CATALOG.values())
    assert PersonaProfile.model_validate(dict(first, shorthand_catalog_version=1, emoji_palette=[])).shorthand_catalog_version == 1
    assert PersonaProfile.model_validate(dict(first, shorthand_catalog_version=2)).shorthand_catalog_version == 2
    legacy = dict(first, profile_version=3)
    for key in ('shorthand_catalog_version', 'abbreviation_frequency', 'slang_frequency',
                'preferred_expression_families', 'preferred_short_forms'):
        legacy.pop(key)
    assert PersonaProfile.model_validate(legacy).profile_version == 3
    with pytest.raises(ValueError):
        PersonaProfile.model_validate(dict(first, abbreviation_frequency='constantly'))
    with pytest.raises(ValueError, match='catalog'):
        request(speaker_profiles={'sender': {'preferred_short_forms': ['xyz']}})
    with pytest.raises(ValueError, match='repeat'):
        request(speaker_profiles={'sender': {'preferred_expression_families': ['candor', 'candor']}})


def test_expressive_slang_is_validated_and_sensitive_context_is_reviewed():
    people = identities(count=1)
    profiles, _ = assign_personas(people, request(speaker_profiles={'sender': {
        'slang_frequency': 'occasional',
        'preferred_short_forms': ['bro', 'bruhhh', 'girllll']}}), 4, 'JOB_A')
    sender = people[0]['identity_id']
    assert profiles[sender]['preferred_short_forms'] == ['bro', 'bruhhh', 'girllll']
    assert shorthand_findings([(sender, 'Bruhhh that was wild, bro')], profiles) == []
    findings = shorthand_findings([(sender, 'girllll I am grieving')], profiles, serious=True)
    assert any('girllll' in item['evidence'] and sender in item['evidence'] for item in findings)
    banned, _ = assign_personas(people, request(voice_guidance='No slang', speaker_profiles={'sender': {
        'preferred_short_forms': ['bruhhh']}}), 4, 'JOB_A')
    assert banned[sender]['preferred_short_forms'] == []
    assert any('bruhhh' in item['evidence'] for item in
               shorthand_findings([(sender, 'bruhhh')], banned))
    guided, _ = assign_personas(people, request(speaker_styles={
        'sender': 'uses bruhhh sometimes and girllll for playful emphasis'}), 4, 'JOB_A')
    assert guided[sender]['preferred_short_forms'] == ['bruhhh', 'girllll']


def test_emoji_palettes_follow_persona_and_global_bans():
    people = identities(count=2)
    chat = request(speaker_profiles={
        'sender': {'archetype': 'expressive', 'emoji_frequency': 'occasional'},
        'responder_1': {'archetype': 'strict', 'emoji_frequency': 'rare'}})
    profiles, _ = assign_personas(people, chat, 7, 'JOB_A')
    again, _ = assign_personas(people, chat, 7, 'JOB_B')
    first, second = (profiles[person['identity_id']] for person in people)
    assert profiles == again
    assert first['emoji_palette'] and second['emoji_palette']
    assert set(first['emoji_palette']) != set(second['emoji_palette'])
    assert len(first['emoji_palette']) == 3 and len(second['emoji_palette']) == 2
    banned, _ = assign_personas(people, chat.model_copy(update={'voice_guidance': 'No emojis'}), 7, 'JOB_A')
    assert all(value['emoji_frequency'] == 'none' and value['emoji_palette'] == []
               for value in banned.values())
    weighted = request(speaker_profiles={
        'sender': {'archetype': 'corporate'},
        'responder_1': {'archetype': 'expressive'}})
    reactions = [0, 0]
    for seed in range(40):
        sample, _ = assign_personas(people, weighted, seed, 'JOB_A')
        for index, person in enumerate(people):
            reactions[index] += 'reaction' in sample[person['identity_id']]['preferred_expression_families']
    assert reactions[1] > reactions[0]


def test_inline_emoji_placement_is_seeded_personality_weighted_and_overridable():
    people = identities(count=1)
    sender = people[0]['identity_id']
    expressive = request(speaker_profiles={'sender': {'archetype': 'expressive', 'emoji_frequency': 'occasional'}})
    strict = request(speaker_profiles={'sender': {'archetype': 'strict', 'emoji_frequency': 'occasional'}})
    first, _ = assign_personas(people, expressive, 13, 'JOB_A')
    repeated, _ = assign_personas(people, expressive, 13, 'JOB_B')
    assert first == repeated
    expressive_placements = [assign_personas(people, expressive, seed, 'JOB_A')[0][sender]['emoji_placement']
                             for seed in range(80)]
    strict_placements = [assign_personas(people, strict, seed, 'JOB_A')[0][sender]['emoji_placement']
                         for seed in range(80)]
    assert expressive_placements.count('between_sentences') > strict_placements.count('between_sentences')
    assert len(set(expressive_placements)) > 1
    explicit, _ = assign_personas(people, request(speaker_profiles={'sender': {
        'archetype': 'strict', 'emoji_placement': 'between_sentences'}}), 13, 'JOB_A')
    assert explicit[sender]['emoji_placement'] == 'between_sentences'
    assert explicit[sender]['emoji_frequency'] != 'none' and explicit[sender]['emoji_palette']
    assert PersonaProfile.model_validate(explicit[sender]).emoji_placement == 'between_sentences'
    with pytest.raises(ValueError):
        request(speaker_profiles={'sender': {'emoji_placement': 'every_word'}})


def test_inline_emoji_guidance_and_no_emoji_controls_take_precedence():
    people = identities(count=1)
    sender = people[0]['identity_id']
    guided, _ = assign_personas(people, request(speaker_styles={
        'sender': 'uses emojis between sentences'}), 4, 'JOB_A')
    assert guided[sender]['emoji_placement'] == 'between_sentences'
    assert guided[sender]['emoji_frequency'] != 'none'
    global_ban, _ = assign_personas(people, request(voice_guidance='No emojis', speaker_profiles={
        'sender': {'emoji_placement': 'between_sentences', 'emoji_frequency': 'occasional'}}), 4, 'JOB_A')
    assert global_ban[sender]['emoji_frequency'] == 'none'
    assert global_ban[sender]['emoji_placement'] is None and global_ban[sender]['emoji_palette'] == []
    speaker_ban, _ = assign_personas(people, request(speaker_profiles={'sender': {
        'emoji_placement': 'between_sentences', 'emoji_frequency': 'none'}}), 4, 'JOB_A')
    assert speaker_ban[sender]['emoji_placement'] is None and speaker_ban[sender]['emoji_palette'] == []
    free_text_ban, _ = assign_personas(people, request(speaker_styles={
        'sender': 'no emojis between sentences'}), 4, 'JOB_A')
    assert free_text_ban[sender]['emoji_frequency'] == 'none'
    assert free_text_ban[sender]['emoji_placement'] is None


def test_inline_emoji_is_valid_for_eligible_voice_and_forbidden_under_none():
    people = identities(count=1)
    sender = people[0]['identity_id']
    allowed, _ = assign_personas(people, request(speaker_profiles={'sender': {
        'emoji_frequency': 'occasional', 'emoji_placement': 'between_sentences',
        'punctuation_style': 'unpunctuated'}}), 5, 'JOB_A')
    emoji = allowed[sender]['emoji_palette'][0]
    content = type('ContentView', (), {'messages': [type('MessageView', (), {
        'sender': sender, 'text': f'meet at noon {emoji} i will bring snacks'})()]})()

    assert voice_findings(content, people, allowed) == []
    banned, _ = assign_personas(people, request(speaker_profiles={'sender': {
        'emoji_frequency': 'none', 'emoji_placement': 'between_sentences'}}), 5, 'JOB_A')
    findings = voice_findings(content, people, banned)
    assert any(item['criterion'] == 'persona_voice' and sender in item['evidence']
               and 'emoji' in item['evidence'] for item in findings)


def test_shorthand_assignment_is_seeded_diverse_and_personality_weighted():
    people = identities(count=6)
    controls = {'sender': {'archetype': 'corporate'}, 'responder_1': {'archetype': 'relaxed'},
                'responder_2': {'archetype': 'relaxed'}}
    chat = request(speaker_profiles=controls)
    first, _ = assign_personas(people, chat, 5, 'JOB_A')
    repeated, _ = assign_personas(people, chat, 5, 'JOB_B')
    changed, _ = assign_personas(people, chat, 6, 'JOB_B')
    assert first == repeated and first != changed
    assert len({(value['abbreviation_frequency'], value['slang_frequency'],
                 tuple(value['preferred_expression_families'])) for value in first.values()}) > 1
    assert any(assign_personas(people, chat, seed, 'JOB_A')[0][people[1]['identity_id']]['preferred_expression_families']
               != assign_personas(people, chat, seed, 'JOB_A')[0][people[2]['identity_id']]['preferred_expression_families']
               for seed in range(12))
    score = {'none': 0, 'rare': 1, 'occasional': 2}
    totals = [0, 0]
    for seed in range(40):
        profiles, _ = assign_personas(people, chat, seed, 'JOB_A')
        for index in (0, 1):
            value = profiles[people[index]['identity_id']]
            totals[index] += score[value['abbreviation_frequency']] + score[value['slang_frequency']]
    assert totals[1] > totals[0]


def test_shorthand_explicit_controls_and_global_bans():
    people = identities(count=2)
    chat = request(speaker_profiles={
        'sender': {'archetype': 'candid', 'preferred_short_forms': ['tbh', 'idk'],
                   'preferred_expression_families': ['candor', 'uncertainty']},
        'responder_1': {'archetype': 'strict', 'abbreviation_frequency': 'none',
                        'slang_frequency': 'none'},
    })
    profiles, selection = assign_personas(people, chat, 4, 'JOB_A')
    first, second = (profiles[person['identity_id']] for person in people)
    assert first['preferred_short_forms'] == ['tbh', 'idk']
    assert first['preferred_expression_families'] == ['candor', 'uncertainty']
    assert first['abbreviation_frequency'] != 'none'
    assert second['abbreviation_frequency'] == second['slang_frequency'] == 'none'
    assert selection['speaker_profiles']['sender']['preferred_short_forms'] == ['tbh', 'idk']
    banned, _ = assign_personas(people, chat.model_copy(update={'voice_guidance': 'No shorthand'}), 4, 'JOB_A')
    assert all(value['abbreviation_frequency'] == value['slang_frequency'] == 'none'
               and value['preferred_short_forms'] == [] for value in banned.values())
    no_slang, _ = assign_personas(people, request(voice_guidance='No slang', speaker_profiles={
        'sender': {'preferred_short_forms': ['idk']}}), 4, 'JOB_A')
    assert no_slang[people[0]['identity_id']]['slang_frequency'] == 'none'
    assert no_slang[people[0]['identity_id']]['preferred_short_forms'] == ['idk']
    guided, _ = assign_personas(people, request(speaker_styles={'sender': 'uses idk sometimes'}), 4, 'JOB_A')
    assert guided[people[0]['identity_id']]['preferred_short_forms'] == ['idk']
    assert guided[people[1]['identity_id']]['preferred_short_forms'] == []


def test_speaker_specific_bans_in_prompt_do_not_override_other_speakers():
    people = identities(count=2)
    chat = request(prompt='The relaxed sender uses slang and emojis; the strict responder uses no slang and no emojis.',
                   speaker_profiles={
                       'sender': {'archetype': 'relaxed', 'slang_frequency': 'occasional',
                                  'emoji_frequency': 'occasional', 'preferred_short_forms': ['bruhhh']},
                       'responder_1': {'archetype': 'strict', 'slang_frequency': 'none',
                                       'emoji_frequency': 'none'}})
    profiles, _ = assign_personas(people, chat, 4, 'JOB_A')
    first, second = (profiles[person['identity_id']] for person in people)
    assert first['slang_frequency'] == 'occasional'
    assert first['preferred_short_forms'] == ['bruhhh']
    assert first['emoji_frequency'] == 'occasional' and first['emoji_palette']
    assert second['slang_frequency'] == 'none'
    assert second['emoji_frequency'] == 'none' and second['emoji_palette'] == []


def test_non_english_requests_do_not_get_english_shorthand():
    profiles, _ = assign_personas(identities(count=2), request(language='es'), 7, 'JOB_A')
    assert all(value['abbreviation_frequency'] == value['slang_frequency'] == 'none'
               and value['preferred_expression_families'] == [] for value in profiles.values())
    with pytest.raises(ValueError, match='English-language'):
        assign_personas(identities(count=2), request(language='es', speaker_profiles={
            'sender': {'preferred_short_forms': ['idk']}}), 7, 'JOB_A')


def test_shorthand_review_enforces_bans_and_cites_bubbles():
    people = identities(count=2)
    profiles, _ = assign_personas(people, request(speaker_profiles={
        'sender': {'abbreviation_frequency': 'none', 'slang_frequency': 'none'},
        'responder_1': {'abbreviation_frequency': 'occasional', 'slang_frequency': 'none'},
    }), 3, 'JOB_A')
    first, second = (person['identity_id'] for person in people)

    findings = shorthand_findings([(first, 'idk, gonna wait'), (second, 'idk, gonna wait')], profiles)

    assert sum(first in item['evidence'] for item in findings) == 2
    assert sum(second in item['evidence'] for item in findings) == 1
    assert any('idk' in item['evidence'] and first in item['evidence'] for item in findings)
    assert all(item['criterion'] == 'persona_shorthand' for item in findings)


def test_shorthand_review_flags_repetition_crowding_and_unsupported_forms():
    people = identities(count=1)
    profiles, _ = assign_personas(people, request(speaker_profiles={'sender': {
        'abbreviation_frequency': 'occasional', 'slang_frequency': 'occasional'}}), 3, 'JOB_A')
    sender = people[0]['identity_id']

    findings = shorthand_findings([(sender, 'idk tbh btw I might join'),
                                   (sender, 'idk if I can'),
                                   (sender, 'idk about that rofl')], profiles)

    assert any('crowded' in item['evidence'] and sender in item['evidence'] for item in findings)
    assert any('unsupported' in item['evidence'] and sender in item['evidence'] for item in findings)
    assert any('repeats idk' in item['evidence'] and sender in item['evidence'] for item in findings)


def test_serious_context_suppresses_humor_but_keeps_nontrivializing_forms():
    people = identities(count=1)
    profiles, _ = assign_personas(people, request(speaker_profiles={'sender': {
        'abbreviation_frequency': 'occasional', 'slang_frequency': 'occasional',
        'preferred_short_forms': ['idk', 'lol']}}), 3, 'JOB_A')
    sender = people[0]['identity_id']

    findings = shorthand_findings([(sender, 'idk what to say rn'),
                                   (sender, 'lol I am in a crisis')], profiles, serious=True)

    assert len(findings) == 1
    assert sender in findings[0]['evidence'] and 'flippant lol' in findings[0]['evidence']
    assert shorthand_findings([(sender, 'idk what to say rn')], profiles, serious=True) == []
    assert any('contextually risky asap' in item['evidence'] for item in
               shorthand_findings([(sender, 'call asap')], profiles, serious=True))
    assert shorthand_findings([(sender, 'lol that silly mix-up was funny')], profiles, serious=False) == []
    assert shorthand_findings([(sender, 'I am not sure about that')], profiles, serious=False) == []
    assert serious_context('A grieving person has learned of an invented relative’s death')


def test_new_acronyms_have_meanings_bans_and_sensitive_context_checks():
    people = identities(count=1)
    sender = people[0]['identity_id']
    profiles, _ = assign_personas(people, request(speaker_profiles={'sender': {
        'abbreviation_frequency': 'occasional', 'swearing_level': 'mild',
        'preferred_short_forms': ['ttyl', 'lmao', 'wdym', 'fr']}}), 5, 'JOB_A')
    assert profiles[sender]['preferred_short_forms'] == ['ttyl', 'lmao', 'wdym', 'fr']
    assert shorthand_findings([(sender, 'lmao that cake slid right off')], profiles) == []
    serious = shorthand_findings([(sender, 'lmao I am grieving')], profiles, serious=True)
    assert any('flippant lmao' in item['evidence'] for item in serious)
    assert any('contextually risky ttyl' in item['evidence'] for item in
               shorthand_findings([(sender, 'ttyl')], profiles, serious=True))
    banned, _ = assign_personas(people, request(voice_guidance='No abbreviations', speaker_profiles={
        'sender': {'preferred_short_forms': ['ttyl', 'lmao']}}), 5, 'JOB_A')
    assert banned[sender]['preferred_short_forms'] == []
    assert any('forbidden abbreviation ttyl' in item['evidence'] for item in
               shorthand_findings([(sender, 'ttyl')], banned))
    clean, _ = assign_personas(people, request(speaker_profiles={'sender': {
        'abbreviation_frequency': 'occasional', 'swearing_level': 'none',
        'preferred_short_forms': ['lmao', 'fr']}}), 5, 'JOB_A')
    assert clean[sender]['preferred_short_forms'] == ['fr']


def test_shorthand_guide_passes_meanings_without_a_usage_quota():
    profiles, _ = assign_personas(identities(count=2), request(speaker_profiles={
        'sender': {'preferred_short_forms': ['idk', 'tbh', 'lol']} }), 7, 'JOB_A')

    guide = shorthand_guide(profiles)

    assert guide['version'] == 3
    assert guide['forms']['idk']['meaning'] == 'I do not know'
    assert guide['forms']['tbh']['family'] == 'candor'
    assert guide['forms']['lol']['contexts'] == ('general',)
    assert guide['forms']['bruhhh']['family'] == 'reaction'
    assert guide['forms']['girllll']['contexts'] == ('general',)
    assert guide['forms']['ttyl']['meaning'].startswith('talk to you later')
    assert guide['forms']['lmao']['family'] == 'humor'
    assert guide['forms']['imo']['family'] == 'candor'
    assert guide['forms']['wdym']['family'] == 'uncertainty'
    assert guide['forms']['iykyk']['contexts'] == ('general',)
    assert guide['forms']['fr']['meaning'].startswith('for real')
    assert len(guide['forms']) <= 40


def test_serious_shorthand_failure_retries_with_focused_finding(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    job_id = 'JOB_SHORTHAND_REVIEW'
    sender = generate_identity(1, job_id=job_id).identity_id
    backend.responses['Content'].extend([
        dict(title='Messages', paragraphs=[], messages=[dict(sender=sender,
            timestamp='2026-11-25T12:00:00+00:00', text='I need help lol right now')]),
        dict(title='Messages', paragraphs=[], messages=[dict(sender=sender,
            timestamp='2026-11-25T12:01:00+00:00', text='I need help right now please')]),
    ])
    workflow = ArtifactWorkflow(settings, backend, fixture_renderer)
    chat = Request(job_id=job_id, category='messaging', prompt='One-sided messages during a suicide crisis',
                   target_words=6, message_count={'minimum': 1, 'maximum': 1}, output_formats=['png'],
                   speaker_profiles={'sender': {'abbreviation_frequency': 'occasional',
                                                'preferred_short_forms': ['lol']}})

    result = workflow.run(chat, require_human_review=True)

    assert result['status'] == 'pending_human_review'
    assert result['attempts'] == 2
    assert any(item['criterion'] == 'persona_shorthand' and sender in item['evidence']
               for item in result['corrections'][0]['findings'])
    assert result['corrections'][1]['outcome'] == 'review_passed'
    generations = [call for call in backend.calls if call['schema'] == 'Content']
    reviews = [call for call in backend.calls if call['schema'] == 'QualityReport']
    assert generations[0]['payload']['shorthand_guide']['forms']['lol']['family'] == 'humor'
    assert reviews[0]['payload']['shorthand_guide']['forms']['lol']['meaning']
    assert any(item['criterion'] == 'persona_shorthand'
               for item in generations[1]['payload']['findings'])


def test_shorthand_failure_at_attempt_limit_keeps_unresolved_finding(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.limits.attempts = 2
    backend = FakeBackend()
    job_id = 'JOB_SHORTHAND_LIMIT'
    sender = generate_identity(1, job_id=job_id).identity_id
    message = dict(title='Messages', paragraphs=[], messages=[dict(sender=sender,
        timestamp='2026-11-25T12:00:00+00:00', text='idk I can join later')])
    backend.responses['Content'].extend([message, message])
    chat = Request(job_id=job_id, category='messaging', prompt='One-sided messages', target_words=5,
                   message_count={'minimum': 1, 'maximum': 1}, output_formats=['png'],
                   speaker_profiles={'sender': {'abbreviation_frequency': 'none'}})

    result = ArtifactWorkflow(settings, backend, fixture_renderer).run(chat, require_human_review=True)

    assert result['status'] == 'quarantined'
    assert result['attempts'] == 2
    assert any(item['criterion'] == 'persona_shorthand' and sender in item['evidence']
               for item in result['findings'])


def test_expanded_persona_profile_persists_without_rendering(tmp_path):
    profiles, selection = assign_personas(identities(), request(), 23, 'JOB_A')
    profile = next(iter(profiles.values()))
    path = tmp_path / 'system.sqlite'
    store = Store(path)
    try:
        run_id = store.create_run({}, {})['id']
        store.save_record('personas', run_id, dict(profile, selection=selection))
    finally:
        store.close()
    reopened = Store(path)
    try:
        saved = reopened.records('personas', run_id)
    finally:
        reopened.close()

    assert saved[0]['preset_id'] == profile['preset_id']
    assert saved[0]['personality'] == profile['personality']
    assert saved[0]['selection']['catalog_version'] == 4
    assert saved[0]['shorthand_catalog_version'] == 3
    assert saved[0]['abbreviation_frequency'] == profile['abbreviation_frequency']
    assert saved[0]['preferred_expression_families'] == profile['preferred_expression_families']


def test_archetype_and_texting_habits_are_independent():
    people = identities()
    profiles, _ = assign_personas(people, request(speaker_profiles={
        'sender': {'archetype': 'corporate', 'punctuation_style': 'sparse'},
        'responder_1': {'archetype': 'corporate', 'punctuation_style': 'polished'},
        'responder_2': {'archetype': 'relaxed', 'punctuation_style': 'sparse'},
    }), 13, 'JOB_A')
    first, second, third = (profiles[person['identity_id']] for person in people[:3])

    assert first['archetype'] == second['archetype'] == 'corporate'
    assert first['punctuation_style'] != second['punctuation_style']
    assert first['archetype'] != third['archetype']
    assert first['punctuation_style'] == third['punctuation_style']


def test_unpunctuated_and_loose_styles_are_seeded_and_personality_weighted():
    people = identities(count=1)
    sender = people[0]['identity_id']
    relaxed = request(speaker_profiles={'sender': {'archetype': 'relaxed'}})
    strict = request(speaker_profiles={'sender': {'archetype': 'strict'}})
    first, _ = assign_personas(people, relaxed, 21, 'JOB_A')
    repeated, _ = assign_personas(people, relaxed, 21, 'JOB_B')
    assert first == repeated
    relaxed_profiles = [assign_personas(people, relaxed, seed, 'JOB_A')[0][sender] for seed in range(80)]
    strict_profiles = [assign_personas(people, strict, seed, 'JOB_A')[0][sender] for seed in range(80)]
    assert sum(profile['punctuation_style'] == 'unpunctuated' for profile in relaxed_profiles) > sum(
        profile['punctuation_style'] == 'unpunctuated' for profile in strict_profiles)
    assert sum(profile['grammar_style'] == 'loose' for profile in relaxed_profiles) > sum(
        profile['grammar_style'] == 'loose' for profile in strict_profiles)
    explicit, _ = assign_personas(people, request(speaker_profiles={'sender': {
        'archetype': 'strict', 'punctuation_style': 'unpunctuated', 'grammar_style': 'loose'}}), 21, 'JOB_A')
    assert explicit[sender]['punctuation_style'] == 'unpunctuated'
    assert explicit[sender]['grammar_style'] == 'loose'
    assert PersonaProfile.model_validate(explicit[sender]).punctuation == 'minimal'


def test_text_guidance_selects_no_punctuation_and_minor_grammar_issues():
    people = identities(count=2)
    profiles, _ = assign_personas(people, request(speaker_styles={
        'sender': 'ignores punctuation and has minor grammar errors',
        'responder_1': 'uses proper grammar and polished punctuation',
    }), 9, 'JOB_A')
    assert profiles[people[0]['identity_id']]['punctuation_style'] == 'unpunctuated'
    assert profiles[people[0]['identity_id']]['grammar_style'] == 'loose'
    assert profiles[people[1]['identity_id']]['punctuation_style'] == 'polished'
    assert profiles[people[1]['identity_id']]['grammar_style'] == 'standard'
    with pytest.raises(ValueError):
        request(speaker_profiles={'sender': {'punctuation_style': 'random'}})
    with pytest.raises(ValueError):
        request(speaker_profiles={'sender': {'grammar_style': 'garbled'}})


def test_explicit_structured_habits_and_global_bans_override_defaults():
    people = identities()
    profiles, selection = assign_personas(people, request(
        voice_guidance='No emojis and no swearing', speaker_profiles={
            'sender': {'archetype': 'strict', 'burst_tendency': 'burst', 'bubble_length': 'short',
                       'emoji_frequency': 'occasional', 'swearing_level': 'occasional'},
            'responder_1': {'archetype': 'relaxed', 'grammar_style': 'casual'},
        }), 5, 'JOB_A')

    assert profiles[people[0]['identity_id']]['archetype'] == 'strict'
    assert profiles[people[0]['identity_id']]['burst_tendency'] == 'burst'
    assert profiles[people[1]['identity_id']]['grammar_style'] == 'casual'
    assert all(profile['emoji_frequency'] == profile['swearing_level'] == 'none'
               for profile in profiles.values())
    assert selection['speaker_profiles']['sender']['archetype'] == 'strict'
    assert selection['no_emojis'] and selection['no_swearing']


def test_free_text_habits_and_conflicting_references_are_checked():
    people = identities()
    profiles, _ = assign_personas(people, request(speaker_styles={
        'sender': 'short bursts with poor punctuation, spelling errors, and some swearing',
        'responder_1': 'strict and long-form messages',
    }), 7, 'JOB_A')
    first, second = (profiles[person['identity_id']] for person in people[:2])

    assert (first['burst_tendency'], first['punctuation_style'],
            first['spelling_error_tendency'], first['swearing_level']) == (
                'burst', 'sparse', 'occasional', 'occasional')
    assert second['archetype'] == 'strict' and second['bubble_length'] == 'long'
    with pytest.raises(ValueError, match='Conflicting'):
        assign_personas(people, request(speaker_styles={'sender': 'terse'},
                                        speaker_profiles={people[0]['identity_id']: {'archetype': 'corporate'}}),
                        7, 'JOB_A')
    with pytest.raises(ValueError, match='conflict'):
        assign_personas(people, request(speaker_profiles={'sender': {
            'burst_tendency': 'burst', 'bubble_length': 'long'}}), 7, 'JOB_A')


def test_profile_rejects_unsupported_habits_and_never_contains_history():
    with pytest.raises(ValueError):
        request(speaker_profiles={'sender': {'burst_tendency': 'endless'}})
    profiles, _ = assign_personas(identities(), request(), 3, 'JOB_A')
    forbidden = {'messages', 'posts', 'previous_content', 'series_history', 'scenario'}
    assert all(not forbidden.intersection(profile) for profile in profiles.values())


def test_turn_plan_allocates_bursts_and_long_bubbles_within_count():
    people = identities(count=6)
    chat_request = request(participants={'minimum': 6, 'maximum': 6},
                           message_count={'minimum': 8, 'maximum': 8},
                           target_words=100, speaker_profiles={
                               'sender': {'burst_tendency': 'burst', 'bubble_length': 'short'},
                               'responder_1': {'burst_tendency': 'single', 'bubble_length': 'long'},
                           })
    profiles, _ = assign_personas(people, chat_request, 7, 'JOB_A')

    plan = plan_turns(chat_request, people, profiles)

    assert plan['bubble_count'] == 8
    assert sum(turn['bubble_count'] for turn in plan['turns']) == 8
    assert {turn['identity_id'] for turn in plan['turns']} == set(profiles)
    burst = next(turn for turn in plan['turns'] if turn['identity_id'] == people[0]['identity_id'])
    long_form = next(turn for turn in plan['turns'] if turn['identity_id'] == people[1]['identity_id'])
    assert 2 <= burst['bubble_count'] <= 3
    assert long_form['bubble_count'] == 1
    assert long_form['bubble_word_targets'][0] > burst['bubble_word_targets'][0]
    assert plan['required_bursts'] == [people[0]['identity_id']]


def test_voice_review_cites_forbidden_emoji_profanity_and_missing_burst():
    people = identities(count=2)
    chat_request = request(participants={'minimum': 2, 'maximum': 2},
                           message_count={'minimum': 3, 'maximum': 3},
                           speaker_profiles={'sender': {'burst_tendency': 'burst',
                                                        'bubble_length': 'short',
                                                        'emoji_frequency': 'none',
                                                        'swearing_level': 'none'}})
    profiles, _ = assign_personas(people, chat_request, 3, 'JOB_A')
    plan = plan_turns(chat_request, people, profiles)
    content = type('ContentView', (), {'messages': [
        type('MessageView', (), {'sender': people[0]['identity_id'], 'text': 'Damn, I am here now 🙂'})(),
        type('MessageView', (), {'sender': people[1]['identity_id'], 'text': 'I can listen for a while'})(),
        type('MessageView', (), {'sender': people[0]['identity_id'], 'text': 'Give me a moment'})(),
    ]})()

    findings = voice_findings(content, people, profiles, plan)

    assert {item['criterion'] for item in findings} == {'persona_voice', 'persona_rhythm'}
    assert all(people[0]['identity_id'] in item['evidence'] for item in findings)
    assert any('emoji' in item['evidence'] for item in findings)
    assert any('profanity' in item['evidence'] for item in findings)


def test_voice_review_flags_polished_sparse_voice_and_forbidden_typo():
    people = identities(count=1)
    profiles, _ = assign_personas(people, request(speaker_profiles={'sender': {
        'punctuation_style': 'sparse', 'capitalization_style': 'mostly_lowercase',
        'spelling_error_tendency': 'none', 'grammar_style': 'fragments'}}), 9, 'JOB_A')
    content = type('ContentView', (), {'messages': [
        type('MessageView', (), {'sender': people[0]['identity_id'], 'text': value})()
        for value in ('I need teh address.', 'Can you check the time.', 'Please send a note.')
    ]})()

    findings = voice_findings(content, people, profiles)

    assert len(findings) == 3
    assert all(people[0]['identity_id'] in item['evidence'] for item in findings)
    assert any('teh' in item['evidence'] for item in findings)
    assert any('full stop' in item['evidence'] for item in findings)
    assert any('capital' in item['evidence'] for item in findings)


def test_unpunctuated_review_requires_repeated_drift_and_loose_grammar_is_optional():
    people = identities(count=1)
    sender = people[0]['identity_id']
    profiles, _ = assign_personas(people, request(speaker_profiles={'sender': {
        'punctuation_style': 'unpunctuated', 'grammar_style': 'loose',
        'capitalization_style': 'standard'}}), 8, 'JOB_A')
    def content(texts):
        return type('ContentView', (), {'messages': [
            type('MessageView', (), {'sender': sender, 'text': text})() for text in texts
        ]})()

    drift = voice_findings(content(['Meet by the shore.', 'Bring the blue bag.', 'We can leave early.']), people, profiles)
    assert len(drift) == 1
    assert drift[0]['criterion'] == 'persona_voice'
    assert sender in drift[0]['evidence'] and 'sentence punctuation' in drift[0]['evidence']
    assert voice_findings(content(['Meet by the shore.', 'Bring the blue bag']), people, profiles) == []
    assert voice_findings(content(['meet by the shore', 'bring the blue bag', 'we can leave early']), people, profiles) == []


def test_optional_emoji_and_mild_swearing_are_not_quotas_or_false_failures():
    people = identities(count=1)
    profiles, _ = assign_personas(people, request(speaker_profiles={'sender': {
        'emoji_frequency': 'occasional', 'swearing_level': 'mild'}}), 4, 'JOB_A')
    content = type('ContentView', (), {'messages': [
        type('MessageView', (), {'sender': people[0]['identity_id'], 'text': value})()
        for value in ('Damn, the bus left early 🙂', 'I will try the next one')
    ]})()

    assert voice_findings(content, people, profiles) == []


def test_lmao_respects_a_personas_no_swearing_setting():
    people = identities(count=1)
    profiles, _ = assign_personas(people, request(speaker_profiles={'sender': {
        'abbreviation_frequency': 'occasional', 'swearing_level': 'none'}}), 4, 'JOB_A')
    content = type('ContentView', (), {'messages': [
        type('MessageView', (), {'sender': people[0]['identity_id'], 'text': 'lmao the cake fell'})()
    ]})()
    findings = voice_findings(content, people, profiles)
    assert any('profanity' in item['evidence'] and people[0]['identity_id'] in item['evidence']
               for item in findings)


def test_explicit_speaker_guidance_and_no_emoji_override_defaults():
    people = identities()
    profiles, selection = assign_personas(
        people, request(voice_guidance='No emojis', speaker_styles={'sender': 'terse, fragmented',
                                                                    'responder_2': 'warm and direct'}),
        4, 'JOB_A')

    assert profiles[people[0]['identity_id']]['cadence'] == 'brief'
    assert profiles[people[0]['identity_id']]['punctuation'] == 'fragments'
    assert profiles[people[2]['identity_id']]['directness'] == 'direct'
    assert profiles[people[2]['identity_id']]['vocabulary_register'] == 'gentle'
    assert all(profile['emoji_preference'] == 'none' for profile in profiles.values())
    assert selection['speaker_styles']['responder_2'] == 'warm and direct'


def test_invalid_or_conflicting_speaker_style_is_rejected():
    people = identities()
    with pytest.raises(ValueError, match='does not match'):
        assign_personas(people, request(speaker_styles={'responder_8': 'warm'}), 1, 'JOB_A')
    with pytest.raises(ValueError, match='Conflicting'):
        assign_personas(people, request(speaker_styles={'sender': 'terse',
                                                       people[0]['identity_id']: 'warm'}), 1, 'JOB_A')


def test_request_rejects_bad_style_keys():
    with pytest.raises(ValueError, match='Speaker styles'):
        request(speaker_styles={'real person name': 'copy this voice'})


def test_formal_record_keeps_default_genre_without_explicit_voice_request():
    formal = Request(category='medical', topic='Invented formal record', target_words=80,
                     participants={'minimum': 2, 'maximum': 2})
    assert personas_enabled(formal) is False
    assert personas_enabled(formal.model_copy(update={'voice_guidance': 'reflective author'})) is True
    single_author = Request(category='creative', topic='Invented narrative', target_words=80)
    assert personas_enabled(single_author) is False
    assert personas_enabled(single_author.model_copy(update={'voice_guidance': 'reflective character voice'})) is True


def test_uniform_speaker_messages_receive_identity_specific_findings():
    people = identities()
    profiles, _ = assign_personas(people, request(), 1, 'JOB_A')
    content = type('ContentView', (), {'messages': [
        type('MessageView', (), {'sender': people[0]['identity_id'], 'text': 'I am here with you now'})(),
        type('MessageView', (), {'sender': people[1]['identity_id'], 'text': 'I am here with you now'})(),
        type('MessageView', (), {'sender': people[0]['identity_id'], 'text': 'We can work through this together'})(),
        type('MessageView', (), {'sender': people[1]['identity_id'], 'text': 'We can work through this together'})(),
    ]})()

    findings = voice_findings(content, people, profiles)

    assert any(item['criterion'] == 'persona_voice' and people[0]['identity_id'] in item['evidence']
               and people[1]['identity_id'] in item['evidence'] for item in findings)


def test_voice_failure_retries_and_personas_persist_with_pending_artifact(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate = 0
    backend = FakeBackend()
    job_id = 'JOB_PERSONA_REVIEW'
    first = generate_identity(1, job_id=job_id).identity_id
    second = generate_identity(2, job_id=job_id).identity_id
    def messages(texts):
        return [dict(sender=first if index % 2 == 0 else second,
                     timestamp=f'2026-11-25T12:0{index}:00+00:00', text=text)
                for index, text in enumerate(texts)]
    backend.responses['Content'].extend([
        dict(title='Group chat', paragraphs=[], messages=messages([
            'I am here with you now', 'I am here with you now',
            'We can work through this together', 'We can work through this together'])),
        dict(title='Group chat', paragraphs=[], messages=messages([
            'I can stay nearby for a while', 'Tell me what you need first',
            'I will keep listening to you', 'Let us ask someone you trust to join'])),
    ])
    workflow = ArtifactWorkflow(settings, backend, fixture_renderer)
    chat_request = Request(job_id=job_id, category='messaging', prompt='Four messages from two speakers',
                           target_words=26, participants={'minimum': 2, 'maximum': 2},
                           message_count={'minimum': 4, 'maximum': 4}, output_formats=['png'])
    result = workflow.run(chat_request, require_human_review=True)

    assert result['status'] == 'pending_human_review'
    assert result['attempts'] == 2
    assert any(item['criterion'] == 'persona_voice' for item in result['corrections'][0]['findings'])
    assert result['corrections'][1]['outcome'] == 'review_passed'
    store = Store(workflow._database_path())
    try:
        saved = store.records('personas', result['run_id'])
    finally:
        store.close()
    assert len(saved) == 2
    assert {item['identity_id'] for item in saved} == set(result['personas'])
    assert all(item['selection']['seed'] == 0 for item in saved)
    assert not list((tmp_path / 'accepted').rglob('*.png'))
    restarted = ArtifactWorkflow(settings, FakeBackend(), fixture_renderer).run(
        chat_request, require_human_review=True)
    assert restarted['personas'] == result['personas']
    rejected = workflow.decide_artifact(job_id, result['artifact_id'], 'reject', 'Voices are still too similar')
    assert rejected['status'] == 'rejected'
    assert not list((tmp_path / 'accepted').rglob('*.png'))


def test_unpunctuated_drift_retries_and_keeps_profile_pending(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    job_id = 'JOB_UNPUNCTUATED_REVIEW'
    sender = generate_identity(1, job_id=job_id).identity_id
    def messages(texts):
        return [dict(sender=sender, timestamp=f'2026-11-25T12:0{index}:00+00:00', text=text)
                for index, text in enumerate(texts)]
    backend.responses['Content'].extend([
        dict(title='Beach plans', paragraphs=[], messages=messages([
            'Meet by the shore.', 'Bring the blue bag.', 'We can leave early.'])),
        dict(title='Beach plans', paragraphs=[], messages=messages([
            'meet by the shore', 'bring the blue bag', 'we can leave early'])),
    ])
    workflow = ArtifactWorkflow(settings, backend, fixture_renderer)
    chat_request = Request(job_id=job_id, category='messaging', prompt='One-sided beach planning chat',
                           target_words=12, participants={'minimum': 1, 'maximum': 1},
                           message_count={'minimum': 3, 'maximum': 3}, output_formats=['png'],
                           speaker_profiles={'sender': {'punctuation_style': 'unpunctuated',
                                                        'grammar_style': 'loose'}})

    result = workflow.run(chat_request, require_human_review=True)

    assert result['status'] == 'pending_human_review'
    assert result['attempts'] == 2
    assert any(item['criterion'] == 'persona_voice' and sender in item['evidence']
               for item in result['corrections'][0]['findings'])
    assert result['corrections'][1]['outcome'] == 'review_passed'
    assert result['personas'][sender]['punctuation_style'] == 'unpunctuated'
    assert result['personas'][sender]['grammar_style'] == 'loose'
    stored = json.loads(open(result['ground_truth_path']).read())
    assert stored['personas'][sender] == result['personas'][sender]
    assert not list((tmp_path / 'accepted').rglob('*.png'))


def test_inline_emoji_profile_reaches_pending_artifact_and_storage(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    job_id = 'JOB_INLINE_EMOJI'
    sender = generate_identity(1, job_id=job_id).identity_id
    chat_request = Request(job_id=job_id, category='messaging', prompt='One-sided beach planning chat',
                           target_words=9, participants={'minimum': 1, 'maximum': 1},
                           message_count={'minimum': 1, 'maximum': 1}, output_formats=['png'],
                           speaker_profiles={'sender': {'archetype': 'expressive',
                                                        'emoji_frequency': 'occasional',
                                                        'emoji_placement': 'between_sentences'}})
    expected, _ = assign_personas([generate_identity(1, job_id=job_id).model_dump()],
                                  chat_request, 0, job_id)
    emoji = expected[sender]['emoji_palette'][0]
    backend.responses['Content'].append(dict(title='Beach plans', paragraphs=[], messages=[
        dict(sender=sender, timestamp='2026-11-25T12:00:00+00:00',
             text=f'We meet at noon {emoji} I will bring snacks')]))

    result = ArtifactWorkflow(settings, backend, fixture_renderer).run(chat_request, require_human_review=True)

    assert result['status'] == 'pending_human_review'
    assert result['attempts'] == 1
    assert result['personas'][sender]['emoji_placement'] == 'between_sentences'
    assert result['content']['messages'][0]['text'].split().index(emoji) == 4
    assert any(call['schema'] == 'Content' and call['payload']['personas'][sender]['emoji_placement'] == 'between_sentences'
               for call in backend.calls)
    store = Store(Path(settings.data_dir) / 'system.sqlite')
    try:
        saved = store.records('personas', result['run_id'])
    finally:
        store.close()
    assert saved[0]['emoji_placement'] == 'between_sentences'
    assert not list((tmp_path / 'accepted').rglob('*.png'))


def test_explicit_burst_and_language_bans_retry_then_pass(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    job_id = 'JOB_BURST_VOICE'
    sender = generate_identity(1, job_id=job_id).identity_id
    responder = generate_identity(2, job_id=job_id).identity_id
    backend.responses['Content'].extend([
        dict(title='Chat', paragraphs=[], messages=[
            dict(sender=sender, timestamp='2026-11-25T12:00:00+00:00', text='Damn, I am here now 🙂'),
            dict(sender=responder, timestamp='2026-11-25T12:01:00+00:00', text='I can help with that'),
            dict(sender=sender, timestamp='2026-11-25T12:02:00+00:00', text='Let us talk through it')]),
        dict(title='Chat', paragraphs=[], messages=[
            dict(sender=sender, timestamp='2026-11-25T12:00:00+00:00', text='I am here now'),
            dict(sender=sender, timestamp='2026-11-25T12:01:00+00:00', text='Give me a second'),
            dict(sender=responder, timestamp='2026-11-25T12:02:00+00:00', text='I can wait with you')]),
    ])
    workflow = ArtifactWorkflow(settings, backend, fixture_renderer)
    chat_request = Request(job_id=job_id, category='messaging', prompt='Three messages from two speakers',
                           target_words=15, participants={'minimum': 2, 'maximum': 2},
                           message_count={'minimum': 3, 'maximum': 3}, output_formats=['png'],
                           speaker_profiles={'sender': {'burst_tendency': 'burst',
                                                        'bubble_length': 'short',
                                                        'emoji_frequency': 'none',
                                                        'swearing_level': 'none'}})

    result = workflow.run(chat_request, require_human_review=True)

    assert result['status'] == 'pending_human_review'
    assert result['attempts'] == 2
    assert {'persona_voice', 'persona_rhythm'} <= {
        item['criterion'] for item in result['corrections'][0]['findings']}
    assert result['corrections'][1]['outcome'] == 'review_passed'
    assert result['turn_plan']['bubble_count'] == 3
    generations = [call for call in backend.calls if call['schema'] == 'Content']
    assert generations[0]['payload']['turn_plan'] == result['turn_plan']
    assert generations[0]['payload']['personas'] == result['personas']


def test_no_emoji_voice_direction_is_enforced_during_review(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    job_id = 'JOB_NO_EMOJI'
    sender = generate_identity(1, job_id=job_id).identity_id
    backend.responses['Content'].extend([
        dict(title='Messages', paragraphs=[], messages=[dict(sender=sender,
            timestamp='2026-11-25T12:00:00+00:00', text='I am here now 🙂')]),
        dict(title='Messages', paragraphs=[], messages=[dict(sender=sender,
            timestamp='2026-11-25T12:01:00+00:00', text='I am here now')]),
    ])

    result = ArtifactWorkflow(settings, backend, fixture_renderer).run(
        Request(job_id=job_id, category='messaging', prompt='One-sided messages. No emojis.',
                target_words=4, voice_guidance='No emojis',
                message_count={'minimum': 1, 'maximum': 1}, output_formats=['png']),
        require_human_review=True)

    assert result['status'] == 'pending_human_review'
    assert result['attempts'] == 2
    assert any(item['criterion'] == 'persona_voice' for item in result['corrections'][0]['findings'])


def test_voice_failure_at_attempt_limit_is_quarantined_with_findings(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    settings.limits.attempts = 2
    backend = FakeBackend()
    job_id = 'JOB_VOICE_LIMIT'
    first = generate_identity(1, job_id=job_id).identity_id
    second = generate_identity(2, job_id=job_id).identity_id
    messages = [dict(sender=first if index % 2 == 0 else second,
                     timestamp=f'2026-11-25T12:0{index}:00+00:00',
                     text='I am here with you now' if index < 2 else 'We can work through this together')
                for index in range(4)]
    backend.responses['Content'].extend([dict(title='Group chat', paragraphs=[], messages=messages)] * 2)
    workflow = ArtifactWorkflow(settings, backend, fixture_renderer)

    result = workflow.run(Request(job_id=job_id, category='messaging', prompt='Four messages',
                                  target_words=26, participants={'minimum': 2, 'maximum': 2},
                                  message_count={'minimum': 4, 'maximum': 4}, output_formats=['png']),
                          require_human_review=True)

    assert result['status'] == 'quarantined'
    assert result['attempts'] == 2
    assert any(item['criterion'] == 'persona_voice' for item in result['findings'])
    assert all(item['outcome'] == 'revision_needed' for item in result['corrections'])
    assert not result['artifacts']
    saved = json.loads(open(result['ground_truth_path']).read())
    assert saved['status'] == 'quarantined'
    assert saved['findings'] == result['findings']
    assert not list((tmp_path / 'accepted').rglob('*.png'))
