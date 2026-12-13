import json
from pathlib import Path

import pytest
from pypdf import PdfReader

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.engine import Engine
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.temporal_context import explicit_output_locale, validate_prompt_time
from test_contracts import settings_data
from test_f2_time_integration import CAPTURE, SENT, offline_renderer


PROSE_PROMPTS=[
    'Write a PDF explaining the locale fr_FR as a configuration label in an invented software manual.',
    'Write a PDF about an archive log whose body says the locale fr_FR was recorded during setup.',
]


def settings_for(tmp_path):
    data=settings_data(tmp_path)
    data['native_library_dir']=str(Path('.runtime/pdf/lib').resolve())
    settings=Settings.model_validate(data)
    settings.evaluation.semantic_sample_rate=0
    return settings


@pytest.mark.parametrize('phrase',[
    'Create a desktop article screenshot with locale fr_FR.',
    'Create a desktop article screenshot using the locale fr_FR.',
    'Create a desktop article screenshot. Set the output locale to fr_FR.',
    'Create a desktop article screenshot. Output locale must be fr_FR.',
    'Create a desktop article screenshot. Locale: fr_FR.',
    'Create a desktop article screenshot. Locale: "fr_FR".',
    'Create a desktop article screenshot with locale "fr_FR".',
])
def test_bounded_locale_directives_match_supported_output_choice(phrase):
    assert explicit_output_locale(phrase)=='fr_FR'
    validate_prompt_time(Request(prompt=phrase,faker=dict(locale='fr')))
    with pytest.raises(ValueError,match='locale'):
        validate_prompt_time(Request(prompt=phrase))


@pytest.mark.parametrize('category,platform',[('webpage','article'),('document',None)])
@pytest.mark.parametrize('locale',[None,'en_US'])
def test_omitted_or_changed_locale_intent_blocks_downstream_workflow_and_audits(tmp_path,category,platform,locale):
    settings=settings_for(tmp_path)
    backend=FakeBackend()
    prompt=('Create a desktop article screenshot' if category=='webpage' else 'Create a PDF archive note')+' with locale fr_FR.'
    slots=dict(category=category)
    if platform:
        slots['platform']=platform
    if locale:
        slots['locale']=locale
    backend.responses['IntentSlots'].extend([slots,slots])
    with pytest.raises(ValueError,match='locale'):
        plan=IntentAgent(settings,backend).plan(prompt)
        if plan['route']=='pdf':
            engine=Engine(settings,backend)
            engine.execute(engine.submit(Request.model_validate(plan['request'])))
        else:
            ArtifactWorkflow(settings,backend,offline_renderer).run(plan['request'],require_human_review=True)
    assert {call['schema'] for call in backend.calls}=={'IntentSlots'}
    records=[json.loads(path.read_text()) for path in (Path(settings.data_dir)/'policy_conflicts').glob('*.json')]
    assert len(records)==1 and records[0]['stage']=='intent_validation' and 'locale' in records[0]['error']
    assert not list(Path(settings.data_dir).rglob('*.png')) and not list(Path(settings.data_dir).rglob('*.pdf'))


@pytest.mark.parametrize('category,platform',[('webpage','article'),('document',None)])
def test_structured_locale_conflict_is_audited_before_generation(tmp_path,category,platform):
    settings=settings_for(tmp_path)
    backend=FakeBackend()
    values=dict(category=category,prompt='Create output with locale fr_FR.')
    if platform:
        values['platform']=platform
    request=Request(**values)
    with pytest.raises(ValueError,match='locale'):
        if category=='document':
            Engine(settings,backend).submit(request)
        else:
            ArtifactWorkflow(settings,backend,offline_renderer).run(request)
    assert not backend.calls
    records=[json.loads(path.read_text()) for path in (Path(settings.data_dir)/'policy_conflicts').glob('*.json')]
    assert len(records)==1 and 'locale' in records[0]['error']


