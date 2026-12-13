import json
import hashlib
import re

from faker import Faker

from .config import Settings
from .contracts import SyntheticIdentity
from .routing import Result


class FixtureBackend:
    name='fixture'

    def invoke(self,spec,effort,schema,messages,output_tokens):
        payload=json.loads(messages[-1]['content'])
        request=payload['request']
        if schema.__name__=='Plan':
            data=dict(brief='Offline plumbing demonstration only',constraints=['Use explicit request fields'],complexity='simple',clarification='')
        elif schema.__name__=='Content':
            name=payload['identity']['name']
            city=payload['identity']['city']
            sentences=[
                f'{name} arrived at the community archive in {city} shortly before the afternoon meeting.',
                'The room contained a notebook, a small desk, and several folders waiting to be sorted.',
                'A volunteer explained that the collection described the surrounding neighborhood and its long-standing residents.',
                'They compared two accounts of the same event and wrote down the details that remained uncertain.',
                'The conversation ended with an agreement to revisit the records together the following morning.',
                'The curator placed the notes beside the map and closed the reading room for the evening.'
            ]
            words=' '.join(sentences).split()
            while len(words)<request['target_words']:
                words.extend('Another folder contained correspondence about the archive and its reading room.'.split())
            data=dict(title='An Afternoon at the Archive',paragraphs=[' '.join(words[:request['target_words']])],refusal='')
        else:
            data={'criteria':[dict(name=name,passed=True,evidence='Offline fixture assertion; no model quality evaluation',issue='')
                              for name in ('request_compliance','consistency','completeness','repetition')]}
        return Result(data,{'input_tokens':0,'output_tokens':0,'total_tokens':0})


def fixture_settings(data_dir,native_library_dir=None):
    from pathlib import Path

    data=Path(data_dir).resolve()
    models={name:dict(model=f'fixture:{name}',efforts=['low','medium','high'],output_tokens=16000)
            for name in ('planner','writer','reviewer')}
    policies={}
    for stage,alias,effort in [('planner','planner','low'),('generator','writer','low'),('reviewer','reviewer','medium')]:
        policies[stage]=dict(normal=dict(model=alias,effort=effort),escalated=dict(model=alias,effort='high'))
    return Settings(data_dir=str(data),accepted_dir=str(data/'accepted'),native_library_dir=native_library_dir,
                    models=models,profiles={'balanced':policies})


def generate_identity(index, seed=0, locale='en_US', organization_id=None, job_id=None,
                      identity_group='', reuse_identities=False):
    if isinstance(index, bool) or not isinstance(index, int) or index < 1:
        raise ValueError('Identity index must be a positive integer')
    if reuse_identities and not identity_group:
        raise ValueError('Identity reuse requires an identity group')
    if identity_group and not reuse_identities:
        raise ValueError('Identity group requires reuse_identities')
    faker = Faker(locale)
    faker.seed_instance(f'group:{identity_group}:{index}' if reuse_identities else f'{seed}:{index}')
    name = faker.name()
    stem = re.sub(r'[^a-z0-9]+', '.', name.lower()).strip('.') or 'person'
    username = f'{stem}.{index:06d}'
    namespace_key = f'group:{identity_group}' if reuse_identities else f'job:{job_id}' if job_id is not None else ''
    namespace = '' if not namespace_key else f'{int.from_bytes(hashlib.sha256(namespace_key.encode()).digest()[:8], "big"):020d}'
    return SyntheticIdentity(identity_id=f'PERSON_{namespace}{index:06d}', name=name,
                             username=username, email=f'{username}@example.com',
                             organization_id=organization_id)
