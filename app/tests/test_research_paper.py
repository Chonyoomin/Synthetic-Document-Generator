import copy

import pytest

from helpers import FakeBackend
from synthdoc.config import Settings,load_settings
from synthdoc.contracts import Content,Plan,Request,validate_category_content
from synthdoc.data_visuals import content_words,layout_issues,manuscript_prose
from synthdoc.engine import Engine
from synthdoc.intent_agent import IntentAgent
from synthdoc.template_selection import select_template
from test_contracts import settings_data


def manuscript():
    return dict(title='Shelf grouping and retrieval in a reading room',manuscript=dict(
        authors=[dict(name='Luma Vey',affiliations=['Atrium Methods Institute']),dict(name='Eren Solm',affiliations=['Cedar Reading Laboratory'])],
        abstract='We compared two shelf arrangements using a small collection of coded reading cards. The grouped arrangement reduced retrieval steps within this bounded collection.',
        sections=[dict(heading='Methods',paragraphs=['Each card received a topic label. We counted the shelf positions inspected before the matching card was found, using the same ordered queries for both arrangements.']),
                  dict(heading='Results and discussion',paragraphs=['Grouping reduced the number of inspected positions for repeated topic queries. The collection was small, and the query order may have favored familiar groups. Larger collections remain outside the scope of these observations.']),
                  dict(heading='Limitations and conclusion',paragraphs=['These observations describe only the coded collection and do not establish a general retrieval advantage. Future work should vary group sizes and query order.'])],
        references=['Navi Orrel. Ordered card collections. Cedar Methods Notes, 2024.','Luma Vey. Topic grouping in reading rooms. Atrium Working Papers, 2025.'],
        keywords=['retrieval','shelf grouping']))


def paper_plan(layout=None):
    return Plan(brief='Follow the requested manuscript',constraints=[],complexity='simple',request_updates={} if layout is None else dict(layout=layout))


@pytest.mark.parametrize('phrase',['research paper','research-paper','scholarly paper','academic paper','preprint','arXiv-style paper','arXiv style paper'])
def test_paper_routing_wins_over_incidental_data(tmp_path,phrase):
    request=Request(prompt=f'Write a concise {phrase} with data, tables, methods and results.')
    settings=Settings.model_validate(settings_data(tmp_path))
    selected=select_template(request,paper_plan('dashboard'),settings.layouts,request.model_fields_set)
    assert selected['selected_layout']=='research_paper' and selected['source']=='intent_rule'
    assert selected['reason']
    assert load_settings('app/synthdoc/codex.yaml').layouts['research_paper']=='research_paper.html'


@pytest.mark.parametrize('prompt,expected',[
    ('Create a data report comparing shelf counts.','dashboard'),
    ('Write a report about an academic paper.','document'),
    ('Create a table comparing research paper titles.','data_table'),
    ('Write a story containing "create a research paper".','narrative')])
def test_other_document_routes_are_not_reclassified(tmp_path,prompt,expected):
    request=Request(prompt=prompt)
    assert select_template(request,paper_plan('document'),Settings.model_validate(settings_data(tmp_path)).layouts,request.model_fields_set)['selected_layout']==expected


