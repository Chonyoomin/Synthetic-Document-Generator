from .ai_chatbot import ai_turn_plan, ai_roles
from .messaging_confirmation import select_message_count
import hashlib
import re
from difflib import SequenceMatcher
from typing import Literal

from pydantic import Field, model_validator

from .contracts import Archetype, Contract
from .shorthand import EXPRESSION_FAMILIES, SHORTHAND_CATALOG, SHORTHAND_CATALOG_VERSION, serious_context, shorthand_findings


PRESET_FIELDS = ('preset_id', 'personality', 'emotional_expressiveness', 'directness',
                 'cadence', 'punctuation', 'vocabulary_register', 'emoji_preference')


PERSONA_PRESETS = (
    ('quietly_curious', 'quietly curious', 'reserved', 'balanced', 'measured', 'questions', 'plain', 'none'),
    ('warmly_decisive', 'warm and decisive', 'open', 'direct', 'brief', 'complete', 'gentle', 'rare'),
    ('patient_observer', 'patiently observant', 'steady', 'indirect', 'measured', 'minimal', 'plain', 'none'),
    ('frank_reflector', 'frank and reflective', 'reflective', 'direct', 'detailed', 'fragments', 'precise', 'none'),
    ('lightly_social', 'social and approachable', 'open', 'balanced', 'brief', 'questions', 'casual', 'occasional'),
    ('careful_planner', 'careful and methodical', 'reserved', 'direct', 'detailed', 'complete', 'precise', 'none'),
    ('steady_companion', 'steady and considerate', 'steady', 'balanced', 'measured', 'complete', 'gentle', 'rare'),
    ('introspective_listener', 'introspective and attentive', 'reflective', 'indirect', 'brief', 'minimal', 'gentle', 'none'),
    ('candid_explainer', 'candid and expressive', 'open', 'direct', 'measured', 'complete', 'plain', 'rare'),
    ('measured_skeptic', 'measured and questioning', 'reserved', 'indirect', 'detailed', 'questions', 'precise', 'none'),
    ('gentle_questioner', 'gently inquisitive', 'open', 'indirect', 'measured', 'questions', 'gentle', 'rare'),
    ('plainspoken_ally', 'plainspoken and reliable', 'steady', 'direct', 'brief', 'fragments', 'casual', 'none'),
    ('thoughtful_connector', 'thoughtful and sociable', 'reflective', 'balanced', 'detailed', 'complete', 'casual', 'occasional'),
    ('calm_analyst', 'calm and analytical', 'steady', 'balanced', 'detailed', 'minimal', 'precise', 'none'),
    ('expressive_observer', 'expressive and observant', 'open', 'indirect', 'brief', 'fragments', 'plain', 'occasional'),
    ('deliberate_helper', 'deliberate and considerate', 'reserved', 'direct', 'measured', 'questions', 'gentle', 'none'),
    ('curious_realist', 'curious and pragmatic', 'reflective', 'direct', 'measured', 'minimal', 'plain', 'rare'),
    ('animated_collaborator', 'energetic and collaborative', 'open', 'balanced', 'detailed', 'fragments', 'casual', 'occasional'),
)


ARCHETYPE_DESCRIPTIONS = {
    'corporate': 'orderly and professionally courteous',
    'relaxed': 'easygoing and unhurried',
    'strict': 'firm and precise',
    'warm': 'openly caring',
    'reserved': 'careful and understated',
    'candid': 'plainspoken and frank',
    'analytical': 'observant and systematic',
    'reflective': 'thoughtful and inward-looking',
    'practical': 'focused on concrete next steps',
    'patient': 'unhurried and attentive',
    'curious': 'interested and questioning',
    'gentle': 'soft-spoken and considerate',
    'expressive': 'emotionally forthcoming',
    'skeptical': 'careful about assumptions',
    'methodical': 'organized and deliberate',
    'conversational': 'social and informal',
    'guarded': 'hesitant to reveal feelings',
    'reassuring': 'calm and affirming',
}


STYLE_OPTIONS = {
    'burst_tendency': ('single', 'mixed', 'burst'),
    'bubble_length': ('short', 'medium', 'long'),
    'emoji_frequency': ('none', 'rare', 'occasional'),
    'punctuation_style': ('polished', 'casual', 'sparse', 'unpunctuated'),
    'capitalization_style': ('standard', 'mostly_lowercase', 'mixed'),
    'spelling_error_tendency': ('none', 'rare', 'occasional'),
    'grammar_style': ('standard', 'casual', 'fragments', 'loose'),
    'swearing_level': ('none', 'mild', 'occasional'),
    'emotional_expressiveness': ('reserved', 'open', 'steady', 'reflective'),
    'directness': ('indirect', 'balanced', 'direct'),
    'vocabulary_register': ('casual', 'plain', 'precise', 'gentle'),
}


