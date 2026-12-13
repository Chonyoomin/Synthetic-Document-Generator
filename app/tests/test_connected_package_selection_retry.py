from pathlib import Path

import pytest

from forum_helpers import ForumBackend,forum_request
from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.engine import Engine
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.package_selection import connected_output_instruction
from test_contracts import settings_data


CASES=[
 ('Create two documents. Do not make them connected.',False),
 ('Create two records, with the literal sentence `Create two connected documents` in their body.',False),
 ('Create two documents about archives, and keep them connected.',True),
 ('Create two documents. Keep them connected.',True),
 ('Create two documents about archives.',False),
 ('Create two documents without profanity, and keep them connected.',True),
 ('Create two documents. Never keep them connected.',False),
 ('Create two connected documents. Do not make them connected.',False),
 ('Create two records. Body: `Create two connected documents`. Keep them connected.',True),
 ('Create two documents about connected records.',False),
 ('Create two records. Body: “Create two connected documents”.',False),
 ('Create two records with the literal sentence ```Create two connected documents``` in their body.',False),
]


@pytest.mark.parametrize('prompt,expected',CASES)
def test_directive_scope_negation_quotes_and_topic_boundaries(prompt,expected):
    assert connected_output_instruction(prompt) is expected


@pytest.mark.parametrize('prompt,expected',CASES[:6])
def test_actual_intent_then_engine_obeys_relationship_scope(tmp_path,prompt,expected):
    settings=Settings.model_validate(dict(settings_data(tmp_path),native_library_dir=str(Path('.runtime/pdf/lib').resolve())))
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='document',quantity=2,package_connected=expected,target_words=80,layout='document'))
    plan=IntentAgent(settings,backend).plan(prompt)
    assert backend.calls[0]['schema']=='IntentSlots'
    assert plan['request']['package_connected'] is expected
    engine=Engine(settings,backend)
    result=engine.execute(engine.submit(Request.model_validate(plan['request'])))
    assert len(result['documents'])==2
    assert all(item['status']=='pending_human_review' for item in result['documents'])
    assert ('package' in result) is expected
    assert engine.store.db.execute('SELECT COUNT(*) FROM packages').fetchone()[0]==int(expected)
    if expected:
        assert result['package']['status']=='pending_human_review'
        assert [item['index'] for item in result['package']['members']]==[1,2]
    assert not list(Path(settings.accepted_dir).rglob('*.pdf'))


@pytest.mark.parametrize('suffix,expected',[
 ('Do not make them connected.',False),
 ('Use the literal sentence `Create two connected documents` in their body.',False),
 ('Keep them connected.',True)])
def test_actual_intent_then_artifact_batch_keeps_membership_scope(tmp_path,suffix,expected):
    settings=Settings.model_validate(settings_data(tmp_path))
    backend=ForumBackend()
    values=forum_request(quantity=2)
    backend.responses['IntentSlots'].append(dict(category='forum',quantity=2,package_connected=expected,
        participants=values['participants'],speaker_profiles=values['speaker_profiles'],target_words=values['target_words'],captured_at=values['captured_at']))
    prompt='Create two forum pages about the reading room. '+suffix
    plan=IntentAgent(settings,backend).plan(prompt)
    assert backend.calls[0]['schema']=='IntentSlots'
    assert plan['request']['package_connected'] is expected
    results=ArtifactWorkflow(settings,backend).run_batch(plan['request'],require_human_review=True)
    assert len(results)==2 and all(item['status']=='pending_human_review' for item in results),[(r['status'],r.get('error')) for r in results]
    assert all(('package' in item) is expected for item in results)
    assert not list(Path(settings.accepted_dir).rglob('*.png'))