def test_explicit_layout_and_pdf_only_contract(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    request=Request(prompt='Create a research paper with tables.',layout='document')
    assert select_template(request,paper_plan('research_paper'),settings.layouts,request.model_fields_set)['selected_layout']=='document'
    for change in [dict(category='forum'),dict(output_formats=['png'])]:
        with pytest.raises(ValueError,match='PDF-only'):
            Request(topic='Reading room',layout='research_paper',**change)


@pytest.mark.parametrize('field',['authors','abstract','sections','references'])
def test_required_manuscript_fields_cannot_be_empty(field):
    value=manuscript()
    value['manuscript'][field]=' ' if field=='abstract' else []
    with pytest.raises(ValueError):
        Content.model_validate(value,context={'layout':'research_paper'})


@pytest.mark.parametrize('change',[
    lambda value:value.update(title=' '),
    lambda value:value['manuscript']['authors'][0].update(name=' '),
    lambda value:value['manuscript']['authors'][0].update(affiliations=[]),
    lambda value:value['manuscript']['authors'][0].update(affiliations=[' ']),
    lambda value:value['manuscript']['sections'][0].update(heading=' '),
    lambda value:value['manuscript']['sections'][0].update(paragraphs=[]),
    lambda value:value['manuscript']['sections'][0].update(paragraphs=[' ']),
    lambda value:value['manuscript'].update(references=[' '])])
def test_nested_blank_manuscript_content_is_rejected(change):
    value=manuscript();change(value)
    with pytest.raises(ValueError):
        Content.model_validate(value,context={'layout':'research_paper'})


def test_layout_aware_validation_and_legacy_serialization():
    legacy=Content(title='Archive note',paragraphs=['The reading room is open.'])
    assert 'manuscript' not in legacy.model_dump()
    assert content_words(legacy,'document')==5
    with pytest.raises(ValueError,match='complete manuscript'):
        Content.model_validate(legacy.model_dump(),context={'layout':'research_paper'})
    with pytest.raises(ValueError,match='complete manuscript'):
        validate_category_content(Request(topic='Reading room',layout='research_paper'),legacy,[])
    assert layout_issues(legacy,'research_paper')
    paper=Content.model_validate(manuscript(),context={'layout':'research_paper'})
    assert paper.model_dump()['manuscript']==manuscript()['manuscript']
    assert content_words(paper,'research_paper')==sum(len(text.split()) for text in manuscript_prose(paper))
    assert content_words(paper,'document')==0


class PaperBackend(FakeBackend):
    def __init__(self):
        super().__init__()
        self.systems=[]

    def invoke(self,spec,effort,schema,messages,output_tokens):
        self.systems.append((schema.__name__,messages[0]['content']))
        return super().invoke(spec,effort,schema,messages,output_tokens)


def test_intent_first_generation_and_review_use_the_manuscript(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    backend=PaperBackend()
    words=content_words(Content.model_validate(manuscript()),'research_paper')
    backend.responses['IntentSlots'].append(dict(category='webpage',platform='article',layout='dashboard',target_words=words))
    backend.responses['Content'].append(manuscript())
    planned=IntentAgent(settings,backend).plan('Write a research paper with methods, data and results.')
    assert backend.calls[0]['schema']=='IntentSlots'
    assert planned['request']['category']=='document' and planned['request']['output_formats']==['pdf']
    engine=Engine(settings,backend,renderer=False)
    result=engine.execute(engine.submit(Request.model_validate(planned['request'])))
    document=result['documents'][0]
    assert document['status']=='review_passed',document['issues']
    assert result['run']['request']['layout']=='research_paper'
    assert document['content']['paragraphs']==[]
    assert document['content']['manuscript']==manuscript()['manuscript']
    for schema in ('Content','QualityReport'):
        system=next(text for name,text in backend.systems if name==schema)
        assert 'Content.manuscript' in system and 'affiliations' in system and 'references' in system
        assert 'actionable dosing' in system and 'Invent every author' in system
    reviewed=next(call['payload']['content'] for call in backend.calls if call['schema']=='QualityReport')
    assert reviewed['manuscript']['sections'][1]['paragraphs']==manuscript()['manuscript']['sections'][1]['paragraphs']
    assert not list((tmp_path/'accepted').glob('*'))


def test_local_review_finds_manuscript_duplicates_even_if_model_passes(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=1
    value=manuscript()
    value['manuscript']['sections'][1]['paragraphs']=copy.deepcopy(value['manuscript']['sections'][0]['paragraphs'])
    backend=PaperBackend();backend.responses['Content'].append(value)
    engine=Engine(settings,backend,renderer=False)
    words=content_words(Content.model_validate(value),'research_paper')
    result=engine.execute(engine.submit(Request(topic='Reading room',layout='research_paper',target_words=words)))
    document=result['documents'][0]
    assert document['status']!='review_passed'
    assert any(issue['criterion']=='completeness' for issue in document['issues'])


def test_generation_rejects_legacy_only_body_for_paper(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=1
    engine=Engine(settings,FakeBackend(),renderer=False)
    result=engine.execute(engine.submit(Request(topic='Reading room',layout='research_paper',target_words=80)))
    assert result['documents'][0]['status']=='failed'
    assert 'complete manuscript' in str(result['documents'][0]['issues'])


def test_prompt_explicit_concrete_layout_survives_paper_intent(tmp_path):
    backend=PaperBackend()
    backend.responses['IntentSlots'].append(dict(category='document',layout='research_paper'))
    planned=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan('Write a research paper using the document layout.')
    assert planned['request']['layout']=='document'