def test_exact_article_prompt_and_structured_locale_produce_same_french_html(tmp_path):
    prompt='Create a desktop article screenshot with locale fr_FR. Screenshot captured at '+CAPTURE+' with time zone America/Los_Angeles.'
    explicit=dict(category='webpage',platform='article',captured_at=CAPTURE,time_zone='America/Los_Angeles',target_words=4,output_formats=['png'])
    intent_backend=FakeBackend()
    intent_backend.responses['IntentSlots'].append(dict(explicit,locale='fr_FR'))
    planned=IntentAgent(settings_for(tmp_path/'intent'),intent_backend).plan(prompt)['request']
    structured=Request(**explicit,prompt=prompt,faker=dict(locale='fr_FR')).model_dump()
    results=[]
    for label,request in (('prompt',planned),('structured',structured)):
        backend=FakeBackend()
        backend.responses['Content'].append(dict(title='Archive opening',paragraphs=['The room is prepared.'],
            webpage=dict(site_name='Atrium Notes',host='old.example',navigation=['Home'],published_at=SENT)))
        result=ArtifactWorkflow(settings_for(tmp_path/label),backend,offline_renderer).run(dict(request,job_id='JOB_F3_LOCALE'),require_human_review=True)
        assert result['status']=='pending_human_review',(result.get('error'),result.get('findings'))
        assert result['time_presentation']['locale']=='fr_FR'
        html=Path(result['artifacts'][0]['path']).with_suffix('.html').read_text()
        assert '29 nov. 2026 à 23:55' in html and 'Nov 29, 2026 at 11:55 PM' not in html
        results.append((result,html))
    assert results[0][0]['content']==results[1][0]['content'] and results[0][1]==results[1][1]


@pytest.mark.parametrize('prompt',PROSE_PROMPTS)
def test_in_world_locale_discussion_stays_default_english_and_renders_pdf(tmp_path,prompt):
    settings=settings_for(tmp_path)
    backend=FakeBackend()
    text='The locale fr_FR was recorded during setup.'
    backend.responses['IntentSlots'].append(dict(category='document',layout='document',target_words=len(text.split())))
    backend.responses['Content'].append(dict(title='Archive configuration',paragraphs=[text]))
    plan=IntentAgent(settings,backend).plan(prompt)
    assert plan['route']=='pdf' and plan['request']['faker']['locale']=='en_US'
    assert explicit_output_locale(prompt) is None
    engine=Engine(settings,backend)
    result=engine.execute(engine.submit(Request.model_validate(plan['request'])))['documents'][0]
    assert result['status']=='pending_human_review',result['issues']
    assert result['content']['time_presentation']['locale']=='en_US'
    visible=' '.join(page.extract_text() or '' for page in PdfReader(result['pdf_path']).pages)
    assert text in visible
    assert not list((Path(settings.data_dir)/'policy_conflicts').glob('*.json'))


def test_matching_pdf_locale_is_preserved_through_intent_engine_and_saved_content(tmp_path):
    settings=settings_for(tmp_path)
    backend=FakeBackend()
    text='The room is prepared.'
    backend.responses['IntentSlots'].append(dict(category='document',layout='document',locale='fr_FR',target_words=4))
    backend.responses['Content'].append(dict(title='Archive opening',paragraphs=[text]))
    plan=IntentAgent(settings,backend).plan('Create a PDF archive note with locale fr_FR.')
    engine=Engine(settings,backend)
    result=engine.execute(engine.submit(Request.model_validate(plan['request'])))['documents'][0]
    assert result['status']=='pending_human_review',result['issues']
    assert result['content']['time_presentation']['locale']=='fr_FR'
    assert text in ' '.join(page.extract_text() or '' for page in PdfReader(result['pdf_path']).pages)


