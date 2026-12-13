from pathlib import Path

import pytest
import yaml

from helpers import FakeBackend
from synthdoc.config import Settings, load_request
from synthdoc.contracts import Request
from synthdoc.fixtures import generate_identity
from synthdoc.intent_agent import IntentAgent, IntentSlots
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.online_handles import assign_online_handles
from synthdoc.social_presentation import social_presentation
from test_contracts import settings_data


def test_intent_explicit_handles_match_structured_request_and_identity_assignment(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    backend=FakeBackend()
    slots=dict(category='social_media',platform='reddit',target_words=20,
               participants=dict(minimum=2,maximum=2),identity_handles={'author':'u/QuietMoss7','speaker_2':'@paperfern'})
    backend.responses['IntentSlots'].append(slots)
    prompt='Create a Reddit thread with two authors: author u/QuietMoss7 and speaker 2 @paperfern.'
    planned=IntentAgent(settings,backend).plan(prompt)
    path=tmp_path/'explicit.yaml'
    path.write_text(yaml.safe_dump(dict(slots,prompt=prompt)))
    structured=load_request(path)
    interpreted=Request.model_validate(planned['request'])
    assert interpreted.identity_handles==structured.identity_handles=={'author':'quietmoss7','speaker_2':'paperfern'}
    assert interpreted.visual_parameters==structured.visual_parameters
    people=[generate_identity(index,job_id='JOB_PARITY').model_dump() for index in (1,2)]
    assert assign_online_handles(people,interpreted,3,'JOB_PARITY')==assign_online_handles(people,structured,3,'JOB_PARITY')
    assert 'identity_handles' in IntentSlots.model_json_schema()['properties']
    assert backend.calls[0]['schema']=='IntentSlots'


@pytest.mark.parametrize('handles,prompt',[
    ({'author':'mosslight','speaker_2':'MOSSLIGHT'},'Use mosslight and MOSSLIGHT for two authors.'),
    ({'author':'mosslight','speaker_1':'paperfern'},'Author mosslight and speaker 1 paperfern.'),
    ({'sender':'mosslight'},'Use sender mosslight.'),
    ({'author':'unrequested'},'Create a Reddit post without choosing account names.'),
    ({'author':'unsafe<script>'},'Use unsafe<script> as the author handle.'),
])
def test_intent_rejects_conflicting_invalid_or_invented_handles(tmp_path,handles,prompt):
    backend=FakeBackend()
    backend.responses['IntentSlots'].extend([dict(category='social_media',platform='reddit',identity_handles=handles)]*2)
    with pytest.raises(ValueError,match='could not be validated'):
        IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    assert all(call['schema']=='IntentSlots' for call in backend.calls)


@pytest.mark.parametrize('author',['PERSON_999999','Unknown Visitor','@unknownvisitor'])
@pytest.mark.parametrize('location',['post','comment'])
def test_versioned_presenter_rejects_unknown_accounts_but_legacy_keeps_fallback(author,location):
    person=generate_identity(1,job_id='JOB_PRESENTATION').model_dump()
    request=Request(category='social_media',platform='reddit',prompt='Reading plans',output_formats=['png'])
    people=assign_online_handles([person],request,3,'JOB_PRESENTATION')
    raw=dict(title='Reading plans',social={'author':author if location=='post' else person['identity_id']},
             messages=[dict(sender=author if location=='comment' else person['identity_id'],text='The room opens soon.',timestamp='2026-11-25T12:00:00')])
    with pytest.raises(ValueError,match='supplied identity'):
        social_presentation(dict(raw,identities=people),'reddit')
    old=social_presentation(dict(raw,identities=[person]),'reddit')
    assert old['author'] and old['messages'][0]['sender']


@pytest.mark.parametrize('author,location',[
    ('PERSON_999999','post'),('Unknown Visitor','post'),('@unknownvisitor','post'),('PERSON_999999','comment'),
])
def test_real_phone_workflow_quarantines_unknown_authors_before_review_or_render(tmp_path,author,location):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    content=dict(title='Reading plans',paragraphs=['The room opens soon.'],social=dict(author=author if location=='post' else ''))
    if location=='comment':
        content['messages']=[dict(sender=author,text='I will bring notes.',timestamp='2026-11-25T12:00:00')]
    backend.responses['Content'].append(content)
    workflow=ArtifactWorkflow(settings,backend)
    result=workflow.run(Request(request_version=2,category='social_media',platform='reddit',prompt='Reading plans',target_words=4,output_formats=['png']),require_human_review=True)
    assert result['status']=='quarantined'
    assert 'supplied identity' in result['error']
    assert result['artifacts']==[] and not result.get('capture_manifest')
    assert [call['schema'] for call in backend.calls]==['Plan','Content']
    assert not list(Path(settings.data_dir).rglob('*.png'))
    assert not list(Path(settings.accepted_dir).rglob('*.png'))


def test_real_phone_workflow_omitted_author_uses_known_canonical_identity(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    backend.responses['Content'].append(dict(title='Reading plans',paragraphs=['The room opens soon.'],social=dict(author='')))
    result=ArtifactWorkflow(settings,backend).run(Request(request_version=2,category='social_media',platform='reddit',prompt='Reading plans',target_words=4,output_formats=['png']),require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error')
    assert result['content']['social']['handle']==result['identity']['handle']
    assert result['capture_manifest']['manifest']['capture_count']==1
    assert all(Path(item['path']).is_file() for item in result['artifacts'])
