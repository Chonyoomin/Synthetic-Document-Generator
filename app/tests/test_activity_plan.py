import copy
import hashlib
import json
from pathlib import Path

import pytest

from helpers import FakeBackend
from synthdoc.activity import activity_kind,explicit_activity_inputs,materialize_activity_request,plan_activity,validate_activity_plan
from synthdoc.config import Settings
from synthdoc.contracts import DESKTOP_PLATFORMS,Request,parse_category_request
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.storage import Store
from test_ai_chatbot_roles import AssistantBackend,request_for,workflow_at
from test_contracts import settings_data


def bounds(low,high=None):
    return dict(minimum=low,maximum=low if high is None else high)


def email(**updates):
    return Request(category='email',platform='gmail',prompt='Create an inbox.',**updates)


@pytest.mark.parametrize('category,surface,platform',[(category,surface,platform) for (category,surface),platforms in DESKTOP_PLATFORMS.items() for platform in platforms if category in {'email','messaging','forum','social_media','video_platform'}])
def test_supported_platforms_have_bounded_deterministic_targets(category,surface,platform):
    request=Request(category=category,platform=platform,prompt='Create an invented conversation.',visual_parameters={'surface':surface})
    plans=[plan_activity(request,'JOB_ACTIVITY',i,seed,selected_messages=8 if category=='messaging' else None) for i in range(1,4) for seed in range(3)]
    assert all(plan is not None for plan in plans)
    assert all(p['level'] in {'active','busy'} and min(p['targets'][activity_kind(request)] for p in plans)>=5 for p in plans)
    assert len({p['composition_seed'] for p in plans})==len(plans)
    assert plans[0]==plan_activity(request,'JOB_ACTIVITY',1,0,selected_messages=8 if category=='messaging' else None)
    for plan in plans:validate_activity_plan(plan,request)
    assert len({json.dumps(p['targets'],sort_keys=True) for p in plans})>1
    if category=='email':assert all(p['targets']['inbox_rows']<=8 for p in plans)


@pytest.mark.parametrize('category,platform',[('social_media','reddit'),('social_media','instagram'),('social_media','x'),('forum','generic_forum'),('forum',''),('video_platform','youtube_comments'),('video_platform','livestream_chat'),('messaging','imessage')])
def test_native_phone_plan_preserves_capture_and_selected_count(category,platform):
    request=Request(category=category,platform=platform,prompt='An invented discussion.',request_version=2,capture_count=3,visual_parameters={'surface':'mobile'})
    before=request.model_dump()
    plan=plan_activity(request,'JOB_PHONE',1,2,selected_messages=8 if category=='messaging' else None)
    assert plan and request.model_dump()==before and request.capture_count==3
    if category=='messaging':assert plan['targets']=={'adjacent_conversations':0} and plan['selected_conversation_messages']==8


@pytest.mark.parametrize('category,platform,surface',[('document','document','mobile'),('webpage','article','desktop_web'),('webpage','landing_page','desktop_web'),('medical','clinical_note','mobile')])
def test_noninteractive_routes_omit_activity_and_legacy_fields(category,platform,surface):
    request=Request(category=category,platform=platform,prompt='Create an invented record.',visual_parameters={'surface':surface})
    assert activity_kind(request) is None and plan_activity(request,'JOB_NONE',1,0) is None
    assert 'activity_level' not in request.model_dump() and 'activity_counts' not in request.model_dump()
    assert parse_category_request(request.model_dump()).model_dump()==request.model_dump()
    with pytest.raises(ValueError,match='interactive'):
        Request(**dict(request.model_dump(),activity_level='busy'))


def test_explicit_counts_override_defaults_without_changing_other_quantities():
    request=email(activity_level='busy',quantity=4,activity_counts={'inbox_rows':bounds(2)})
    assert plan_activity(request,'JOB_EXPLICIT',1,8)['targets']=={'inbox_rows':2}
    thread=Request(category='social_media',platform='reddit',prompt='A post.',message_count=bounds(12),activity_counts={'replies':bounds(4)},visual_parameters={'surface':'desktop_web'})
    plan=plan_activity(thread,'JOB_EXPLICIT',1,8)
    assert plan['targets']=={'thread_entries':12,'replies':4}
    chat=request_for(8,activity_counts={'adjacent_conversations':bounds(25)})
    plan=plan_activity(chat,'JOB_EXPLICIT',1,8,selected_messages=8)
    assert plan['targets']['adjacent_conversations']==25 and plan['selected_conversation_messages']==8
    assert chat.message_count.minimum==8 and request.quantity==4


