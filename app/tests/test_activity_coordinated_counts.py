import json
from pathlib import Path

import pytest

from test_activity_content import ActivityBackend
from helpers import FakeBackend
from synthdoc.activity import explicit_activity_inputs
from synthdoc.config import Settings
from synthdoc.contracts import Content,Request
from synthdoc.fixtures import generate_identity
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from test_activity_plan import bounds
from test_contracts import settings_data
from test_m1_message_counts import route_renderer


PROMPTS=['Create a Reddit desktop post with 5 comments and 2 replies.',
         'Create a Reddit desktop post with 5 comments, including 2 replies.']
COUNTS={'thread_entries':bounds(5),'replies':bounds(2)}


@pytest.mark.parametrize('prompt',PROMPTS)
@pytest.mark.parametrize('mode',['omitted','total_only','replies_only','complete','structured'])
def test_coordinated_counts_survive_actual_intent_and_workflow(tmp_path,prompt,mode):
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=1
    settings.evaluation.semantic_sample_rate=1
    backend=ActivityBackend();job='JOB_REVIEW'
    values=dict(category='social_media',platform='reddit',target_words=65,visual_parameters={'surface':'desktop_web'})
    if mode=='total_only':values['activity_counts']={'thread_entries':bounds(5)}
    if mode=='replies_only':values['activity_counts']={'replies':bounds(2)}
    if mode in {'complete','structured'}:values['activity_counts']=COUNTS
    if mode=='structured':request=Request(**values,prompt=prompt,job_id=job)
    else:
        backend.responses['IntentSlots'].append(values)
        planned=IntentAgent(settings,backend).plan(prompt)['request']
        assert backend.calls[0]['schema']=='IntentSlots' and len(backend.calls)==1
        request=Request.model_validate(dict(planned,job_id=job))
    assert request.activity_counts.model_dump()==COUNTS
    captured=[]
    def renderer(content,*args,**options):
        captured.append(content['activity_plan'])
        return route_renderer(content,*args,**options)
    result=ArtifactWorkflow(settings,backend,renderer).run(request,seed=0,require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
    plan=result['activity_plan']
    assert plan['targets']=={'thread_entries':5,'replies':2}
    assert plan['explicit_targets']==['replies','thread_entries']
    assert captured==[plan]
    for call in backend.calls:
        if call['schema'] in {'Content','QualityReport'}:assert call['payload']['activity_plan']==plan
    saved=json.loads(Path(result['ground_truth_path']).read_text())
    assert saved['activity_plan']==plan and 'activity_plan' not in saved['content']
    assert not list(Path(settings.accepted_dir).rglob('*.png'))


@pytest.mark.parametrize('prompt',PROMPTS)
@pytest.mark.parametrize('wrong',[{'thread_entries':bounds(4),'replies':bounds(2)}, {'thread_entries':bounds(5),'replies':bounds(3)}])
def test_genuine_extracted_conflicts_reject_before_generation(tmp_path,prompt,wrong):
    settings=Settings.model_validate(settings_data(tmp_path));backend=FakeBackend()
    values=dict(category='social_media',platform='reddit',activity_counts=wrong,visual_parameters={'surface':'desktop_web'})
    backend.responses['IntentSlots'].extend([values,values])
    with pytest.raises(ValueError,match='activity'):
        IntentAgent(settings,backend).plan(prompt)
    assert [call['schema'] for call in backend.calls]==['IntentSlots','IntentSlots']
    assert not list(Path(settings.data_dir).rglob('*.png'))


@pytest.mark.parametrize('prompt',[
    'Create a Reddit post whose body says "with 5 comments and 2 replies".',
    'Create a Reddit post whose body says `with 5 comments, including 2 replies`.',
    'Create a Reddit post whose body says with 5 comments and 2 replies.',
    'Create a Reddit post discussing how to show 5 comments, including 2 replies.',
    'Do not show 5 comments and 2 replies.',
    'Never show 5 comments, including 2 replies.',
    'Create a Reddit post about archives and 2 replies.',
])
def test_coordinated_counts_require_an_active_directive(prompt):
    assert explicit_activity_inputs(prompt)=={}


@pytest.mark.parametrize('prompt',[
    'Show 5 comments and include 2 replies.',
    'Show five comments, including two replies.',
    'Show 5 comments, and 2 replies.',
    'Show 5 comments, and including 2 replies.',
])
def test_existing_commands_and_word_numbers_retain_both_counts(prompt):
    assert explicit_activity_inputs(prompt)=={'activity_counts':COUNTS}


def test_coordinated_ranges_and_sentence_boundaries():
    parsed=explicit_activity_inputs('Show 5 to 7 comments, including 1 to 2 replies.')
    assert parsed=={'activity_counts':{'thread_entries':bounds(5,7),'replies':bounds(1,2)}}
    assert explicit_activity_inputs('Show 5 comments. And 2 replies.')=={'activity_counts':{'thread_entries':bounds(5)}}
    with pytest.raises(ValueError,match='Conflicting activity counts'):
        explicit_activity_inputs('Show 5 comments and 2 replies, including 3 replies.')


@pytest.mark.parametrize('prompt',PROMPTS)
def test_explicit_structured_conflict_is_not_silently_rewritten(tmp_path,prompt):
    settings=Settings.model_validate(settings_data(tmp_path));backend=FakeBackend()
    request=Request(category='social_media',platform='reddit',prompt=prompt,activity_counts={'thread_entries':bounds(5),'replies':bounds(3)},visual_parameters={'surface':'desktop_web'})
    with pytest.raises(ValueError,match='conflicts with structured'):
        ArtifactWorkflow(settings,backend,route_renderer).run(request,require_human_review=True)
    assert not backend.calls and not list(Path(settings.data_dir).rglob('*.png'))