ARCHETYPE_HINTS = {
    'corporate': {'vocabulary_register': 'precise', 'directness': 'balanced'},
    'relaxed': {'vocabulary_register': 'casual'},
    'strict': {'directness': 'direct'},
    'warm': {'emotional_expressiveness': 'open', 'vocabulary_register': 'gentle'},
    'reserved': {'emotional_expressiveness': 'reserved'},
    'candid': {'directness': 'direct'},
    'analytical': {'vocabulary_register': 'precise'},
    'reflective': {'emotional_expressiveness': 'reflective'},
    'practical': {'directness': 'direct'},
    'patient': {'emotional_expressiveness': 'steady'},
    'gentle': {'vocabulary_register': 'gentle'},
    'expressive': {'emotional_expressiveness': 'open'},
    'methodical': {'vocabulary_register': 'precise'},
    'conversational': {'vocabulary_register': 'casual'},
    'guarded': {'emotional_expressiveness': 'reserved'},
    'reassuring': {'vocabulary_register': 'gentle'},
}


EMOJI_PALETTES = {
    'warm': ('🫶', '💛', '🥹', '✨'),
    'gentle': ('🤍', '🫶', '💛', '🌿'),
    'reassuring': ('🤍', '🫶', '💛', '🌿'),
    'expressive': ('😭', '😂', '✨', '💖', '🫠'),
    'conversational': ('😂', '😭', '🙃', '✨', '💛'),
    'relaxed': ('😅', '😂', '🙃', '✌️', '🫠'),
    'candid': ('😅', '🙃', '🫠', '💛'),
    'corporate': ('👍', '✅', '🙂'),
    'strict': ('👍', '✅', '🙂'),
    'methodical': ('👍', '✅', '🙂'),
    'analytical': ('👍', '🤔', '✅'),
    'guarded': ('😅', '🫠', '🤍'),
}


class PersonaProfile(Contract):
    identity_id: str = Field(pattern=r'^PERSON_[0-9]{6,}$')
    role: str = Field(min_length=1)
    profile_version: Literal[2, 3, 4] = 2
    preset_id: str = ''
    personality: str = Field(default='', max_length=120)
    archetype: Archetype | Literal[''] = ''
    burst_tendency: Literal['single', 'mixed', 'burst'] | None = None
    bubble_length: Literal['short', 'medium', 'long'] | None = None
    emoji_frequency: Literal['none', 'rare', 'occasional'] | None = None
    emoji_placement: Literal['ending', 'between_sentences', 'mixed'] | None = None
    punctuation_style: Literal['polished', 'casual', 'sparse', 'unpunctuated'] | None = None
    capitalization_style: Literal['standard', 'mostly_lowercase', 'mixed'] | None = None
    spelling_error_tendency: Literal['none', 'rare', 'occasional'] | None = None
    grammar_style: Literal['standard', 'casual', 'fragments', 'loose'] | None = None
    swearing_level: Literal['none', 'mild', 'occasional'] | None = None
    shorthand_catalog_version: Literal[1, 2, 3] | None = None
    abbreviation_frequency: Literal['none', 'rare', 'occasional'] | None = None
    slang_frequency: Literal['none', 'rare', 'occasional'] | None = None
    preferred_expression_families: list[Literal['uncertainty', 'candor', 'coordination', 'agreement', 'reaction', 'humor']] = Field(default_factory=list, max_length=3)
    preferred_short_forms: list[str] = Field(default_factory=list, max_length=5)
    emoji_palette: list[str] = Field(default_factory=list, max_length=3)
    emotional_expressiveness: Literal['reserved', 'open', 'steady', 'reflective']
    directness: Literal['indirect', 'balanced', 'direct']
    cadence: Literal['brief', 'measured', 'detailed']
    punctuation: Literal['minimal', 'complete', 'questions', 'fragments']
    vocabulary_register: Literal['casual', 'plain', 'precise', 'gentle']
    emoji_preference: Literal['none', 'rare', 'occasional']
    guidance: str = ''
    guidance_source: str = ''

    @model_validator(mode='after')
    def complete_current_profile(self):
        if self.profile_version in {3, 4} and (not self.archetype or any(
            getattr(self, field) is None for field in list(STYLE_OPTIONS)[:8]
        )):
            raise ValueError('Current persona profiles need an archetype and complete texting signature')
        if self.profile_version == 4 and (self.shorthand_catalog_version not in {1, 2, SHORTHAND_CATALOG_VERSION}
                                           or self.abbreviation_frequency is None or self.slang_frequency is None):
            raise ValueError('Version-4 persona profiles need a complete shorthand signature')
        if len(set(self.preferred_expression_families)) != len(self.preferred_expression_families):
            raise ValueError('Preferred expression families cannot repeat')
        if len(set(self.preferred_short_forms)) != len(self.preferred_short_forms):
            raise ValueError('Preferred short forms cannot repeat')
        if any(value not in SHORTHAND_CATALOG for value in self.preferred_short_forms):
            raise ValueError('Preferred short forms must be catalog entries')
        if len(set(self.emoji_palette)) != len(self.emoji_palette):
            raise ValueError('Emoji palette cannot repeat')
        if any(value not in {emoji for palette in EMOJI_PALETTES.values() for emoji in palette}
               for value in self.emoji_palette):
            raise ValueError('Emoji palette must use reviewed emoji')
        return self