def test_conflicting_or_unsupported_output_locales_fail_locally():
    for prompt in ('Use locale fr_FR. Set locale to en_US.','Create output with locale de_DE.'):
        with pytest.raises(ValueError,match='locale'):
            explicit_output_locale(prompt)


@pytest.mark.parametrize('prompt',[
    'Write a PDF explaining how to use locale fr_FR in an invented software manual.',
    'Write a PDF whose body says "set locale to fr_FR" was recorded during setup.',
])
def test_in_world_locale_commands_are_not_output_directives(prompt):
    assert explicit_output_locale(prompt) is None
    validate_prompt_time(Request(prompt=prompt))


@pytest.mark.parametrize('prompt,text',[
    ('Write a PDF whose body says "The archive software ran with locale fr_FR."','The archive software ran with locale fr_FR.'),
    ('Write a PDF discussing the output locale fr_FR as a configuration label.','The output locale fr_FR is a configuration label.'),
])
def test_reported_quoted_and_descriptive_locale_prose_reaches_default_pdf(tmp_path,prompt,text):
    settings=settings_for(tmp_path)
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='document',layout='document',target_words=len(text.split())))
    backend.responses['Content'].append(dict(title='Archive configuration',paragraphs=[text]))
    plan=IntentAgent(settings,backend).plan(prompt)
    assert plan['route']=='pdf' and plan['request']['faker']['locale']=='en_US'
    assert explicit_output_locale(prompt) is None
    engine=Engine(settings,backend)
    result=engine.execute(engine.submit(Request.model_validate(plan['request'])))['documents'][0]
    assert result['status']=='pending_human_review',result['issues']
    assert result['content']['paragraphs']==[text] and result['content']['time_presentation']['locale']=='en_US'
    visible=' '.join(' '.join(page.extract_text() or '' for page in PdfReader(result['pdf_path']).pages).split())
    assert text in visible
    assert not list((Path(settings.data_dir)/'policy_conflicts').glob('*.json'))


@pytest.mark.parametrize('prompt',[
    'Write a PDF whose body says The archive software ran with locale fr_FR.',
    'Write a PDF discussing an archive tool running with locale fr_FR.',
    'Write a PDF whose body says “The archive software ran using locale fr_FR.”',
    "Write a PDF whose body says 'The archive software ran with locale fr_FR.'",
])
def test_unquoted_and_other_quoted_body_locale_prose_is_not_an_output_directive(prompt):
    assert explicit_output_locale(prompt) is None
    validate_prompt_time(Request(prompt=prompt))


def test_real_locale_instruction_after_quoted_body_keeps_precedence():
    prompt='Write a PDF whose body says "The archive ran with locale en_US.". Locale: "fr_FR".'
    assert explicit_output_locale(prompt)=='fr_FR'
    validate_prompt_time(Request(prompt=prompt,faker=dict(locale='fr_FR')))
    with pytest.raises(ValueError,match='locale'):
        validate_prompt_time(Request(prompt=prompt))


@pytest.mark.parametrize('instruction',['Locale: "fr_FR".','Output locale must be fr_FR.','Use locale fr_FR.'])
def test_descriptive_first_sentence_does_not_hide_later_output_instruction(instruction):
    prompt='Write a PDF discussing the output locale en_US as a configuration label. '+instruction
    assert explicit_output_locale(prompt)=='fr_FR'
    with pytest.raises(ValueError,match='locale'):
        validate_prompt_time(Request(prompt=prompt))


@pytest.mark.parametrize('instruction',['with locale fr_FR.','using locale fr_FR.'])
def test_locale_instruction_after_closed_body_quote_remains_output_metadata(instruction):
    prompt='Write a PDF whose body says "The archive is open" '+instruction
    assert explicit_output_locale(prompt)=='fr_FR'
    validate_prompt_time(Request(prompt=prompt,faker=dict(locale='fr_FR')))
    with pytest.raises(ValueError,match='locale'):
        validate_prompt_time(Request(prompt=prompt))
