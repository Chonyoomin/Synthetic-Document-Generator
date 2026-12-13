import json
from pathlib import Path

import pytest
import yaml

from helpers import FakeBackend
from html_eval_helpers import evaluation
from synthdoc.config import Settings,load_request
from synthdoc.contracts import Request,parse_category_request
from synthdoc.html_brief import explicit_news_reference,html_brief
from synthdoc.html_workflow import HtmlWorkflow
from synthdoc.intent_agent import IntentAgent
from test_contracts import settings_data


def draft_value(title='Opening hours',profile='world'):
    from news_design_helpers import article
    value=article();value.update(title=title,publisher='Orin Valley Review')
    return dict(design=dict(profile=profile,rationale='Use the requested local editorial composition'),article=value)


@pytest.fixture(autouse=True)
def isolate_route_rendering(monkeypatch):
    import synthdoc.html_workflow as module
    monkeypatch.setattr(module.HtmlWorkflow,'_project',lambda self,state,*args:state)
    monkeypatch.setattr(module,'prepare_html_draft',lambda brief,draft,directory:dict(local_routing_double=True,sha256='0'*64,render_sha256='1'*64))
    monkeypatch.setattr(module,'observe_html',lambda *args:dict(sha256='2'*64,views=[dict(name='requested',computed=dict(elements=[dict(target='body')]))]))
    monkeypatch.setattr(module,'source_unchanged',lambda *args:None)
    monkeypatch.setattr(module,'observations_unchanged',lambda *args:None)
    monkeypatch.setattr(module,'export_html_draft',lambda brief,source,directory,binding,limit:[dict(format=f,source_binding=binding,sha256='0'*64) for f in brief['format_order']])


def request_values(**changes):
    return dict(category='webpage',platform='article',prompt='A reading-room article',output_formats=['html'],**changes)


def forbid(*args,**kwargs):
    raise AssertionError('HTML entered a conversation or PDF generation path')


@pytest.mark.parametrize('instruction,expected',[
    ('Create broadcast-style HTML.','broadcast'),('Create an HTML article in the style of network.','network'),
    ('Design reference: "world".','world'),('Use journal as a design reference.','journal'),
    ('Use broadcast article layout.','broadcast'),('Create an HTML page inspired by world.','world'),
    ('Create an HTML article using a world news layout.','world'),
    ('Create an HTML page about broadcast.',None),('Create HTML whose body says "Use world style".',None),
    ('Create HTML. Do not use world style. Use broadcast style.','broadcast'),('Create HTML about broadcast-style reporting.',None),
    ('Create HTML without broadcast-style decoration.',None),('Create neutral-style HTML.','neutral'),
])
def test_reference_selection_stays_in_explicit_design_scope(instruction,expected):
    assert explicit_news_reference(instruction)==expected


def test_reference_conflict_rejects_and_non_html_options_do_not_change_defaults():
    with pytest.raises(ValueError,match='one explicit'):explicit_news_reference('Use broadcast style. Use world style.')
    request=parse_category_request(dict(category='webpage',platform='article',prompt='Reading room'))
    assert request.output_formats==['png'] and 'html_options' not in request.model_dump()
    with pytest.raises(ValueError,match='require explicit HTML'):parse_category_request(dict(request.model_dump(),html_options={'design_reference':'world'}))


@pytest.mark.parametrize('old_profile',['npr','fox','bbc','washington_post'])
def test_structured_named_outlet_profiles_are_unavailable(old_profile):
    with pytest.raises(ValueError):parse_category_request(request_values(html_options={'design_reference':old_profile}))


@pytest.mark.parametrize('reference',['broadcast','network','world','journal','neutral'])
def test_intent_first_handoff_contains_complete_html_brief(tmp_path,reference):
    backend=FakeBackend();name=reference
    backend.responses['IntentSlots'].append(dict(category='webpage',platform='article',topic='Reading-room schedules',tone='measured',
        html_options=dict(purpose='Explain a local timetable',page_type='article',content_constraints=['Invent all people','Keep the full schedule'],visual_priorities=['Readable body','Restrained masthead'])))
    result=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(f'Create a desktop article as HTML and PNG. Use {name} style.')
    assert [call['schema'] for call in backend.calls]==['IntentSlots'] and result['route']=='html'
    b=result['html_brief'];assert b['design_reference']==reference and b['format_order']==['html','png']
    assert b['topic']=='Reading-room schedules' and b['purpose']=='Explain a local timetable' and b['tone']=='measured'
    assert b['content_constraints']==['Invent all people','Keep the full schedule'] and b['visual_priorities']==['Readable body','Restrained masthead']
    assert b['viewport']['surface']=='desktop_web' and b['page_type']=='article'


