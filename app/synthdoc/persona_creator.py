import hashlib
import json
import secrets
import sys
import uuid
from pathlib import Path
from typing import get_args

from langgraph.graph import END, START, StateGraph
from pydantic import Field

from .contracts import Contract, Request, SpeakerProfileOverride
from .personas import PersonaProfile, assign_personas
from .storage import Store, now


CHOICES = {
    key: list(get_args(get_args(field.annotation)[0]))
    for key, field in SpeakerProfileOverride.model_fields.items()
    if key not in {'preferred_expression_families', 'preferred_short_forms'}
}


class DescriptionProfile(Contract):
    traits: SpeakerProfileOverride


class PersonaSamples(Contract):
    messages: list[str] = Field(min_length=2, max_length=4)


class PersonaCreatorAgent:
    def __init__(self, settings, backend=None):
        self.settings = settings
        if backend is None:
            settings.require_codex_only()
            from .codex_backend import CodexBackend

            backend = CodexBackend()
        self.backend = backend
        self.spent = 0
        graph = StateGraph(dict)
        graph.add_node('profile', self._profile)
        graph.add_node('preview', self._preview)
        graph.add_edge(START, 'profile')
        graph.add_edge('profile', 'preview')
        graph.add_edge('preview', END)
        self.graph = graph.compile()

    def _call(self, schema, instruction, payload):
        policy = self.settings.profiles['balanced' if 'balanced' in self.settings.profiles else next(iter(self.settings.profiles))].planner.normal
        spec = self.settings.models[policy.model]
        body = json.dumps(payload, ensure_ascii=False)
        if len(body) > self.settings.limits.context_chars // 2:
            raise ValueError('Persona input exceeds the configured context limit')
        output = min(spec.output_tokens, 2048)
        allowance = len((instruction + body + json.dumps(schema.model_json_schema())).encode()) + output + 512
        if allowance > spec.context_tokens or self.spent + allowance > self.settings.limits.token_budget:
            raise ValueError('Persona creation exceeds the configured token budget')
        self.spent += allowance
        try:
            response = self.backend.invoke(spec, policy.effort, schema,
                                           [{'role': 'system', 'content': instruction}, {'role': 'user', 'content': body}], output)
        except Exception as error:
            raise ValueError('Persona model call failed: ' + str(error)) from error
        if response.error:
            raise ValueError('Persona creation failed: ' + str(response.error))
        return schema.model_validate(response.data)

    def _profile(self, state):
        mode = state['mode']
        if mode not in {'randomized', 'custom', 'describe'}:
            raise ValueError('Unknown persona creation mode')
        name = state['name'].strip()
        if not name or len(name) > 80 or any(ord(c) < 32 for c in name):
            raise ValueError('Use a nonempty invented name of at most 80 characters')
        traits = {}
        description = state.get('description', '').strip()
        if mode == 'describe' and not description:
            raise ValueError('Describe the persona before generating a profile')
        if description:
            interpreted = self._call(DescriptionProfile,
                'Interpret the user description as a fictional texting persona. Return only stated or clearly implied supported traits. '
                'Do not invent biographical facts. Preserve negations and explicit frequency preferences.', {'description': description})
            traits.update(interpreted.traits.model_dump(exclude_none=True))
        if mode == 'randomized':
            traits.update({key: secrets.choice(values) for key, values in CHOICES.items()})
            if traits['burst_tendency'] == 'burst' and traits['bubble_length'] == 'long':
                traits['bubble_length'] = secrets.choice(['short', 'medium'])
        traits.update(state.get('traits', {}))
        if traits:
            traits = SpeakerProfileOverride.model_validate(traits).model_dump(exclude_none=True)
        request = Request(prompt='Create an invented texting persona', category='messaging',
                          speaker_profiles={'sender': traits} if traits else {})
        profiles, selection = assign_personas([{'identity_id': 'PERSON_000001'}], request, secrets.randbits(32), uuid.uuid4().hex)
        profile = profiles['PERSON_000001']
        return dict(state, name=name, profile=profile, selection=selection)

    def _preview(self, state):
        samples = self._call(PersonaSamples,
            'Write two to four short fictional everyday text messages illustrating the supplied persona. '
            'Follow its texting traits; profile fields override conflicting description text. Use invented details only. Do not give medical or harmful instructions. '
            'Return messages only, no labels or commentary.', {'profile': state['profile'], 'description': state.get('description', '')})
        return dict(state, samples=samples.messages)

    def draft(self, name, mode='randomized', description='', traits=None):
        return self.graph.invoke(dict(name=name, mode=mode, description=description, traits=traits or {}))


def library(settings):
    store = Store(Path(settings.data_dir) / 'system.sqlite')
    try:
        return [json.loads(row['data']) for row in store.db.execute(
            "SELECT data FROM personas WHERE json_extract(data, '$.kind') = 'library' ORDER BY rowid")]
    finally:
        store.close()