def _role(category, index):
    if category == 'messaging':
        return 'sender' if index == 1 else f'responder_{index - 1}'
    return 'author' if index == 1 else f'speaker_{index}'


def _overrides(identities, category, speaker_styles):
    return _resolve_overrides(identities, category, speaker_styles, {})


def _resolve_overrides(identities, category, speaker_styles, speaker_profiles):
    targets = {}
    for source, values in (('style', speaker_styles), ('profile', speaker_profiles)):
        for key, value in values.items():
            matches = [person['identity_id'] for index, person in enumerate(identities, 1)
                       if key in {person['identity_id'], _role(category, index), f'speaker_{index}'}]
            if len(matches) != 1:
                raise ValueError(f'Speaker {source} reference does not match one supplied identity: {key}')
            identity_id = matches[0]
            if identity_id in targets:
                raise ValueError(f'Conflicting speaker style/profile references for {identity_id}')
            targets[identity_id] = dict(source=key, guidance=value.strip() if source == 'style' else '',
                                        profile=value if source == 'profile' else None)
    return targets


def _choice(basis, identity_id, nonce, field, options):
    digest = hashlib.sha256(f'{basis}:{identity_id}:{nonce}:{field}'.encode()).digest()
    return options[int.from_bytes(digest[:8], 'big') % len(options)]


def _weighted_choice(basis, identity_id, nonce, field, weights):
    digest = hashlib.sha256(f'{basis}:{identity_id}:{nonce}:{field}'.encode()).digest()
    position = int.from_bytes(digest[:8], 'big') % sum(weights.values())
    for option, weight in weights.items():
        if position < weight:
            return option
        position -= weight
    raise ValueError('Invalid shorthand weights')


def _shorthand_defaults(basis, identity_id, nonce, profile):
    archetype = profile['archetype']
    abbreviation = dict(none=3, rare=4, occasional=3)
    slang = dict(none=4, rare=4, occasional=2)
    if archetype in {'corporate', 'strict', 'methodical'}:
        abbreviation['none'] += 3
        slang['none'] += 5
    if archetype in {'relaxed', 'conversational', 'expressive', 'candid'}:
        abbreviation['occasional'] += 3
        slang['occasional'] += 3
    if profile['vocabulary_register'] == 'precise':
        slang['none'] += 2
    if profile['vocabulary_register'] == 'casual':
        slang['occasional'] += 2
    if profile['punctuation_style'] == 'sparse' or profile['capitalization_style'] == 'mostly_lowercase':
        abbreviation['occasional'] += 1
    frequencies = dict(abbreviation_frequency=_weighted_choice(basis, identity_id, nonce, 'abbreviation', abbreviation),
                       slang_frequency=_weighted_choice(basis, identity_id, nonce, 'slang', slang))
    weights = {family: 2 for family in EXPRESSION_FAMILIES}
    for favored, family in (('candid', 'candor'), ('guarded', 'uncertainty'),
                            ('practical', 'coordination'), ('corporate', 'coordination'),
                            ('relaxed', 'humor'), ('relaxed', 'reaction'),
                            ('conversational', 'agreement'), ('conversational', 'reaction'),
                            ('expressive', 'reaction'),
                            ('skeptical', 'uncertainty'), ('gentle', 'agreement')):
        if archetype == favored:
            weights[family] += 4
    if profile['directness'] == 'direct':
        weights['coordination'] += 1
    if profile['emotional_expressiveness'] == 'reserved':
        weights['uncertainty'] += 1
    if frequencies['abbreviation_frequency'] == frequencies['slang_frequency'] == 'none':
        families = []
    else:
        count = 1 + int(_choice(basis, identity_id, nonce, 'family_count', (0, 1, 1, 2)))
        families = []
        for index in range(min(count, 3)):
            remaining = {family: weight for family, weight in weights.items() if family not in families}
            families.append(_weighted_choice(basis, identity_id, nonce, f'family_{index}', remaining))
    return dict(**frequencies, preferred_expression_families=families, preferred_short_forms=[])