@pytest.mark.parametrize('updates',[
 {'activity_counts':{'inbox_rows':bounds(9)}},
 {'activity_counts':{'replies':bounds(1)}},
 {'activity_counts':{'inbox_rows':bounds(4,2)}},
 {'activity_counts':{'inbox_rows':bounds(-1)}},
 {'activity_counts':{'inbox_rows':bounds(True)}},
 {'activity_counts':{'inbox_rows':bounds(1.5)}},
 {'activity_level':'wild'},
])
def test_invalid_activity_settings_reject(updates):
    with pytest.raises(ValueError):email(**updates)


def test_thread_count_conflicts_and_reply_subset_reject():
    data=dict(category='social_media',platform='reddit',prompt='A post.',message_count=bounds(3))
    for counts in [{'thread_entries':bounds(4)},{'replies':bounds(4)}]:
        with pytest.raises(ValueError):Request(**data,activity_counts=counts)
    request=Request(**dict(data,message_count=bounds(3,6)),activity_counts={'replies':bounds(5)})
    for seed in range(8):assert plan_activity(request,'JOB_SUBSET',1,seed)['targets']['thread_entries']>=5


@pytest.mark.parametrize('prompt,expected',[
 ('Create a Gmail inbox with six inbox rows.',{'activity_counts':{'inbox_rows':bounds(6)}}),
 ('Show 5 to 7 comments and include two replies.',{'activity_counts':{'thread_entries':bounds(5,7),'replies':bounds(2)}}),
 ('Use busy activity.',{'activity_level':'busy'}),
 ('Activity level: quiet.',{'activity_level':'quiet'}),
 ('Create a chat with 25 neighboring conversations.',{'activity_counts':{'adjacent_conversations':bounds(25)}}),
 ('Write a story containing "show six comments".',{}),
 ("Write a story containing 'use busy activity'.",{}),
 ('Do not show six inbox rows.',{}),
 ('Write about a busy activity center.',{}),
 ('Write a document about a park with busy visitors.',{}),
 ('Make the activity busier.',{'activity_level':'busy'}),
 ('Create a Reddit post whose body says use busy activity.',{}),
 ('Create a Reddit post whose body says show six comments.',{}),
])
def test_explicit_activity_instructions_are_scoped(prompt,expected):
    assert explicit_activity_inputs(prompt)==expected


def test_prompt_and_structured_activity_parity_before_generation(tmp_path):
    prompt='Create a Gmail inbox screenshot with six inbox rows. Use busy activity.'
    backend=FakeBackend();backend.responses['IntentSlots'].append({'category':'email','platform':'gmail'})
    settings=Settings.model_validate(settings_data(tmp_path))
    result=IntentAgent(settings,backend).plan(prompt)
    structured=parse_category_request(materialize_activity_request(dict(category='email',platform='gmail',prompt=prompt)))
    planned=parse_category_request(result['request'])
    assert planned.activity_counts==structured.activity_counts and planned.activity_level=='busy'
    assert backend.calls[0]['schema']=='IntentSlots' and len(backend.calls)==1
    assert plan_activity(planned,'JOB_PARITY',1,5)['targets']=={'inbox_rows':6}
    with pytest.raises(ValueError,match='conflicts'):
        materialize_activity_request(dict(structured.model_dump(),activity_counts={'inbox_rows':bounds(5)}))


def test_saved_plan_is_immutable_reused_for_revision_and_validated():
    request=email(activity_level='active')
    plan=plan_activity(request,'JOB_KEEP',1,7)
    before=copy.deepcopy(plan)
    assert plan_activity(request,'JOB_KEEP',1,7,saved=plan)==plan
    assert plan_activity(request,'JOB_OTHER',1,7,saved=plan)['composition_seed']!=plan['composition_seed']
    assert plan==before
    changed=email(activity_level='quiet')
    assert plan_activity(changed,'JOB_KEEP',1,7,saved=plan)['level']=='quiet'
    damaged=copy.deepcopy(plan);damaged['targets']['inbox_rows']=999
    with pytest.raises(ValueError,match='bounds'):validate_activity_plan(damaged,request)