def save_batch(settings, drafts):
    if not drafts or len(drafts) > settings.limits.batch_size:
        raise ValueError('Persona batch is outside the configured batch limit')
    records = []
    for draft in drafts:
        profile = PersonaProfile.model_validate(draft['profile']).model_dump()
        payload = dict(name=draft['name'], profile=profile, samples=PersonaSamples(messages=draft['samples']).messages)
        records.append(dict(payload, kind='library', synthetic=True, decision='saved_by_user',
                            profile_hash=hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
                            source=dict(mode=draft['mode'], description=draft.get('description', ''), selection=draft.get('selection', {}))))
    store = Store(Path(settings.data_dir) / 'system.sqlite')
    try:
        with store.transaction():
            for record in records:
                record.update(id=uuid.uuid4().hex, run_id='persona_library', recorded_at=now())
                store.db.execute('INSERT INTO personas VALUES (?,?,?)', (record['id'], record['run_id'], json.dumps(record)))
        return dict(status='saved', personas=records)
    finally:
        store.close()


def apply_saved_personas(settings, request, assignments):
    selected = {item['id']: item for item in library(settings)}
    profiles = dict(request.speaker_profiles)
    seen = set()
    for assignment in assignments:
        role, separator, identifier = assignment.partition('=')
        if not separator or not role or role in seen:
            raise ValueError('Use unique ROLE=PERSONA_ID assignments')
        seen.add(role)
        if identifier not in selected:
            raise ValueError('Unknown saved persona ID: ' + identifier)
        values = {key: value for key, value in selected[identifier]['profile'].items() if key in SpeakerProfileOverride.model_fields}
        if role in profiles:
            values.update(profiles[role].model_dump(exclude_none=True))
        profiles[role] = SpeakerProfileOverride.model_validate(values)
    values = request.model_dump()
    values['speaker_profiles'] = profiles
    return Request.model_validate(values)


def _choice(label, choices, read, write, default=None):
    while True:
        write(label + ': ' + ' / '.join(f'{i + 1}. {value}' for i, value in enumerate(choices)))
        answer = read('> ').strip().lower()
        if not answer and default is not None:
            return default
        if answer in choices:
            return answer
        if answer.isdigit() and 1 <= int(answer) <= len(choices):
            return choices[int(answer) - 1]
        write('Choose one of the listed values.')


def _form(read, write, existing=None):
    values = dict(existing or {})
    for field, choices in CHOICES.items():
        current = values.get(field)
        label = field.replace('_', ' ') + (f' [{current}; Enter to keep]' if current else '')
        values[field] = _choice(label, choices, read, write, current)
    return values


def run_creator(settings, prompt='', count=None, mode=None, backend=None, read=None, write=print):
    if read is None and not sys.stdin.isatty():
        return dict(status='interaction_required', message='Run synthdoc persona-create in an interactive terminal to preview and save personas.', prompt=prompt, count=count)
    read = read or input
    try:
        mode = mode or _choice('Create a persona', ['randomized', 'custom', 'describe'], read, write)
        if count is None:
            answer = read('How many randomized personas? [1]: ').strip() if mode == 'randomized' else '1'
            count = int(answer or '1')
        if type(count) is not int or not 1 <= count <= settings.limits.batch_size:
            raise ValueError(f'Persona count must be between 1 and {settings.limits.batch_size}')
        if count > 1 and mode != 'randomized':
            raise ValueError('Batch creation supports randomized personas')
        agent = PersonaCreatorAgent(settings, backend)
        drafts = []
        for index in range(count):
            name = read('Invented persona name (Enter for an invented identifier): ').strip() if count == 1 else ''
            name = name or 'Persona-' + uuid.uuid4().hex[:10]
            description = ''
            traits = {}
            if mode == 'describe':
                description = read(f'Describe the persona [{prompt}]: ').strip() or prompt
            elif mode == 'custom':
                traits = _form(read, write)
                description = read('Additional personality description (optional): ').strip()
            draft = agent.draft(name, mode, description, traits)
            signature = {key: draft['profile'][key] for key in CHOICES}
            if any(signature == {key: item['profile'][key] for key in CHOICES} for item in drafts):
                raise ValueError('Randomized profiles collided; retry the batch. Nothing was saved.')
            drafts.append(draft)
        while True:
            for index, draft in enumerate(drafts, 1):
                write(json.dumps(dict(number=index, name=draft['name'], traits=draft['profile'], samples=draft['samples']), indent=2))
            action = _choice('Save entire batch / Edit one / Regenerate one / Cancel', ['save', 'edit', 'regenerate', 'cancel'], read, write)
            if action == 'cancel':
                return dict(status='canceled')
            if action == 'save':
                return save_batch(settings, drafts)
            index = 0
            if len(drafts) > 1:
                index = int(_choice('Persona number', [str(i + 1) for i in range(len(drafts))], read, write)) - 1
            previous = drafts[index]
            if action == 'edit':
                name = read(f"Invented name [{previous['name']}]: ").strip() or previous['name']
                traits = _form(read, write, {key: previous['profile'][key] for key in CHOICES})
                description = read('Additional description (optional): ').strip()
                drafts[index] = agent.draft(name, 'custom', description, traits)
            else:
                drafts[index] = agent.draft(previous['name'], previous['mode'], previous.get('description', ''), previous.get('traits', {}))
    except (EOFError, KeyboardInterrupt):
        return dict(status='canceled')