def _candidate(basis, identity_id, archetype, nonce):
    profile = {field: _choice(basis, identity_id, nonce, field, options)
               for field, options in STYLE_OPTIONS.items()}
    profile.update(ARCHETYPE_HINTS.get(archetype, {}))
    emoji_weights = {'none': 3, 'rare': 3, 'occasional': 2}
    if archetype in {'corporate', 'strict', 'methodical', 'analytical', 'reserved'}:
        emoji_weights['none'] += 6
    if archetype in {'warm', 'gentle', 'reassuring', 'expressive', 'conversational', 'relaxed'}:
        emoji_weights['occasional'] += 6
    if profile['emotional_expressiveness'] == 'open':
        emoji_weights['occasional'] += 2
    profile['emoji_frequency'] = _weighted_choice(basis, identity_id, nonce, 'emoji_frequency', emoji_weights)
    punctuation_weights = {'polished': 3, 'casual': 4, 'sparse': 3, 'unpunctuated': 1}
    grammar_weights = {'standard': 5, 'casual': 3, 'fragments': 2, 'loose': 1}
    if archetype in {'corporate', 'strict', 'analytical', 'methodical', 'reserved'}:
        punctuation_weights['polished'] += 7
        grammar_weights['standard'] += 7
    if archetype in {'relaxed', 'conversational', 'expressive', 'candid'}:
        punctuation_weights['unpunctuated'] += 5
        punctuation_weights['sparse'] += 2
        grammar_weights['loose'] += 4
        grammar_weights['fragments'] += 2
    if profile['vocabulary_register'] == 'casual':
        punctuation_weights['unpunctuated'] += 2
        grammar_weights['loose'] += 2
    if profile['bubble_length'] == 'short':
        punctuation_weights['unpunctuated'] += 2
        grammar_weights['loose'] += 1
    if profile['directness'] == 'direct':
        punctuation_weights['sparse'] += 1
    profile['punctuation_style'] = _weighted_choice(basis, identity_id, nonce, 'punctuation_style', punctuation_weights)
    profile['grammar_style'] = _weighted_choice(basis, identity_id, nonce, 'grammar_style', grammar_weights)
    if profile['burst_tendency'] == 'burst' and profile['bubble_length'] == 'long':
        profile['bubble_length'] = 'short'
    return profile


def _emoji_palette(basis, identity_id, profile):
    if profile['emoji_frequency'] == 'none':
        return []
    options = list(EMOJI_PALETTES.get(profile['archetype'], ('🙂', '👍', '💛', '✨')))
    palette = []
    for index in range(2 if profile['emoji_frequency'] == 'rare' else 3):
        chosen = _choice(basis, identity_id, index, 'emoji_palette', options)
        palette.append(chosen)
        options.remove(chosen)
    return palette


def _emoji_placement(basis, identity_id, profile):
    if profile['emoji_frequency'] == 'none':
        return None
    weights = {'ending': 4, 'between_sentences': 2, 'mixed': 3}
    if profile['archetype'] in {'corporate', 'strict', 'methodical', 'analytical', 'reserved'}:
        weights['ending'] += 6
    if profile['archetype'] in {'expressive', 'conversational', 'relaxed', 'warm', 'gentle'}:
        weights['between_sentences'] += 6
        weights['mixed'] += 2
    if profile['bubble_length'] == 'long':
        weights['between_sentences'] += 3
    if profile['punctuation_style'] == 'unpunctuated':
        weights['between_sentences'] += 2
    if profile['emoji_frequency'] == 'rare':
        weights['ending'] += 2
    else:
        weights['mixed'] += 2
    return _weighted_choice(basis, identity_id, 0, 'emoji_placement', weights)


def _sync_legacy(profile):
    profile['cadence'] = {'short': 'brief', 'medium': 'measured', 'long': 'detailed'}[profile['bubble_length']]
    profile['punctuation'] = {'polished': 'complete', 'casual': 'minimal', 'sparse': 'fragments', 'unpunctuated': 'minimal'}[profile['punctuation_style']]
    profile['emoji_preference'] = profile['emoji_frequency']


def _guided_archetype(guidance):
    lowered = guidance.lower()
    archetypes = [(lowered.index(match.group()), archetype) for archetype in ARCHETYPE_DESCRIPTIONS
                  if (match := re.search(r'\b' + archetype + r'\b', lowered))]
    return min(archetypes)[1] if archetypes else None