def test_actual_workflow_repair_resume_revision_and_internal_context(tmp_path):
    def mutate(content,payload):content['messages'][1]['sender']=payload['identities'][0]['identity_id']
    backend=AssistantBackend(mutation=mutate,repair=True)
    workflow,captured=workflow_at(tmp_path,backend,attempts=2)
    request=request_for(8,job_id='JOB_ACTIVITY_FLOW',activity_level='active',activity_counts={'adjacent_conversations':bounds(6)})
    result=workflow.run(request,seed=9,require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
    plan=result['activity_plan'];assert plan['targets']=={'adjacent_conversations':6}
    assert len(backend.generations)==2 and all(p['activity_plan']==plan for p in backend.generations)
    assert all('activity_plan is internal per-artifact' in system for name,system in backend.systems if name in {'Content','QualityReport'})
    assert all(c['payload']['activity_plan']==plan for c in backend.calls if c['schema']=='QualityReport')
    assert captured[0]['activity_plan']==plan and 'activity_plan' not in result['content']
    path=Path(result['ground_truth_path']);original=path.read_bytes()
    assert json.loads((path.parent/'.activity'/path.name).read_text())==plan
    store=Store(workflow._database_path())
    try:assert store.run(result['run_id'])['activity_plan']==plan
    finally:store.close()
    calls=len(backend.calls)
    replay=workflow.run(request,seed=9,require_human_review=True)
    assert replay['activity_plan']==plan and len(backend.calls)==calls
    revised=workflow.revise_artifact(result['job_id'],result['artifact_id'],'Make the wording more concise.')
    assert revised['status']=='pending_human_review' and revised['activity_plan']==plan
    changed=workflow.revise_artifact(result['job_id'],result['artifact_id'],'Use quiet activity. Show two adjacent conversations.')
    assert changed['status']=='pending_human_review',changed.get('error') or changed.get('findings')
    assert changed['activity_plan']['targets']=={'adjacent_conversations':2} and changed['activity_plan']['level']=='quiet'
    assert path.read_bytes()==original and not list(Path(workflow.settings.accepted_dir).rglob('*.png'))


def test_ambient_high_count_does_not_trigger_confirmation_selected_messages_do(tmp_path):
    backend=AssistantBackend();workflow,captured=workflow_at(tmp_path,backend)
    result=workflow.run(request_for(8,activity_counts={'adjacent_conversations':bounds(25)}),require_human_review=True)
    assert result['status']=='pending_human_review'
    assert result['activity_plan']['selected_conversation_messages']==8
    prior=len(backend.calls)
    pending=workflow.run(request_for(21,activity_level='busy'))
    assert pending['status']=='confirmation_required' and len(backend.calls)==prior
    assert 'activity_plan' not in pending
    confirmed=workflow.confirm_count(pending['confirmation_id'],pending['fingerprint'])
    assert confirmed['status']=='pending_human_review'
    assert confirmed['activity_plan']['selected_conversation_messages']==21


def test_explicit_reply_count_expands_only_unspecified_thread_total():
    request=Request(category='social_media',platform='reddit',prompt='A post.',activity_level='quiet',activity_counts={'replies':bounds(12)})
    plan=plan_activity(request,'JOB_REPLIES',1,0)
    assert plan['targets']=={'thread_entries':13,'replies':12}


def test_actual_batch_plan_variation_and_legacy_replay(tmp_path):
    backend=AssistantBackend();workflow,captured=workflow_at(tmp_path,backend)
    request=request_for(8,quantity=2,job_id='JOB_ACTIVITY_BATCH')
    results=workflow.run_batch(request,seed=5,require_human_review=True)
    assert len(results)==2 and all(r['status']=='pending_human_review' for r in results)
    assert [r['activity_plan']['selection']['artifact_index'] for r in results]==[1,2]
    assert len({r['activity_plan']['composition_seed'] for r in results})==2
    assert all(len(r['content']['messages'])==8 for r in results)
    replay=workflow.run_batch(request,seed=5,require_human_review=True)
    assert [r['activity_plan'] for r in replay]==[r['activity_plan'] for r in results]
    first=results[0];path=Path(first['ground_truth_path'])
    legacy=json.loads(path.read_text());legacy.pop('activity_plan');path.write_text(json.dumps(legacy,indent=2))
    original=path.read_bytes();calls=len(backend.calls)
    saved=workflow.run(parse_category_request(legacy['request']),seed=5,require_human_review=True)
    assert 'activity_plan' not in saved and len(backend.calls)==calls and path.read_bytes()==original


def test_activity_metadata_is_not_visible_in_rendered_html():
    from ai_chatbot_helpers import assistant_content
    from synthdoc.rendering import TemplateRegistry
    request=request_for(8)
    plan=plan_activity(request,'JOB_ACTIVITY_PRIVATE',1,7,selected_messages=8)
    from activity_helpers import fill_activity
    content=fill_activity(assistant_content(),{'activity_plan':plan});content['activity_plan']=plan
    html,_,_=TemplateRegistry().render_html(content,'messaging','ai_chatbot',surface='desktop_app')
    assert plan['composition_seed'] not in html and plan['request_signature'] not in html
    assert 'JOB_ACTIVITY_PRIVATE' not in html and 'activity_plan' not in html


def test_plan_symlink_is_rejected_before_models(tmp_path):
    backend=AssistantBackend();workflow,captured=workflow_at(tmp_path,backend)
    request=request_for(8,job_id='JOB_ACTIVITY_LINK')
    root=workflow._output_root(request.job_id);root.mkdir(parents=True)
    elsewhere=tmp_path/'elsewhere';elsewhere.mkdir()
    (root/'.activity').symlink_to(elsewhere,target_is_directory=True)
    with pytest.raises(ValueError,match='symlink'):workflow.run(request,require_human_review=True)
    assert not backend.calls and not backend.generations and not captured and not list(elsewhere.iterdir())


@pytest.mark.parametrize('category,alias,canonical,surface',[('email','hotmail','outlook','desktop_web'),('messaging','teams','microsoft_teams','desktop_app')])
def test_aliases_keep_same_canonical_activity_plan(category,alias,canonical,surface):
    data=dict(category=category,prompt='Create an invented conversation.',activity_level='busy',visual_parameters={'surface':surface})
    a=parse_category_request(dict(data,platform=alias));b=parse_category_request(dict(data,platform=canonical))
    assert a.platform==canonical and a.requested_alias==alias
    assert plan_activity(a,'JOB_ALIAS',1,4)==plan_activity(b,'JOB_ALIAS',1,4)



def test_thread_revision_preserves_other_counts_and_replaces_old_total():
    from synthdoc.activity import revise_activity_request
    original=Request(category='social_media',platform='reddit',prompt='Show 12 comments and include two replies.',message_count=bounds(12),activity_counts={'thread_entries':bounds(12),'replies':bounds(2)})
    updated=revise_activity_request(original.model_dump(),'Show eight comments.')
    revised=parse_category_request(updated)
    assert revised.message_count.model_dump()==bounds(8)
    assert revised.activity_counts.model_dump()=={'thread_entries':bounds(8),'replies':bounds(2)}
    assert original.message_count.minimum==12
    request=parse_category_request(revise_activity_request(original.model_dump(),'Show three replies.'))
    assert request.message_count.minimum==12 and request.activity_counts.thread_entries.minimum==12
    assert request.activity_counts.replies.minimum==3


def test_single_author_revision_keeps_activity_seed_without_personas(tmp_path):
    from synthdoc.contracts import Content
    from synthdoc.fixtures import generate_identity
    from test_m1_message_counts import route_renderer
    job='JOB_SINGLE_ACTIVITY';seed=17
    person=generate_identity(1,seed=seed,job_id=job).model_dump()
    content=Content(title='Reading room notes',paragraphs=['Bring a notebook.'],social={'context':'Atrium pages','author':person['identity_id'],'likes':7,'comments':2},messages=[{'sender':person['identity_id'],'text':'First update.','message_id':'first','timestamp':'2026-11-25T09:40:00'},{'sender':person['identity_id'],'text':'Second update.','message_id':'second','parent_id':'first','timestamp':'2026-11-25T09:41:00'}])
    backend=FakeBackend();backend.responses['Content'].extend([content.model_dump(),content.model_dump()])
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=1
    workflow=ArtifactWorkflow(settings,backend,route_renderer)
    request=Request(job_id=job,category='social_media',platform='reddit',prompt='Reading notes',target_words=7,participants=bounds(1),activity_counts={'thread_entries':bounds(2),'replies':bounds(1)},visual_parameters={'surface':'desktop_web'})
    result=workflow.run(request,seed=seed,require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error') or result.get('findings')
    assert result['personas']=={} and result['persona_selection']=={}
    original=Path(result['ground_truth_path']).read_bytes()
    revision=workflow.revise_artifact(job,result['artifact_id'],'Make the wording more concise.')
    assert revision['status']=='pending_human_review',revision.get('error') or revision.get('findings')
    assert revision['activity_plan']==result['activity_plan']
    assert revision['activity_plan']['selection']['seed']==seed
    assert Path(result['ground_truth_path']).read_bytes()==original
