import copy
import json
from pathlib import Path
from xml.etree.ElementTree import fromstring

import pytest
from pydantic import ValidationError
from pypdf import PdfReader,PdfWriter

from synthdoc.config import Settings
from synthdoc.contracts import Content,Request
from synthdoc.data_visuals import calculate_metric,chart_svg,content_words,layout_issues,visual_context
from synthdoc.decisions import Decisions
from synthdoc.engine import Engine
from synthdoc.pdf import validate_pdf
from synthdoc.storage import Store
from helpers import FakeBackend
from test_contracts import settings_data


def sample():
    return dict(title='Inventory overview',paragraphs=['Inventory observations remain unresolved.'],
                tables=[dict(table_id='inventory',title='Case inventory',columns=[
                    dict(key='case',label='Case code',kind='text'),
                    dict(key='packets',label='Packet count',kind='number',unit='packets'),
                    dict(key='opened',label='Opened count',kind='number',unit='packets')],
                    rows=[['CASE-Q17',8,0],['CASE-R28',11,1],['CASE-T46',6,None]])],
                charts=[dict(title='Packet inventory',kind='bar',table_id='inventory',x_column='case',y_columns=['packets'])],
                metrics=[dict(label='Total packets',table_id='inventory',operation='sum',column='packets'),
                         dict(label='Case count',table_id='inventory',operation='count')])


@pytest.mark.parametrize('mutation',[
    lambda d:d['tables'][0]['rows'][0].pop(),
    lambda d:d['tables'][0]['columns'][1].update(key='case'),
    lambda d:d['tables'][0]['rows'][0].__setitem__(1,'eight'),
    lambda d:d['tables'][0]['rows'][0].__setitem__(1,True),
    lambda d:d['tables'][0]['rows'][0].__setitem__(1,float('nan')),
    lambda d:d['tables'][0]['rows'][0].__setitem__(1,float('inf')),
    lambda d:d['tables'][0]['rows'][0].__setitem__(1,1e13),
    lambda d:d['charts'][0].update(table_id='missing'),
    lambda d:d['charts'][0].update(y_columns=['case']),
    lambda d:d['charts'][0].update(y_columns=['packets','packets']),
    lambda d:d['charts'][0].update(kind='scatter'),
    lambda d:d['tables'][0]['rows'][1].__setitem__(0,'CASE-Q17'),
    lambda d:d['tables'][0]['rows'][0].__setitem__(0,None),
    lambda d:d['metrics'][0].update(column='missing'),
    lambda d:d['metrics'][1].update(column='packets'),
    lambda d:d['tables'].append(copy.deepcopy(d['tables'][0])),
    lambda d:d['tables'][0]['columns'][2].update(unit='seconds') or d['charts'][0].update(y_columns=['packets','opened']),
])
def test_invalid_data_is_rejected(mutation):
    data=sample()
    mutation(data)
    with pytest.raises(ValidationError):
        Content.model_validate(data)


def test_summaries_are_calculated_from_rows_and_missing_values_are_excluded():
    content=Content.model_validate(sample())
    metric=content.metrics[0]
    assert calculate_metric(content,metric)['value']=='25'
    assert calculate_metric(content,content.metrics[1])['value']=='3'
    assert calculate_metric(content,metric.model_copy(update={'operation':'mean','decimals':2}))['value']=='8.33'
    assert calculate_metric(content,metric.model_copy(update={'operation':'min'}))['value']=='6'
    assert calculate_metric(content,metric.model_copy(update={'operation':'max'}))['value']=='11'
    assert calculate_metric(content,metric.model_copy(update={'column':'opened','operation':'mean','decimals':1}))['value']=='0.5'
    content.tables[0].rows[0][1]=18
    assert calculate_metric(content,metric)['value']=='35'
    svg=chart_svg(content,content.charts[0])
    assert '>18<' in svg and '>8<' not in svg


@pytest.mark.parametrize('kind',['bar','line','scatter'])
def test_vector_graphs_use_source_values_and_escape_labels(kind):
    data=sample()
    data['charts'][0].update(kind=kind,title='Inventory <script> not executable')
    if kind=='scatter':
        data['charts'][0]['x_column']='packets'
        data['charts'][0]['y_columns']=['opened']
    content=Content.model_validate(data)
    svg=chart_svg(content,content.charts[0])
    root=fromstring(svg)
    ns={'s':'http://www.w3.org/2000/svg'}
    assert root.find('s:title',ns).text==data['charts'][0]['title']
    assert '<script>' not in svg and 'href=' not in svg
    if kind=='bar':
        bars=[r for r in root.findall('s:rect',ns) if float(r.attrib.get('height',0))!=12]
        assert len(bars)==3
        assert [round(float(r.attrib['height']),4) for r in bars]==[round(v/11*240,4) for v in (8,11,6)]
    if kind=='line':
        assert len(root.findall('s:circle',ns))==3
        assert len(root.findall('s:path',ns))==1
    if kind=='scatter':
        assert len(root.findall('s:circle',ns))==2
    assert visual_context(content)['charts'][0]['source']=='Case inventory'


def test_chart_bounds_empty_series_units_and_numeric_line_order():
    data=sample()
    data['tables'][0]['rows']=[['CASE-'+str(i),i,None] for i in range(41)]
    with pytest.raises(ValidationError,match='40 source'):
        Content.model_validate(data)
    data=sample()
    data['charts'][0]['y_columns']=['opened']
    for row in data['tables'][0]['rows']:
        row[2]=None
    with pytest.raises(ValidationError,match='numeric value'):
        Content.model_validate(data)
    data=sample()
    data['charts'][0].update(kind='line',x_column='packets',y_columns=['opened'])
    with pytest.raises(ValidationError,match='must increase'):
        Content.model_validate(data)