def test_omitted_prompt_reference_does_not_accept_model_invention(tmp_path):
    backend=FakeBackend();backend.responses['IntentSlots'].append(dict(category='webpage',platform='article',html_options={'design_reference':'world'}))
    result=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan('Create a desktop article as HTML about broadcast.')
    assert result['html_brief']['design_reference']=='neutral'


def test_structured_fields_authoritative_and_durable_single_source_plan(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path));calls=[]
    values=request_values(html_options=dict(design_reference='network',purpose='Compare opening hours',page_type='article',content_constraints=['No quotations'],visual_priorities=['Large type']),topic='Reading rooms',tone='plain',quantity=2)
    values['prompt']='Use world style.';values['output_formats']=['pdf','html','png']
    request=parse_category_request(values)
    workflow=HtmlWorkflow(settings,lambda b:calls.append(('build',b)) or draft_value('Reading rooms','network'),lambda b,d:calls.append(('eval',b,d)) or evaluation())
    results=workflow.run_batch(request)
    assert len(results)==2 and [c[0] for c in calls]==['build','eval','build','eval']
    assert set(workflow.graph.get_graph().nodes)=={'__start__','__end__','html_brief','html_builder','html_render','html_eval','html_export_plan'}
    for index,r in enumerate(results,1):
        saved=json.loads(Path(r['record_path']).read_text())
        assert saved['brief']['request_snapshot']==dict(request.model_dump(),quantity=1,job_id=r['job_id']) and saved['brief']['design_reference']=='network'
        assert saved['brief']['format_order']==['pdf','html','png']
        assert [e['format'] for e in saved['export_plan']]==['pdf','html','png']
        assert {e['source_binding'] for e in saved['export_plan']}=={saved['source_binding']}
        assert saved['member_index']==1 and saved['member_count']==1
        plan=json.loads((Path(settings.data_dir)/'generated'/r['job_id']/'html-batch.json').read_text())['plan']
        assert plan['request']==dict(request.model_dump(),job_id=r['job_id'])
        assert saved['trace']==['html_brief','html_builder','html_render','html_eval','html_export_plan']
        assert saved['status']=='pending_human_review' and [item['format'] for item in saved['artifacts']]==saved['brief']['format_order']
    assert not Path(settings.accepted_dir).exists()
    assert not list(tmp_path.rglob('*.html')) and not list(tmp_path.rglob('*.png'))


def test_real_builder_requires_explicit_clean_evaluation(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path));backend=FakeBackend()
    backend.responses['HtmlDraft'].append(draft_value(profile='neutral'))
    result=HtmlWorkflow(settings,backend=backend,evaluator=lambda b,d:evaluation()).run(request_values())
    assert result['status']=='pending_human_review' and result['artifacts']
    assert result['trace']==['html_brief','html_builder','html_render','html_eval','html_export_plan']
    saved=json.loads(Path(result['record_path']).read_text());assert saved['brief']['design_reference']=='neutral'
    assert [call['schema'] for call in backend.calls]==['HtmlDraft']


@pytest.mark.parametrize('values',[
    dict(category='document',prompt='An article',output_formats=['html']),
    dict(category='messaging',platform='ai_chatbot',prompt='An exchange',output_formats=['pdf','html']),
    dict(category='webpage',platform='article',prompt='An article',output_formats=['html','html']),
])
def test_invalid_html_request_precedes_graph_and_callbacks(tmp_path,values):
    settings=Settings.model_validate(settings_data(tmp_path));workflow=HtmlWorkflow(settings,forbid,forbid)
    with pytest.raises(ValueError):workflow.run_batch(values)
    assert not Path(settings.data_dir).exists()


