from pathlib import Path

import pytest
from pypdf import PdfReader

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Content, Request
from synthdoc.engine import Engine
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.presentation_policy import cue_in_text, validate_presentation_html, validate_requested_presentation, validate_visible_content


def test_internal_scenario_is_not_visible_artifact_text():
    validate_visible_content({'presentation_policy_version':2,'title':'A question about time',
                              'scenario':{'constraints':['All content is fictional.']}})
from synthdoc.rendering import TemplateRegistry, render_local
from test_contracts import settings_data


INWORLD=['This is a sample of blood collected at noon.','This is a synthetic resin used to seal the cabinet.']
ORIGIN=['This document is synthetic.','This report is fictional.','For training use only.','For demonstration purposes only.','This is a fictional sample']


@pytest.mark.parametrize('text',INWORLD)
def test_exact_inworld_prose_survives_preflight_content_html_accessibility_and_pdf(text,tmp_path):
    request=Request(category='document',prompt='Create a PDF archive note. Body: '+text)
    validate_requested_presentation(request)
    content=Content(title='Archive Notes',paragraphs=[text],presentation_policy_version=2).model_dump()
    validate_visible_content(content)
    validate_presentation_html('<p aria-label="'+text+'">'+text+'</p><meta name="description" content="'+text+'">')
    html,_,_=TemplateRegistry().render_html(content,'document')
    assert text in html
    output=tmp_path/'note.pdf'
    render_local(content,'document',output,output_format='pdf',native_library_dir=str(Path('.runtime/pdf/lib').resolve()))
    pdf=PdfReader(output)
    extracted=' '.join(' '.join(page.extract_text() or '' for page in pdf.pages).split())
    assert text in extracted
    assert content['paragraphs']==[text]
    assert dict(pdf.metadata)=={'/Title':'Archive Notes'}


@pytest.mark.parametrize('text',INWORLD)
@pytest.mark.parametrize('route',['engine','artifact'])
def test_actual_pdf_workflows_preserve_explicit_inworld_body(text,route,tmp_path):
    settings=Settings.model_validate(dict(settings_data(tmp_path),native_library_dir=str(Path('.runtime/pdf/lib').resolve())))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    backend.responses['Content'].append(dict(title='Archive Notes',paragraphs=[text]))
    request=Request(category='document',prompt='Create a PDF archive note. Body: '+text,layout='document',output_formats=['pdf'],target_words=len(text.split()))
    if route=='engine':
        engine=Engine(settings,backend)
        try:
            result=engine.execute(engine.submit(request))
            version=result['documents'][0]
            assert version['status']=='pending_human_review',version.get('issues')
            content=version['content']
            pdf_path=version['pdf_path']
        finally:
            engine.store.close()
    else:
        result=ArtifactWorkflow(settings,backend).run(request,require_human_review=True)
        assert result['status']=='pending_human_review',(result.get('error'),result.get('findings'))
        content=result['content']
        pdf_path=result['artifacts'][0]['path']
    assert content['paragraphs']==[text]
    assert content['presentation_policy_version']==2
    extracted=' '.join(' '.join(page.extract_text() or '' for page in PdfReader(pdf_path).pages).split())
    assert text in extracted
    assert len([call for call in backend.calls if call['schema']=='Content'])==1
    assert not list(Path(settings.accepted_dir).rglob('*.pdf'))


@pytest.mark.parametrize('text',ORIGIN)
def test_origin_disclaimers_are_repaired_in_real_pdf_workflow(text,tmp_path):
    assert cue_in_text(text)
    with pytest.raises(ValueError,match='origin cue'):
        validate_requested_presentation(Request(prompt='Create a PDF archive note. Body: '+text))
    backend=FakeBackend()
    backend.responses['Content'].append(dict(title='Archive Notes',paragraphs=[text]))
    settings=Settings.model_validate(dict(settings_data(tmp_path),native_library_dir=str(Path('.runtime/pdf/lib').resolve())))
    engine=Engine(settings,backend)
    try:
        result=engine.execute(engine.submit(Request(topic='Archive notes',target_words=len(text.split()))))
        version=result['documents'][0]
        assert version['status']=='pending_human_review'
        generations=[call for call in backend.calls if call['schema']=='Content']
        assert len(generations)==2
        assert any('origin cue' in issue['fix'] for issue in generations[1]['payload']['issues'])
        assert text not in version['content']['paragraphs']
    finally:
        engine.store.close()
    assert not list(Path(settings.accepted_dir).rglob('*.pdf'))


@pytest.mark.parametrize('text',[
    'These are samples of resin collected from the cabinet.',
    'This is a synthetic sample of resin.',
    'The reading room is reserved for training purposes.',
    'This is a training room beside the archive.',
])
def test_material_and_activity_descriptions_are_not_artifact_origin_assertions(text):
    assert not cue_in_text(text)
    validate_presentation_html('<p>'+text+'</p>')