def test_zero_negative_and_missing_values_have_finite_graph_coordinates():
    data=sample()
    data['tables'][0]['rows']=[['CASE-A',-3,0],['CASE-B',0,None],['CASE-C',None,0]]
    data['charts'][0]['y_columns']=['packets','opened']
    content=Content.model_validate(data)
    svg=chart_svg(content,content.charts[0])
    assert 'nan' not in svg and 'inf' not in svg
    data['tables'][0]['rows']=[['CASE-A',0,0]]
    content=Content.model_validate(data)
    assert 'nan' not in chart_svg(content,content.charts[0])


def test_analysis_layout_needs_structured_data_and_counts_cells():
    plain=Content(title='Plain document',paragraphs=['A paragraph.'])
    assert layout_issues(plain,'document')==[]
    assert layout_issues(plain,'data_table')
    content=Content.model_validate(sample())
    assert layout_issues(content,'dashboard')==[]
    assert content_words(content,'dashboard')>content_words(content,'document')
    assert not layout_issues(content.model_copy(update={'paragraphs':[]}),'data_table')


def run_pdf(tmp_path,layout,data=None):
    content=Content.model_validate(data or sample())
    config=settings_data(tmp_path)
    config.update(native_library_dir=str(Path('.runtime/pdf/lib').resolve()),visible_synthetic_marker=False)
    backend=FakeBackend()
    backend.responses['Content'].append(content.model_dump())
    engine=Engine(Settings.model_validate(config),backend)
    run_id=engine.submit(Request(topic='Invented inventory',layout=layout,target_words=content_words(content,layout)))
    return engine,engine.execute(run_id)['documents'][0]


@pytest.mark.parametrize('layout',['data_table','chart_report','dashboard'])
def test_analysis_pdf_renders_tables_graphs_and_cards_pending_acceptance(tmp_path,layout):
    engine,doc=run_pdf(tmp_path,layout)
    assert doc['status']=='pending_human_review',doc.get('issues')
    assert validate_pdf(doc['pdf_path'],doc)==doc['pages']
    reader=PdfReader(doc['pdf_path'])
    text=' '.join(page.extract_text() for page in reader.pages)
    assert all(value in text for value in ('CASE-Q17','CASE-R28','CASE-T46','Total packets','25','Packet inventory'))
    assert dict(reader.metadata)=={'/Title':'Inventory overview'}
    assert not engine.store.events(doc['run_id'],'decision')
    assert list(Path(engine.settings.accepted_dir).iterdir())==[]
    reopened=Store(engine.store.path)
    assert reopened.version(doc['document_id'],doc['version'])['content']['tables'][0]['rows'][0][1]==8
    reopened.close()
    accepted=Decisions(engine).accept(doc['document_id'],doc['version'])
    assert Path(accepted['decision']['accepted_path']).is_file()
    engine.store.close()


def test_multipage_tables_repeat_headers_and_preserve_all_rows(tmp_path):
    data=sample()
    data['charts']=[]
    data['tables'][0]['rows']=[[f'CASE-{i:03d}',i,None] for i in range(100)]
    engine,doc=run_pdf(tmp_path,'data_table',data)
    assert doc['status']=='pending_human_review',doc.get('issues')
    reader=PdfReader(doc['pdf_path'])
    assert len(reader.pages)>1
    text=' '.join(page.extract_text() for page in reader.pages)
    assert all(f'CASE-{i:03d}' in text for i in range(100))
    table_pages=[page.extract_text() for page in reader.pages if 'CASE-' in page.extract_text()]
    assert all('Case code' in text and 'Packet count' in text for text in table_pages)
    engine.store.close()


def test_table_markup_is_escaped_and_missing_table_content_fails_pdf_validation(tmp_path):
    data=sample()
    data['tables'][0]['rows'][0][0]='<img src="asset.png">'
    engine,doc=run_pdf(tmp_path,'dashboard',data)
    assert doc['status']=='pending_human_review',doc.get('issues')
    text=' '.join(page.extract_text() for page in PdfReader(doc['pdf_path']).pages)
    assert '<img src="asset.png">' in text
    writer=PdfWriter()
    writer.add_blank_page(width=842,height=595)
    writer.add_metadata({'/Title':doc['content']['title']})
    path=tmp_path/'empty.pdf'
    writer.write(path)
    writer=PdfWriter(clone_from=path)
    writer.metadata=None
    writer.add_metadata({'/Title':doc['content']['title']})
    writer.write(path)
    with pytest.raises(ValueError,match='missing expected content'):
        validate_pdf(path,doc)
    engine.store.close()


def test_natural_language_layout_selection_and_bad_layout_repair(tmp_path):
    config=Settings.model_validate(settings_data(tmp_path))
    backend=FakeBackend()
    backend.responses['Plan'].append(dict(brief='A table',constraints=[],complexity='simple',request_updates={'layout':'data_table'}))
    plain=Content(title='Wrong format',paragraphs=['wrong format prose'])
    backend.responses['Content'].append(plain.model_dump())
    good=Content.model_validate(sample())
    backend.responses['Content'].append(good.model_dump())
    engine=Engine(config,backend,renderer=False)
    run_id=engine.submit(Request(prompt='Create a data table',target_words=content_words(good,'data_table')))
    result=engine.execute(run_id)
    assert result['run']['request']['layout']=='data_table'
    assert result['documents'][0]['status']=='review_passed'
    assert result['documents'][0]['attempt']==2
    assert any('structured source table' in issue['fix'] for event in engine.store.events(run_id,'review') for issue in event['issues'])
    engine.store.close()