def _apply_guidance(profile, guidance):
    lowered = guidance.lower()
    guided_archetype = _guided_archetype(guidance)
    if guided_archetype:
        profile['archetype'] = guided_archetype
        profile['personality'] = ARCHETYPE_DESCRIPTIONS[profile['archetype']]
        profile.update(ARCHETYPE_HINTS.get(profile['archetype'], {}))
    if re.search(r'\b(?:short bursts?|burst texting|texts? in bursts?|back.to.back messages?)\b', lowered):
        profile['burst_tendency'] = 'burst'
        profile['bubble_length'] = 'short'
    if re.search(r'\b(?:long[ -]form|long messages?|long texts?|paragraphs?)\b', lowered):
        profile['burst_tendency'] = 'single'
        profile['bubble_length'] = 'long'
    if re.search(r'\b(?:terse|brief|short)\b', lowered):
        profile['bubble_length'] = 'short'
    if re.search(r'\b(?:fragmented|fragments)\b', lowered):
        profile['grammar_style'] = 'fragments'
        profile['punctuation_style'] = 'sparse'
    if re.search(r'\b(?:direct|practical)\b', lowered):
        profile['directness'] = 'direct'
    if re.search(r'\b(?:warm|gentle)\b', lowered):
        profile['emotional_expressiveness'] = 'open'
        profile['vocabulary_register'] = 'gentle'
    if re.search(r'\b(?:poor|sparse|minimal) punctuation\b', lowered):
        profile['punctuation_style'] = 'sparse'
    if re.search(r'\b(?:no punctuation|without punctuation|ignores? punctuation|(?:doesn.t|does not) use punctuation)\b', lowered):
        profile['punctuation_style'] = 'unpunctuated'
    if re.search(r'\b(?:proper|full|polished) punctuation\b', lowered):
        profile['punctuation_style'] = 'polished'
    if re.search(r'\b(?:lowercase|lower case)\b', lowered):
        profile['capitalization_style'] = 'mostly_lowercase'
    if re.search(r'\b(?:mixed caps|mixed capitalization)\b', lowered):
        profile['capitalization_style'] = 'mixed'
    if re.search(r'\b(?:no|without|avoid)\s+(?:typos?|spelling (?:errors?|mistakes?))\b', lowered):
        profile['spelling_error_tendency'] = 'none'
    elif re.search(r'\b(?:rare)\s+(?:typos?|spelling (?:errors?|mistakes?))\b', lowered):
        profile['spelling_error_tendency'] = 'rare'
    elif re.search(r'\b(?:typos?|spelling (?:errors?|mistakes?))\b', lowered):
        profile['spelling_error_tendency'] = 'occasional'
    if re.search(r'\b(?:loose grammar|poor grammar|grammar issues?|grammar mistakes?|minor grammar errors?)\b', lowered):
        profile['grammar_style'] = 'loose'
    if re.search(r'\bcasual grammar\b', lowered):
        profile['grammar_style'] = 'casual'
    if re.search(r'\b(?:proper|standard|correct) grammar\b', lowered):
        profile['grammar_style'] = 'standard'
    if re.search(r'\b(?:no|without|avoid)\s+emojis?\b', lowered):
        profile['emoji_frequency'] = 'none'
    elif re.search(r'\brare emojis?\b', lowered):
        profile['emoji_frequency'] = 'rare'
    elif re.search(r'\b(?:occasional|some)\s+emojis?\b', lowered):
        profile['emoji_frequency'] = 'occasional'
    if re.search(r'\bemojis?\s+(?:between\s+(?:sentences|thoughts)|mid[ -]message|in\s+the\s+middle|inline)\b|\b(?:inline|mid[ -]message|between\s+(?:sentences|thoughts))\s+emojis?\b', lowered):
        profile['emoji_placement'] = 'between_sentences'
    elif re.search(r'\bemojis?\s+(?:at|on)\s+the\s+end\b|\bend[ -]only\s+emojis?\b', lowered):
        profile['emoji_placement'] = 'ending'
    elif re.search(r'\b(?:varied|mixed)\s+emoji\s+placement\b', lowered):
        profile['emoji_placement'] = 'mixed'
    if re.search(r'\b(?:no|without|avoid)\s+(?:swearing|profanity|swear words?)\b', lowered):
        profile['swearing_level'] = 'none'
    elif re.search(r'\bmild\s+(?:swearing|profanity)\b', lowered):
        profile['swearing_level'] = 'mild'
    elif re.search(r'\b(?:occasional|some)\s+(?:swearing|profanity)\b|\bswears? sometimes\b', lowered):
        profile['swearing_level'] = 'occasional'
    if re.search(r'\b(?:no|without|avoid)\s+(?:all\s+)?(?:shorthand|shortened (?:words|phrases|forms))\b', lowered):
        profile['abbreviation_frequency'] = 'none'
        profile['slang_frequency'] = 'none'
        profile['preferred_short_forms'] = []
    else:
        for kind, noun in (('abbreviation', r'abbreviations?'), ('slang', r'slang')):
            field = kind + '_frequency'
            if re.search(r'\b(?:no|without|avoid)\s+' + noun + r'\b', lowered):
                profile[field] = 'none'
            elif re.search(r'\brare\s+' + noun + r'\b', lowered):
                profile[field] = 'rare'
            elif re.search(r'\b(?:occasional|some)\s+' + noun + r'\b', lowered):
                profile[field] = 'occasional'
        forms = [form for form in SHORTHAND_CATALOG
                 if re.search(r'(?<!\w)' + re.escape(form) + r'(?!\w)', lowered)
                 and not re.search(r'\b(?:no|avoid|without)\s+' + re.escape(form) + r'\b', lowered)]
        if forms:
            profile['preferred_short_forms'] = list(dict.fromkeys(profile.get('preferred_short_forms', []) + forms))[:5]
            for form in forms:
                field = SHORTHAND_CATALOG[form]['kind'] + '_frequency'
                if field not in profile:
                    profile[field] = 'occasional' if re.search(r'\b(?:sometimes|occasionally|often)\b', lowered) else 'rare'