@pytest.mark.parametrize('command',['generate','orchestrate','structured'])
def test_actual_cli_html_uses_only_intent_then_dedicated_graph(tmp_path,capsys,monkeypatch,command):
    import synthdoc.__main__ as cli
    import synthdoc.intent_agent as intent_module
    import synthdoc.html_workflow as html_module
    import synthdoc.new_workflow as conversation
    settings=Settings.model_validate(settings_data(tmp_path));backend=FakeBackend();events=[]
    backend.responses['IntentSlots'].append(dict(category='webpage',platform='article'))
    actual=IntentAgent
    class ObservedIntent:
        def __init__(self,settings):self.agent=actual(settings,backend)
        def plan(self,prompt):events.append('intent');return self.agent.plan(prompt)
    monkeypatch.setattr(cli,'load_settings',lambda path:settings)
    monkeypatch.setattr(intent_module,'IntentAgent',ObservedIntent)
    monkeypatch.setattr(conversation,'ArtifactWorkflow',forbid);monkeypatch.setattr(cli,'Engine',forbid)
    monkeypatch.setattr(html_module,'HtmlWorkflow',lambda settings:HtmlWorkflow(settings,
        lambda b:events.append('html_builder') or draft_value(profile=b['design_reference']),
        lambda b,d:events.append('html_eval') or evaluation()))
    if command=='structured':
        path=tmp_path/'request.yaml';path.write_text(yaml.safe_dump(request_values(html_options={'design_reference':'world'})))
        code=cli.main(['generate','--request',str(path)])
    else:code=cli.main([command,'--prompt','Create a desktop article as HTML. Use world style.'])
    result=json.loads(capsys.readouterr().out)
    assert code==0 and result['status']=='pending_human_review'
    assert events==(['html_builder','html_eval'] if command=='structured' else ['intent','html_builder','html_eval'])
    rows=result.get('documents',result.get('generation'));assert rows[0]['brief']['design_reference']=='world'
    assert [item['format'] for item in rows[0]['artifacts']]==['html']


def test_plan_only_invokes_intent_without_any_generation(tmp_path,capsys,monkeypatch):
    import synthdoc.__main__ as cli
    import synthdoc.intent_agent as intent_module
    import synthdoc.html_workflow as html_module
    settings=Settings.model_validate(settings_data(tmp_path));backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='webpage',platform='article'))
    monkeypatch.setattr(cli,'load_settings',lambda path:settings)
    monkeypatch.setattr(intent_module,'IntentAgent',lambda settings:IntentAgent(settings,backend))
    monkeypatch.setattr(html_module,'HtmlWorkflow',forbid)
    assert cli.main(['orchestrate','--plan-only','--prompt','Create a desktop article as HTML.'])==0
    result=json.loads(capsys.readouterr().out)
    assert result['status']=='planned' and result['intent']['route']=='html'
    assert result['intent']['html_brief']['design_reference']=='neutral'
    assert [c['schema'] for c in backend.calls]==['IntentSlots']
    assert not list(tmp_path.rglob('job.json'))


def test_native_phone_handoff_keeps_mandatory_png_and_geometry(tmp_path):
    path=tmp_path/'phone.yaml';path.write_text(yaml.safe_dump(dict(category='messaging',platform='whatsapp',prompt='A local conversation',output_formats=['html'],message_count={'minimum':12,'maximum':12},visual_parameters={'device_profile':'android_gesture'})))
    request=load_request(path);b=html_brief(request)
    assert b.format_order==['html','png'] and b.viewport['device']['profile']=='android_gesture'
    assert b.request_snapshot['message_count']=={'minimum':12,'maximum':12}


def test_quoted_style_instruction_and_body_mention_are_distinct():
    assert explicit_news_reference('Create an HTML article with "broadcast-style" layout.')=='broadcast'
    assert explicit_news_reference('Create HTML whose body says "broadcast-style".') is None


def test_doubles_cannot_mutate_persisted_explicit_brief(tmp_path):
    values=request_values(html_options={'design_reference':'world'})
    def builder(brief):
        brief['format_order'].append('pdf');brief['request_snapshot']['category']='messaging'
        return draft_value('Reading rooms')
    def evaluator(brief,draft):
        brief['design_reference']='broadcast';draft['article']['title']='Changed'
        return evaluation()
    result=HtmlWorkflow(Settings.model_validate(settings_data(tmp_path)),builder,evaluator).run(values)
    saved=json.loads(Path(result['record_path']).read_text())
    assert saved['brief']['format_order']==['html'] and saved['brief']['category']=='webpage'
    assert saved['brief']['request_snapshot']['category']=='webpage' and saved['brief']['design_reference']=='world'
    assert saved['draft']['article']['title']=='Reading rooms'


