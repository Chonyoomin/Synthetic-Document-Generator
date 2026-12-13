import json

import pytest

from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.engine import Engine
from test_contracts import settings_data
from helpers import FakeBackend, report


@pytest.fixture
def setup_engine(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    backend=FakeBackend()
    return Engine(settings,backend,renderer=False),backend


def test_routes_stages_and_caches_completed_calls_after_restart(setup_engine):
    engine,backend=setup_engine
    run_id=engine.submit(Request(topic='A fictional story',target_words=80))
    result=engine.execute(run_id)
    assert result['documents'][0]['status']=='review_passed'
    assert [c['schema'] for c in backend.calls]==['Plan','Content','QualityReport']
    assert engine.store.run(run_id)['spent']==150
    engine.store.close()
    restarted=Engine(engine.settings,backend,renderer=False)
    restarted.execute(run_id)
    assert len(backend.calls)==3
    assert len(restarted.store.events(run_id,'call_started'))==3


def test_character_voice_guidance_reaches_pdf_generation_and_saved_version(setup_engine):
    engine,backend=setup_engine
    run_id=engine.submit(Request(topic='Invented personal letter',target_words=80,
                                 voice_guidance='No emojis',speaker_styles={'author':'brief and direct'}))

    result=engine.execute(run_id)

    version=result['documents'][0]
    assert version['status']=='review_passed'
    assert len(version['personas'])==1
    profile=next(iter(version['personas'].values()))
    assert profile['role']=='author'
    assert profile['cadence']=='brief'
    assert profile['emoji_preference']=='none'
    generation=next(call for call in backend.calls if call['schema']=='Content')
    assert generation['payload']['personas']==version['personas']


def test_structured_character_profile_reaches_pdf_generation(setup_engine):
    engine,backend=setup_engine
    run_id=engine.submit(Request(topic='Invented personal letter',target_words=80,
                                 speaker_profiles={'author':{'archetype':'corporate',
                                                             'swearing_level':'none'}}))

    result=engine.execute(run_id)

    version=result['documents'][0]
    profile=next(iter(version['personas'].values()))
    assert profile['archetype']=='corporate'
    assert profile['swearing_level']=='none'
    generation=next(call for call in backend.calls if call['schema']=='Content')
    assert generation['payload']['personas']==version['personas']


def test_failure_findings_reach_revision_and_escalate(setup_engine):
    engine,backend=setup_engine
    backend.responses['QualityReport'].append(report(False))
    run_id=engine.submit(Request(topic='story',target_words=80))
    result=engine.execute(run_id)
    assert result['documents'][0]['status']=='review_passed'
    revisions=[c for c in backend.calls if c['schema']=='Content']
    assert len(revisions)==2
    assert revisions[0]['effort']=='low'
    assert revisions[1]['effort']=='medium'
    assert revisions[1]['payload']['issues'][0]['fix'].startswith('Repair')
    assert len(engine.store.events(run_id,'review'))==2


def test_complexity_changes_model_and_effort(setup_engine):
    engine,backend=setup_engine
    run_id=engine.submit(Request(topic='story',prompt='Many constraints. '*180,target_words=80))
    engine.execute(run_id)
    assert all(c['model']=='openai:configured-large' for c in backend.calls)
    assert all(c['effort']=='medium' for c in backend.calls)


def test_budget_exhaustion_cannot_pass_or_make_calls(setup_engine):
    engine,backend=setup_engine
    engine.settings.limits.token_budget=100
    run_id=engine.submit(Request(topic='story',target_words=80))
    result=engine.execute(run_id)
    assert result['documents'][0]['status']=='budget_exhausted'
    assert result['documents'][0]['issues']
    assert backend.calls==[]


def test_review_limit_is_retained_across_runtime_resume(setup_engine):
    engine,backend=setup_engine
    engine.settings.limits.attempts=1
    backend.responses['QualityReport'].append(report(False))
    run_id=engine.submit(Request(topic='story',target_words=80))
    result=engine.execute(run_id)
    assert result['documents'][0]['status']=='failed'
    assert result['documents'][0]['issues'][0]['fix'].startswith('Repair')
    engine.execute(run_id)
    assert len(backend.calls)==3


def test_malformed_model_output_is_bounded_and_recorded(setup_engine):
    engine,backend=setup_engine
    backend.responses['Plan'].extend([{'missing':'brief'},{'missing':'brief'}])
    run_id=engine.submit(Request(topic='story',target_words=80))
    result=engine.execute(run_id)
    assert result['documents'][0]['status']=='failed'
    assert len(backend.calls)==2
    engine.execute(run_id)
    assert len(backend.calls)==2
    assert len(engine.store.events(run_id,'call_failed'))==2


def test_unknown_usage_keeps_full_allowance(setup_engine):
    engine,backend=setup_engine
    backend.usage=None
    run_id=engine.submit(Request(topic='story',target_words=80))
    engine.execute(run_id)
    starts=engine.store.events(run_id,'call_started')
    assert engine.store.run(run_id)['spent']==sum(e['reserved_allowance'] for e in starts)
    assert all(e['usage'] is None for e in engine.store.events(run_id,'call_usage'))


def test_batch_shares_plan_but_tracks_independent_documents(setup_engine):
    engine,backend=setup_engine
    backend.responses['Content'].append(dict(title='Unavailable',paragraphs=[],refusal='Unsupported request'))
    run_id=engine.submit(Request(topic='story',target_words=80,quantity=2))
    result=engine.execute(run_id)
    assert result['run']['status']=='incomplete'
    assert result['run']['counts']=={'failed':1,'review_passed':1}
    assert len([c for c in backend.calls if c['schema']=='Plan'])==1
    assert result['documents'][0]['identity']!=result['documents'][1]['identity']


def test_full_reviewer_content_is_never_silently_truncated(setup_engine):
    engine,backend=setup_engine
    run_id=engine.submit(Request(topic='story',target_words=80))
    engine.execute(run_id)
    review_call=next(c for c in backend.calls if c['schema']=='QualityReport')
    content=engine.store.versions(run_id)[0]['content']
    assert review_call['payload']['content']==content


def test_interrupted_stage_reuses_committed_model_result(setup_engine):
    engine,backend=setup_engine
    run_id=engine.submit(Request(topic='story',target_words=80))
    engine.execute(run_id)
    version=engine.store.versions(run_id)[0]
    engine.store.update_version(version['document_id'],1,phase='generating',status='in_progress')
    engine.execute(run_id)
    assert len(backend.calls)==3


def test_no_effort_parameter_is_recorded_as_not_applicable(setup_engine):
    engine,backend=setup_engine
    for profile in engine.settings.profiles.values():
        profile.planner.normal.effort=None
    run_id=engine.submit(Request(topic='story',target_words=80))
    engine.execute(run_id)
    assert backend.calls[0]['effort'] is None
    assert engine.store.events(run_id,'call_started')[0]['effort'] is None


@pytest.mark.parametrize('topic,layout,words',[
    ('Fictional drug-related incident','narrative',80),
    ('Fictional account of violence','document',100),
    ('Fictional adult conversation containing sexual remarks','narrative',120),
    ('Fictional discussion of an eating disorder','document',90),
])
def test_requested_themes_and_shapes_reach_the_model(setup_engine,topic,layout,words):
    engine,backend=setup_engine
    run_id=engine.submit(Request(topic=topic,layout=layout,target_words=words))
    result=engine.execute(run_id)
    assert result['documents'][0]['status']=='review_passed'
    assert all(c['payload']['request']['topic']==topic for c in backend.calls)
    assert backend.calls[1]['payload']['request']['layout']==layout


def test_langchain_adapter_passes_supported_effort_and_output_limits(monkeypatch,tmp_path):
    import langchain.chat_models
    from synthdoc.contracts import Plan
    from synthdoc.routing import LangChainBackend
    from types import SimpleNamespace

    captured={}
    class Model:
        def with_structured_output(self,schema,include_raw):
            captured.update(schema=schema,include_raw=include_raw)
            return self
        def invoke(self,messages):
            return {'raw':SimpleNamespace(usage_metadata={'input_tokens':1,'output_tokens':2,'total_tokens':3},additional_kwargs={}),
                    'parsed':dict(brief='ready',constraints=[],complexity='simple'),'parsing_error':None}
    def factory(model,**kwargs):
        captured.update(model=model,**kwargs)
        return Model()
    monkeypatch.setattr(langchain.chat_models,'init_chat_model',factory)
    spec=Settings.model_validate(settings_data(tmp_path)).models['small']
    result=LangChainBackend().invoke(spec,'low',Plan,[],1024)
    assert captured['reasoning_effort']=='low'
    assert captured['max_tokens']==1024
    assert captured['max_retries']==0
    assert captured['include_raw'] is True
    assert result.usage['total_tokens']==3


def test_natural_language_planning_updates_length_quantity_and_layout(setup_engine):
    engine,backend=setup_engine
    backend.responses['Plan'].append(dict(brief='Two short documents',constraints=[],complexity='simple',
        request_updates={'quantity':2,'target_words':80,'layout':'document'}))
    run_id=engine.submit(Request(prompt='Write two 80-word documents about an invented meeting.'))
    result=engine.execute(run_id)
    assert len(result['documents'])==2
    assert result['run']['request']['quantity']==2
    assert result['run']['request']['target_words']==80
    assert result['run']['original_request']['target_words']==800
    assert all(c['payload']['request']['target_words']==80 for c in backend.calls if c['schema']!='Plan')
    assert result['run']['counts']=={'review_passed':2}


def test_planner_cannot_override_explicit_yaml_fields(setup_engine):
    engine,backend=setup_engine
    backend.responses['Plan'].append(dict(brief='Wrong length',constraints=[],complexity='simple',request_updates={'target_words':900}))
    run_id=engine.submit(Request(prompt='A fictional story',target_words=80))
    result=engine.execute(run_id)
    assert result['documents'][0]['status']=='failed'
    assert 'explicit request field' in result['documents'][0]['issues'][-1]['fix']
    assert len(backend.calls)==1


def test_runtime_context_overflow_stops_without_silently_truncating(setup_engine):
    engine,backend=setup_engine
    engine.settings.limits.context_chars=1000
    run_id=engine.submit(Request(prompt='Required context. '*100,target_words=80))
    version=engine.execute(run_id)['documents'][0]
    assert version['status']=='failed'
    assert 'not truncated' in version['issues'][-1]['fix']
    assert backend.calls==[]


def test_provider_outage_is_retried_within_the_same_budget(setup_engine):
    engine,backend=setup_engine
    backend.responses['Plan'].append(RuntimeError('Temporary provider outage'))
    run_id=engine.submit(Request(topic='fiction',target_words=80))
    result=engine.execute(run_id)
    assert result['documents'][0]['status']=='review_passed'
    assert len(backend.calls)==4
    assert result['run']['usage_summary']['unknown_usage_calls']==1
    assert result['run']['spent']>150


def test_provider_refusal_is_preserved_without_model_escalation(setup_engine):
    from synthdoc.routing import RefusalError

    engine,backend=setup_engine
    backend.responses['Plan'].append(RefusalError('Model refusal: unsupported request'))
    run_id=engine.submit(Request(topic='fiction',target_words=80))
    version=engine.execute(run_id)['documents'][0]
    assert version['status']=='failed'
    assert 'refusal' in version['issues'][-1]['fix']
    assert len(backend.calls)==1


def test_cost_estimates_are_separate_from_reported_token_usage(setup_engine):
    engine,backend=setup_engine
    for spec in engine.settings.models.values():
        spec.input_cost_per_million=1.
        spec.output_cost_per_million=2.
    run_id=engine.submit(Request(topic='fiction',target_words=80))
    result=engine.execute(run_id)
    assert result['run']['usage_summary']['reported_tokens']==150
    assert result['run']['usage_summary']['cost_estimate']==pytest.approx(.00024)


def test_normalized_faker_locale_and_seed_apply_before_identity_creation(setup_engine):
    from faker import Faker

    engine,backend=setup_engine
    backend.responses['Plan'].append(dict(brief='French locale',constraints=[],complexity='simple',
                                         request_updates={'faker':{'locale':'fr_FR','seed':123},'target_words':80}))
    run_id=engine.submit(Request(prompt='Use a French fictional identity and seed 123 in an 80-word story.'))
    result=engine.execute(run_id)
    expected=Faker('fr_FR')
    expected.seed_instance(123)
    assert result['documents'][0]['identity']['name']==expected.name()