def assign_personas(identities, request, seed, job_id):
    if not identities:
        raise ValueError('Persona assignment needs at least one identity')
    overrides = _resolve_overrides(identities, request.category, request.speaker_styles,
                                   request.speaker_profiles)
    basis = f'{seed}:{request.identity_group or job_id}:{request.language}'
    ordered = sorted(ARCHETYPE_DESCRIPTIONS,
                     key=lambda archetype: hashlib.sha256(f'{basis}:{archetype}'.encode()).digest())
    global_words = request.voice_guidance
    if not request.speaker_profiles and not request.speaker_styles:
        global_words += ' ' + request.prompt
    no_emojis = bool(re.search(r'\b(?:no|without|avoid)\s+emojis?\b', global_words, re.I))
    no_swearing = bool(re.search(r'\b(?:no|without|avoid)\s+(?:swearing|profanity|swear words?)\b', global_words, re.I))
    no_shorthand = bool(re.search(r'\b(?:no|without|avoid)\s+(?:all\s+)?(?:shorthand|shortened (?:words|phrases|forms))\b', global_words, re.I))
    no_abbreviations = no_shorthand or bool(re.search(r'\b(?:no|without|avoid)\s+abbreviations?\b', global_words, re.I))
    no_slang = no_shorthand or bool(re.search(r'\b(?:no|without|avoid)\s+slang\b', global_words, re.I))
    english = request.language.lower().split('-')[0] == 'en'
    if not english and any(value.preferred_short_forms or value.abbreviation_frequency not in {None, 'none'}
                           or value.slang_frequency not in {None, 'none'} for value in request.speaker_profiles.values()):
        raise ValueError('Shorthand controls currently require an English-language request')
    profiles = {}
    for index, person in enumerate(identities, 1):
        identity_id = person['identity_id']
        archetype = ordered[(index - 1) % len(ordered)]
        override = overrides.get(identity_id, {})
        guidance = override.get('guidance', '')
        source = override.get('source', '')
        archetype = (_guided_archetype(request.voice_guidance) or archetype)
        archetype = (_guided_archetype(guidance) or archetype)
        if override.get('profile') is not None and override['profile'].archetype:
            archetype = override['profile'].archetype
        best = None
        best_score = -1
        for nonce in range(16):
            candidate = _candidate(basis, identity_id, archetype, nonce)
            score = min((sum(candidate[field] != previous[field] for field in STYLE_OPTIONS)
                         for previous in profiles.values()), default=len(STYLE_OPTIONS))
            if score > best_score:
                best, best_score = candidate, score
        profile = dict(best, profile_version=4, shorthand_catalog_version=SHORTHAND_CATALOG_VERSION,
                       preset_id='', archetype=archetype,
                       personality=ARCHETYPE_DESCRIPTIONS[archetype])
        _apply_guidance(profile, request.voice_guidance)
        _apply_guidance(profile, guidance)
        if override.get('profile') is not None:
            values = override['profile'].model_dump(exclude_none=True)
            if 'archetype' in values:
                profile['personality'] = ARCHETYPE_DESCRIPTIONS[values['archetype']]
                profile.update(ARCHETYPE_HINTS.get(values['archetype'], {}))
            profile.update(values)
        defaults = _shorthand_defaults(basis, identity_id, index, profile) if english else dict(
            abbreviation_frequency='none', slang_frequency='none',
            preferred_expression_families=[], preferred_short_forms=[])
        for field, value in defaults.items():
            profile.setdefault(field, value)
        if override.get('profile') is not None and override['profile'].preferred_short_forms:
            for form in override['profile'].preferred_short_forms:
                field = SHORTHAND_CATALOG[form]['kind'] + '_frequency'
                if getattr(override['profile'], field) is None and profile[field] == 'none':
                    profile[field] = 'rare'
        speaker_no_emojis = bool(re.search(r'\b(?:no|without|avoid)\s+emojis?\b', guidance, re.I))
        explicit_no_emojis = (override.get('profile') is not None and
                              override['profile'].emoji_frequency == 'none')
        if profile.get('emoji_placement') and profile['emoji_frequency'] == 'none' and not (
                no_emojis or speaker_no_emojis or explicit_no_emojis):
            profile['emoji_frequency'] = 'rare'
        if no_emojis:
            profile['emoji_frequency'] = 'none'
        if no_swearing:
            profile['swearing_level'] = 'none'
        if no_abbreviations:
            profile['abbreviation_frequency'] = 'none'
        if no_slang:
            profile['slang_frequency'] = 'none'
        profile['preferred_short_forms'] = [form for form in profile['preferred_short_forms']
                                            if profile[SHORTHAND_CATALOG[form]['kind'] + '_frequency'] != 'none']
        if profile['swearing_level'] == 'none':
            profile['preferred_short_forms'] = [form for form in profile['preferred_short_forms'] if form != 'lmao']
        if not english:
            profile.update(abbreviation_frequency='none', slang_frequency='none',
                           preferred_expression_families=[], preferred_short_forms=[])
        profile['emoji_placement'] = (profile.get('emoji_placement') or _emoji_placement(basis, identity_id, profile)
                                      if profile['emoji_frequency'] != 'none' else None)
        profile['emoji_palette'] = _emoji_palette(basis, identity_id, profile)
        if profile['burst_tendency'] == 'burst' and profile['bubble_length'] == 'long':
            raise ValueError(f'Burst texting and long bubbles conflict for {identity_id}')
        _sync_legacy(profile)
        profiles[identity_id] = PersonaProfile(identity_id=identity_id, role=_role(request.category, index),
                                               guidance=guidance, guidance_source=source,
                                               **profile).model_dump()
    selection = dict(seed=seed, identity_group=request.identity_group, catalog_version=4,
                     shorthand_catalog_version=SHORTHAND_CATALOG_VERSION,
                     global_guidance=request.voice_guidance,
                     speaker_styles=dict(request.speaker_styles),
                     speaker_profiles={key: value.model_dump(exclude_none=True)
                                       for key, value in request.speaker_profiles.items()},
                     no_emojis=no_emojis, no_swearing=no_swearing,
                     no_abbreviations=no_abbreviations, no_slang=no_slang)
    return profiles, selection