def test_non_html_cli_retains_conversation_route(tmp_path,capsys,monkeypatch):
    import synthdoc.__main__ as cli
    import synthdoc.intent_agent as intent_module
    import synthdoc.html_workflow as html_module
    import synthdoc.new_workflow as conversation
    settings=Settings.model_validate(settings_data(tmp_path));backend=FakeBackend();seen=[]
    backend.responses['IntentSlots'].append(dict(category='webpage',platform='article'))
    class ExistingArtifact:
        def __init__(self,settings):seen.append('artifact')
        def run_batch(self,request,**options):
            assert request.output_formats==['png'] and request.html_options is None
            return [dict(status='pending_human_review',job_id='LOCAL_ONLY')]
    monkeypatch.setattr(cli,'load_settings',lambda path:settings)
    monkeypatch.setattr(intent_module,'IntentAgent',lambda settings:IntentAgent(settings,backend))
    monkeypatch.setattr(html_module,'HtmlWorkflow',forbid);monkeypatch.setattr(conversation,'ArtifactWorkflow',ExistingArtifact)
    assert cli.main(['generate','--prompt','Create a desktop article screenshot.'])==0
    result=json.loads(capsys.readouterr().out)
    assert result['intent']['route']=='artifact' and seen==['artifact']
    assert [c['schema'] for c in backend.calls]==['IntentSlots']


def test_structured_cli_unsupported_html_fails_before_intent_or_graph(tmp_path,capsys,monkeypatch):
    import synthdoc.__main__ as cli
    import synthdoc.intent_agent as intent_module
    import synthdoc.html_workflow as html_module
    settings=Settings.model_validate(settings_data(tmp_path));path=tmp_path/'bad.yaml'
    path.write_text('category: document\nprompt: An article\noutput_formats: [html]\n')
    monkeypatch.setattr(cli,'load_settings',lambda path:settings)
    monkeypatch.setattr(intent_module,'IntentAgent',forbid);monkeypatch.setattr(html_module,'HtmlWorkflow',forbid)
    assert cli.main(['generate','--request',str(path)])==2
    assert 'Validation failed' in capsys.readouterr().err
    assert not Path(settings.data_dir).exists()


def test_omitted_html_page_type_follows_preserved_structured_category():
    request=parse_category_request(dict(category='email',platform='gmail',prompt='An email view',output_formats=['html']))
    b=html_brief(request)
    assert b.page_type=='email' and b.category=='email' and b.platform=='gmail'
    assert b.design_reference=='neutral' and b.request_snapshot==request.model_dump()


@pytest.mark.parametrize('prompt',[
    'Create a desktop news article as HTML inspired by the world.',
    'Create a desktop news article as HTML. Use the world as a design reference.',
    'Create a desktop article as HTML about libraries with world style.',
    'Create a desktop article as HTML without ads using world style.',
    'Create a desktop article as HTML without photos with world style.',
])
@pytest.mark.parametrize('extracted',[None,'world','broadcast'])
def test_reference_retry_actual_cli_preserves_or_rejects_explicit_choice(tmp_path,capsys,monkeypatch,prompt,extracted):
    import synthdoc.__main__ as cli
    import synthdoc.intent_agent as intent_module
    import synthdoc.html_workflow as html_module
    import synthdoc.new_workflow as conversation
    settings=Settings.model_validate(settings_data(tmp_path));backend=FakeBackend();seen=[]
    values=dict(category='webpage',platform='article')
    constraints=['Omit ads'] if 'without ads' in prompt else ['Omit photos'] if 'without photos' in prompt else []
    values['html_options']={'content_constraints':constraints}
    if extracted is not None:values['html_options']['design_reference']=extracted
    backend.responses['IntentSlots'].extend([values.copy(),values.copy()])
    monkeypatch.setattr(cli,'load_settings',lambda path:settings)
    monkeypatch.setattr(intent_module,'IntentAgent',lambda settings:IntentAgent(settings,backend))
    monkeypatch.setattr(conversation,'ArtifactWorkflow',forbid);monkeypatch.setattr(cli,'Engine',forbid)
    monkeypatch.setattr(html_module,'HtmlWorkflow',lambda settings:HtmlWorkflow(settings,
        lambda brief:seen.append(brief) or draft_value('Reading-room hours',brief['design_reference']),
        lambda brief,draft:evaluation()))
    code=cli.main(['generate','--prompt',prompt]);captured=capsys.readouterr()
    assert all(call['schema']=='IntentSlots' for call in backend.calls)
    if extracted=='broadcast':
        assert code==2 and 'explicit HTML design reference' in captured.err
        assert not seen and not list(tmp_path.rglob('job.json'))
    else:
        result=json.loads(captured.out);row=result.get('documents',result.get('generation'))[0]
        assert code==0 and result['status']=='pending_human_review'
        assert len(backend.calls)==1 and len(seen)==1 and seen[0]['design_reference']=='world'
        saved=json.loads(Path(row['record_path']).read_text())
        assert saved['brief']['design_reference']=='world'
        assert saved['brief']['request_snapshot']['html_options']['design_reference']=='world'
        assert saved['brief']['prompt']==prompt and [item['format'] for item in saved['artifacts']]==saved['brief']['format_order']
        assert saved['brief']['content_constraints']==constraints and seen[0]['content_constraints']==constraints


