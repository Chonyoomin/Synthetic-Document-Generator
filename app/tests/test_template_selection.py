from pathlib import Path

import pytest
from pypdf import PdfReader

from synthdoc.config import Settings,load_request
from synthdoc.contracts import Content,Plan,Request
from synthdoc.data_visuals import content_words
from synthdoc.decisions import Decisions
from synthdoc.engine import Engine
from synthdoc.template_selection import select_template
from helpers import FakeBackend
from test_contracts import settings_data
from test_data_visuals import sample


def plan(layout=None):
    return Plan(brief='Follow the requested content',constraints=[],complexity='simple',
                request_updates={} if layout is None else {'layout':layout},layout_reason='Choose the format suited to the requested content.')


@pytest.mark.parametrize('prompt,expected',[
    ('Create data document of illicit drugs and dangers','data_table'),
    ('Create an invented dataset of qualitative risk labels','data_table'),
    ('Create a data table of coded observations','data_table'),
    ('Make an inventory dataset with packet counts by code','dashboard'),
    ('Compare monthly sales figures across three coded groups','dashboard'),
    ('Give me a dashboard of inventory totals','dashboard'),
    ('Create a graph of weekly observations','chart_report'),
    ('Create a scatter plot of two numerical fields','chart_report'),
    ('Create a table and a bar chart of packet counts','dashboard'),
    ('Create an inventory dataset without graphs','data_table'),
    ('Create inventory data, do not include any charts','data_table'),
    ("Create inventory data; don't use bar charts",'data_table'),
    ('Write a story about a data analyst inspecting charts','narrative'),
    ('Write a story about a dataset and a data table','narrative'),
    ('Write a police report that mentions inventory data','document'),
    ('Write an incident report about a damaged graph display','document'),
    ('Create a data table comparing three police reports','data_table'),
    ('Create a chart of character counts in a novel','chart_report'),
    ('Write a personal letter mentioning monthly sales','narrative'),
])
def test_auto_selection_guards_data_and_preserves_prose(tmp_path,prompt,expected):
    settings=Settings.model_validate(settings_data(tmp_path))
    request=Request(prompt=prompt)
    decision=select_template(request,plan('document'),settings.layouts,request.model_fields_set)
    assert decision['requested_layout']=='auto'
    assert decision['selected_layout']==expected
    assert decision['reason']


def test_default_yaml_and_explicit_auto_are_valid_selection_modes(tmp_path):
    config=Settings.model_validate(settings_data(tmp_path))
    assert Request(prompt='Data').layout=='auto'
    path=tmp_path/'request.yaml'
    path.write_text('prompt: Coded inventory data\nlayout: auto\n')
    request=load_request(path)
    assert 'layout' in request.model_fields_set
    assert config.check_request(request).layout=='auto'
    with pytest.raises(ValueError,match='selection mode'):
        Settings.model_validate(dict(settings_data(tmp_path),layouts={'auto':'document.html'}))