def personas_enabled(request):
    conversational = {'messaging', 'social_media', 'video_platform', 'customer_service',
                      'forum', 'blog', 'email', 'creative', 'webpage'}
    multi_author = request.participants and request.participants.maximum > 1
    return bool(request.voice_guidance or request.speaker_styles or request.category == 'messaging'
                or request.speaker_profiles or (request.category in conversational and multi_author))


def is_one_sided(request):
    if request.category!='messaging' or request.platform=='ai_chatbot':
        return False
    if request.platform=='linkedin' and request.message_count and request.message_count.maximum==1:
        return True
    return bool(re.search(
        r'\b(?:one[ -]sided|unanswered\s+(?!(?:questions?|issues?|problems?)\b)(?:[a-z][a-z-]*\s+){0,2}(?:thread|chat|conversation|(?:text )?exchange|messages?)|no (?:recipient )?replies|without (?:recipient )?replies)\b',
        ' '.join((request.prompt,request.scenario)),re.I))


def plan_turns(request, identities, personas, story_index=1, seed=0, job_id='', selected_count=None):
    if request.category=='messaging' and request.platform=='ai_chatbot':
        ai_roles(request,identities)
    chat_like = request.category in {'messaging', 'customer_service'} or (
        request.category == 'video_platform' and request.artifact_type == 'livestream_chat')
    if not chat_like or not identities:
        return {}
    if not request.message_count:
        return dict(bubble_count=None, turns=[], story_index=story_index, required_bursts=[])
    target = request.message_count.maximum
    one_sided = is_one_sided(request)
    if request.category == 'messaging':
        target = select_message_count(request, story_index, seed, job_id, one_sided=one_sided, selected_count=selected_count)
    if request.category=='messaging' and request.platform=='ai_chatbot':
        return ai_turn_plan(request,identities,target,story_index)
    speakers = identities[:1] if one_sided else identities[:min(len(identities), target)]
    shift = (story_index - 1) % len(speakers)
    speakers = speakers[shift:] + speakers[:shift]
    turns = [dict(identity_id=person['identity_id'], bubble_count=1) for person in speakers]
    remaining = target - len(turns)
    for tendency in ('burst', 'mixed'):
        for turn in turns:
            if remaining == 0:
                break
            profile = personas.get(turn['identity_id'], {})
            if profile.get('burst_tendency') != tendency:
                continue
            allowed = min(3 - turn['bubble_count'], remaining)
            if tendency == 'mixed':
                allowed = min(allowed, 1)
            turn['bubble_count'] += allowed
            remaining -= allowed
    cursor = 0
    while remaining:
        turns.append(dict(identity_id=speakers[cursor % len(speakers)]['identity_id'], bubble_count=1))
        cursor += 1
        remaining -= 1
    length_weights = {'short': .65, 'medium': 1.0, 'long': 1.6}
    weights = [length_weights.get(personas.get(turn['identity_id'], {}).get('bubble_length'), 1.0)
               for turn in turns for _ in range(turn['bubble_count'])]
    weight_total = sum(weights)
    cursor = 0
    for turn in turns:
        turn['bubble_word_targets'] = [max(2, round(request.target_words * weights[cursor + index] / weight_total))
                                       for index in range(turn['bubble_count'])]
        cursor += turn['bubble_count']
    global_burst = bool(re.search(r'\b(?:short bursts?|burst texting|texts? in bursts?)\b',
                                  request.voice_guidance, re.I))
    required = []
    for turn in turns:
        identity_id = turn['identity_id']
        if turn['bubble_count'] < 2 or identity_id in required:
            continue
        profile = personas.get(identity_id, {})
        source = profile.get('guidance_source', '')
        typed = request.speaker_profiles.get(source)
        text = request.speaker_styles.get(source, '')
        explicit = global_burst or (typed is not None and typed.burst_tendency == 'burst') or bool(
            re.search(r'\b(?:short bursts?|burst texting|texts? in bursts?)\b', text, re.I))
        if explicit:
            required.append(identity_id)
    return dict(bubble_count=target, turns=turns, story_index=story_index,
                required_bursts=required)


def contains_emoji(value):
    return bool(re.search(r'[\U0001F300-\U0001FAFF\u2600-\u27BF]', value))