@pytest.mark.parametrize('prompt,expected',[
    ('Create HTML in the style of the world.','world'),
    ('Create HTML about libraries using world style.','world'),
    ('Create HTML about libraries. Use the world as a design reference.','world'),
    ('Create HTML. Do not use the world as a design reference.',None),
    ('Create HTML without world style.',None),
    ('Create HTML not inspired by the world.',None),
    ('Create HTML about world reporting.',None),
    ('Create HTML about world-style reporting.',None),
    ('Create HTML discussing world style.',None),
    ('Create HTML whose body says "Use the world as a design reference".',None),
    ('Create HTML with text "libraries with world style".',None),
    ('Create HTML about libraries without world style. Use broadcast style.','broadcast'),
])
def test_reference_retry_preserves_instruction_and_prose_boundaries(prompt,expected):
    assert explicit_news_reference(prompt)==expected


@pytest.mark.parametrize('clause',[
    'without world style', 'not inspired by world', 'do not use world style',
    'without using world style', 'never use the world as a design reference',
    "don't use world style", 'avoid using world style',
])
def test_reference_negation_cli_keeps_neutral_despite_model_suggestion(tmp_path,capsys,monkeypatch,clause):
    import synthdoc.__main__ as cli
    import synthdoc.intent_agent as intent_module
    import synthdoc.html_workflow as html_module
    settings=Settings.model_validate(settings_data(tmp_path));backend=FakeBackend();seen=[]
    backend.responses['IntentSlots'].append(dict(category='webpage',platform='article',html_options={'design_reference':'world'}))
    monkeypatch.setattr(cli,'load_settings',lambda path:settings)
    monkeypatch.setattr(intent_module,'IntentAgent',lambda settings:IntentAgent(settings,backend))
    monkeypatch.setattr(html_module,'HtmlWorkflow',lambda settings:HtmlWorkflow(settings,
        lambda brief:seen.append(brief) or draft_value('Reading-room hours',brief['design_reference']),
        lambda brief,draft:evaluation()))
    prompt='Create a desktop article as HTML '+clause+'.'
    assert cli.main(['generate','--prompt',prompt])==0
    result=json.loads(capsys.readouterr().out);row=result.get('documents',result.get('generation'))[0]
    saved=json.loads(Path(row['record_path']).read_text())
    assert saved['status']=='pending_human_review' and [item['format'] for item in saved['artifacts']]==saved['brief']['format_order']
    assert saved['brief']['design_reference']==seen[0]['design_reference']=='neutral'
    assert saved['brief']['prompt']==prompt and len(backend.calls)==1


@pytest.mark.parametrize('prompt',[
    'Create HTML without ads in the style of the world.',
    'Create HTML without photos. Use the world as a design reference.',
    'Create HTML without ads using world style and without photos.',
    'Create HTML without world style. Use broadcast style.',
])
def test_reference_content_restrictions_do_not_cross_design_clauses(prompt):
    assert explicit_news_reference(prompt)==('broadcast' if 'broadcast' in prompt else 'world')