def test_model_semantics_and_registered_fallback_for_ambiguous_requests(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    request=Request(prompt='Describe the fictional group results')
    decision=select_template(request,plan('dashboard'),settings.layouts,request.model_fields_set)
    assert decision['source']=='planner' and decision['selected_layout']=='dashboard'
    assert select_template(request,plan(),settings.layouts,request.model_fields_set)['selected_layout']=='narrative'
    assert select_template(request,plan('auto'),{'document':'document.html'},[])['selected_layout']=='document'


def test_explicit_concrete_and_legacy_layouts_are_preserved(tmp_path):
    layouts=Settings.model_validate(settings_data(tmp_path)).layouts
    request=Request(prompt='Create coded data',layout='document')
    assert select_template(request,plan(),layouts,request.model_fields_set)['source']=='explicit'
    assert select_template(request,plan(),layouts,request.model_fields_set)['selected_layout']=='document'
    assert select_template(request,plan(),layouts,['prompt'])['source']=='legacy'
    assert select_template(request,plan('data_table'),layouts,['prompt'])['selected_layout']=='data_table'


def test_invalid_planner_template_and_incompatible_catalog_fail_without_prose_substitution(tmp_path):
    request=Request(prompt='Create a numeric inventory dashboard')
    with pytest.raises(ValueError,match='unknown template'):
        select_template(request,plan('missing'),{'dashboard':'dashboard.html'},[])
    with pytest.raises(ValueError,match='No compatible template'):
        select_template(request,plan('document'),{'document':'document.html'},[])
    request=Request(prompt='Create inventory data without graphs')
    with pytest.raises(ValueError,match='No compatible template'):
        select_template(request,plan('dashboard'),{'dashboard':'dashboard.html'},[])


def setup(tmp_path,data=None):
    settings=Settings.model_validate(settings_data(tmp_path))
    backend=FakeBackend()
    if data:
        backend.responses['Content'].append(data)
    return Engine(settings,backend,renderer=False),backend


@pytest.mark.parametrize('explicit_auto',[False,True])
def test_engine_resolves_layout_before_generation_and_persists_decision(tmp_path,explicit_auto):
    content=Content.model_validate(sample())
    engine,backend=setup(tmp_path,content.model_dump())
    request=Request(prompt='Create an inventory dataset with counts',target_words=content_words(content,'dashboard'),**({'layout':'auto'} if explicit_auto else {}))
    run_id=engine.submit(request)
    result=engine.execute(run_id)
    doc=result['documents'][0]
    assert doc['status']=='review_passed'
    assert result['run']['request']['layout']=='dashboard'
    assert result['run']['original_request']['layout']=='auto'
    assert doc['template_selection']==result['run']['template_selection']
    assert doc['template_selection']['selected_layout']=='dashboard'
    assert doc['plan']['request_updates']['layout']=='dashboard'
    assert [c['schema'] for c in backend.calls]==['Plan','Content','QualityReport']
    assert all(c['payload']['request']['layout']=='dashboard' for c in backend.calls[1:])
    assert len(engine.store.events(run_id,'template_selected'))==1
    engine.store.close()
    restarted=Engine(engine.settings,backend,renderer=False)
    resumed=restarted.execute(run_id)
    assert resumed['documents'][0]['template_selection']==doc['template_selection']
    assert len(backend.calls)==3
    restarted.store.close()


def test_batch_uses_one_selection_and_repair_keeps_the_selected_template(tmp_path):
    content=Content.model_validate(sample())
    engine,backend=setup(tmp_path)
    backend.responses['Content'].extend([{'title':'Wrong format','paragraphs':['A prose report.']},content.model_dump(),content.model_dump()])
    run_id=engine.submit(Request(prompt='Create inventory data',target_words=content_words(content,'dashboard'),quantity=2))
    result=engine.execute(run_id)
    assert result['run']['counts']=={'review_passed':2}
    assert result['documents'][0]['attempt']==2
    assert all(d['template_selection']['selected_layout']=='dashboard' for d in result['documents'])
    assert len(engine.store.events(run_id,'template_selected'))==1
    assert len([c for c in backend.calls if c['schema']=='Plan'])==1
    assert any('source table' in issue['fix'] for event in engine.store.events(run_id,'review') for issue in event['issues'])
    engine.store.close()


def test_explicit_concrete_override_and_unauthorized_model_override(tmp_path):
    engine,backend=setup(tmp_path)
    run_id=engine.submit(Request(prompt='Create inventory data',layout='document',target_words=80))
    result=engine.execute(run_id)
    assert result['documents'][0]['status']=='review_passed'
    assert result['run']['template_selection']['source']=='explicit'
    assert result['run']['request']['layout']=='document'
    backend.responses['Plan'].append(plan('dashboard').model_dump())
    run_id=engine.submit(Request(prompt='Create inventory data',layout='document',target_words=80))
    result=engine.execute(run_id)
    assert result['documents'][0]['status']=='failed'
    assert 'explicit request field: layout' in result['documents'][0]['issues'][-1]['fix']
    engine.store.close()


def test_bad_catalog_stops_before_content_generation(tmp_path):
    config=dict(settings_data(tmp_path),layouts={'document':'document.html'})
    backend=FakeBackend()
    engine=Engine(Settings.model_validate(config),backend,renderer=False)
    result=engine.execute(engine.submit(Request(prompt='Create inventory data',target_words=80)))
    assert result['documents'][0]['status']=='failed'
    assert [call['schema'] for call in backend.calls]==['Plan']
    assert 'No compatible template' in result['documents'][0]['issues'][-1]['fix']
    engine.store.close()


def test_auto_pdf_and_revision_keep_human_acceptance_and_selection(tmp_path):
    data=settings_data(tmp_path)
    data.update(native_library_dir=str(Path('.runtime/pdf/lib').resolve()),visible_synthetic_marker=False)
    backend=FakeBackend()
    content=Content.model_validate(sample())
    backend.responses['Content'].extend([content.model_dump(),content.model_dump()])
    engine=Engine(Settings.model_validate(data),backend)
    run_id=engine.submit(Request(prompt='Create inventory data with counts',target_words=content_words(content,'dashboard')))
    doc=engine.execute(run_id)['documents'][0]
    assert doc['status']=='pending_human_review'
    assert doc['template_selection']['selected_layout']=='dashboard'
    assert 'Case inventory' in ' '.join(p.extract_text() for p in PdfReader(doc['pdf_path']).pages)
    assert list(Path(engine.settings.accepted_dir).iterdir())==[]
    assert not engine.store.events(run_id,'decision')
    revision=Decisions(engine).revise(doc['document_id'],1,'Keep the layout and clarify the note.')
    revised=engine.execute(revision)['documents'][0]
    assert revised['status']=='pending_human_review'
    assert revised['template_selection']==doc['template_selection']
    assert engine.store.run(revision)['template_selection']==doc['template_selection']
    assert len([c for c in backend.calls if c['schema']=='Plan'])==1
    assert engine.store.version(doc['document_id'],1)['status']=='pending_human_review'
    engine.store.close()
