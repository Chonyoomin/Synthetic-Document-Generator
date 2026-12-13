import pytest

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Content,Request
from synthdoc.data_visuals import content_words
from synthdoc.engine import Engine
from synthdoc.intent_agent import IntentAgent
from synthdoc.template_selection import research_paper_intent
from test_contracts import settings_data
from test_data_visuals import sample
from test_research_paper import manuscript


CASES=[
    ('Never write a research paper; write a story instead.','narrative'),
    ('Avoid creating a research paper; write a story instead.','narrative'),
    ('Please never write a research paper; write a story instead.','narrative'),
    ('Please avoid writing a research paper; write a story instead.','narrative'),
    ('I would prefer that you never write a research paper; write a story instead.','narrative'),
    ('I would prefer that you avoid creating a research paper; write a story instead.','narrative'),
    ('Never write a research paper; instead create an academic paper with methods.','research_paper'),
    ('Avoid creating a research paper; then prepare a preprint with results.','research_paper'),
    ("Write a story containing 'never write a research paper'; then create a research paper.",'research_paper'),
    ("Please don't write a research paper; create a data report instead.",'data_table'),
    ("Please don’t write a research paper; create a data report instead.",'data_table'),
    ("I would prefer that you don't write a research paper; create a data report instead.",'data_table'),
    ('Do not write a research paper; write a story instead.','narrative'),
    ("Write a story containing 'create a research paper'.",'narrative'),
    ('Write a story containing ‘create a research paper’.','narrative'),
    ('Write a story containing "create a research paper".','narrative'),
    ('Write a story containing `create a research paper`.','narrative'),
    ("Write a story containing 'don't create a research paper'.",'narrative'),
    ('Write a story containing ‘don’t create a research paper’.','narrative'),
    ("Don't write a memo; create a research paper with methods, data and results.",'research_paper'),
    ("Write a story containing 'create a research paper'; then create an academic paper with methods.",'research_paper'),
    ('Write a story containing ‘create a research paper’; then create a preprint.','research_paper'),
    ("Create a research paper about Eren's reading habits.",'research_paper'),
    ("Create a research paper about readers' choices.",'research_paper')]


@pytest.mark.parametrize('prompt,layout',CASES)
@pytest.mark.parametrize('route',['prompt','structured'])
def test_scoped_paper_routing_in_actual_workflows(tmp_path,prompt,layout,route):
    settings=Settings.model_validate(settings_data(tmp_path));settings.limits.attempts=1
    backend=FakeBackend()
    value=manuscript() if layout=='research_paper' else sample() if layout=='data_table' else None
    words=content_words(Content.model_validate(value),layout) if value else 80
    if value:
        backend.responses['Content'].append(value)
    assert research_paper_intent(prompt) is (layout=='research_paper')
    if route=='prompt':
        backend.responses['IntentSlots'].append(dict(category='document',layout='auto',target_words=words))
        planned=IntentAgent(settings,backend).plan(prompt)
        request=Request.model_validate(planned['request'])
        assert backend.calls[0]['schema']=='IntentSlots'
    else:
        request=Request(prompt=prompt,target_words=words,layout='auto')
    engine=Engine(settings,backend,renderer=False)
    result=engine.execute(engine.submit(request))
    version=result['documents'][0]
    assert result['run']['request']['layout']==layout
    assert version['status']=='review_passed',version['issues']
    assert bool(version['content'].get('manuscript')) is (layout=='research_paper')
    assert not list((tmp_path/'accepted').rglob('*'))
    engine.store.close()


@pytest.mark.parametrize('prefix',["Don't write a memo",'Never write a memo','Avoid creating a memo'])
@pytest.mark.parametrize('route',['prompt','structured'])
def test_explicit_concrete_layout_still_wins_after_quote_or_negation(tmp_path,route,prefix):
    settings=Settings.model_validate(settings_data(tmp_path))
    backend=FakeBackend()
    prompt=prefix+"; create a research paper using the document layout."
    if route=='prompt':
        backend.responses['IntentSlots'].append(dict(category='document',layout='research_paper',target_words=80))
        request=Request.model_validate(IntentAgent(settings,backend).plan(prompt)['request'])
    else:
        request=Request(prompt=prompt,layout='document',target_words=80)
    engine=Engine(settings,backend,renderer=False)
    result=engine.execute(engine.submit(request))
    assert result['run']['request']['layout']=='document'
    assert result['documents'][0]['status']=='review_passed'
    engine.store.close()