def contains_profanity(value):
    return bool(re.search(r'\b(?:damn|hell|crap|shit|fuck(?:ing|ed|s)?|asshole|bastard|piss(?:ed|ing)?|lmao)\b', value, re.I))


def voice_findings(content, identities, personas, turn_plan=None, request=None):
    aliases = {value: person['identity_id'] for person in identities
               for value in (person['identity_id'], person['name'], person['username'])}
    messages = []
    findings = []
    for message in content.messages:
        identity_id = aliases.get(message.sender)
        if identity_id not in personas:
            continue
        messages.append((identity_id, message.text))
        if personas[identity_id]['emoji_preference'] == 'none' and contains_emoji(message.text):
            findings.append(dict(criterion='persona_voice',
                                 evidence=f'{identity_id} used an emoji in: {message.text[:90]}',
                                 fix=f'Remove the emoji from {identity_id} messages'))
        if personas[identity_id].get('swearing_level') == 'none' and contains_profanity(message.text):
            findings.append(dict(criterion='persona_voice',
                                 evidence=f'{identity_id} used profanity in: {message.text[:90]}',
                                 fix=f'Remove profanity from {identity_id} messages'))
    counts = {}
    examples = {}
    for index, (first_id, first_text) in enumerate(messages):
        first = ' '.join(first_text.lower().split())
        if len(first) < 20:
            continue
        for second_id, second_text in messages[index + 1:]:
            if first_id == second_id:
                continue
            second = ' '.join(second_text.lower().split())
            if len(second) < 20 or SequenceMatcher(None, first, second).ratio() < .88:
                continue
            pair = tuple(sorted((first_id, second_id)))
            counts[pair] = counts.get(pair, 0) + 1
            examples.setdefault(pair, (first_text[:90], second_text[:90]))
    for pair, count in counts.items():
        if count >= 2:
            first, second = examples[pair]
            findings.append(dict(criterion='persona_voice',
                                 evidence=f'{pair[0]} and {pair[1]} use repeated near-identical messages: {first} / {second}',
                                 fix=f'Give {pair[0]} and {pair[1]} distinct responses that follow their saved personas'))
    by_speaker = {}
    for identity_id, value in messages:
        by_speaker.setdefault(identity_id, []).append(value)
    name_tokens = {part.lower() for person in identities for part in person['name'].split()}
    for identity_id, samples in by_speaker.items():
        profile = personas[identity_id]
        if profile.get('profile_version') not in {3, 4}:
            continue
        typo = next((value for value in samples if re.search(
            r'\b(?:teh|adn|recieve|definately|becuase|tommorow|immediatly)\b', value, re.I)), None)
        if profile['spelling_error_tendency'] == 'none' and typo:
            findings.append(dict(criterion='persona_voice',
                                 evidence=f'{identity_id} has an obvious spelling error under a none setting: {typo[:90]}',
                                 fix=f'Use standard spelling for {identity_id}'))
        if len(samples) < 3:
            continue
        if profile['punctuation_style'] == 'sparse' and all(value.strip().endswith('.') for value in samples):
            findings.append(dict(criterion='persona_voice',
                                 evidence=f'{identity_id} ends every available message with a full stop: {samples[0][:90]} / {samples[1][:90]}',
                                 fix=f'Let {identity_id} omit some terminal punctuation while keeping the meaning clear'))
        if profile['punctuation_style'] == 'unpunctuated':
            marked = [value for value in samples if re.search(r'[.!?。！？]\s*$', value)]
            if len(marked) >= 2 and len(marked) * 3 >= len(samples) * 2:
                findings.append(dict(criterion='persona_voice',
                                     evidence=f'{identity_id} repeatedly ends messages with sentence punctuation despite an unpunctuated style: {marked[0][:90]} / {marked[1][:90]}',
                                     fix=f'Let {identity_id} omit ordinary sentence punctuation in most casual bubbles while preserving exact quotations, links, numbers and clarity'))
        if profile['capitalization_style'] == 'mostly_lowercase':
            starters = [match.group() for value in samples
                        if (match := re.search(r'[A-Za-z]+', value)) and match.group().lower() not in name_tokens]
            if len(starters) >= 3 and all(word[0].isupper() for word in starters):
                findings.append(dict(criterion='persona_voice',
                                     evidence=f'{identity_id} starts every available message with a capital: {samples[0][:90]} / {samples[1][:90]}',
                                     fix=f'Use mostly lowercase sentence starts for {identity_id} without changing names'))
    planned_bursts = set((turn_plan or {}).get('required_bursts', []))
    for identity_id in planned_bursts:
        if not any(messages[index][0] == messages[index + 1][0] == identity_id
                   for index in range(len(messages) - 1)):
            findings.append(dict(criterion='persona_rhythm',
                                 evidence=f'{identity_id} has no consecutive bubbles despite the saved turn plan',
                                 fix=f'Give {identity_id} two related consecutive short bubbles within the requested count'))
    sensitive = serious_context(request.prompt, request.scenario, request.topic) if request else False
    findings.extend(shorthand_findings(messages, personas, sensitive))
    return findings
