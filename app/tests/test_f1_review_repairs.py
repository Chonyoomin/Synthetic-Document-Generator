from pathlib import Path

import pytest

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Request, WebAddress
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.presentation_policy import cue_in_text, validate_presentation_html, validate_requested_presentation
from synthdoc.rendering import TemplateRegistry, render_local
from synthdoc.web_addresses import desktop_address, desktop_address_v2, validate_path_v2, webpage_address, webpage_address_v2
from test_contracts import settings_data


DISCLAIMERS=['This document is synthetic.','This report is fictional.','For training use only.','For demonstration purposes only.','For training only.']


@pytest.mark.parametrize('text',DISCLAIMERS)
def test_documented_origin_disclaimers_reject_visible_and_metadata_text(text,tmp_path):
    assert cue_in_text(text)
    for html in ['<p>'+text+'</p>','<meta name="description" content="'+text+'">','<div aria-label="'+text+'">Archive notes</div>']:
        with pytest.raises(ValueError,match='origin cue'):
            validate_presentation_html(html)
    content=dict(title='Archive Notes',paragraphs=[text],presentation_policy_version=2)
    with pytest.raises(ValueError,match='origin cue'):
        TemplateRegistry().render_html(content,'document')
    with pytest.raises(ValueError,match='origin cue'):
        render_local(content,'document',tmp_path/'notes.pdf',output_format='pdf',native_library_dir=str(Path('.runtime/pdf/lib').resolve()))
    assert not (tmp_path/'notes.pdf').exists()


@pytest.mark.parametrize('prompt',[
    'Use "Example" as the document title.',
    'Use Example as the document title.',
    'Write an archive note titled "Example".',
    'Title: Example. Write an archive note.',
    'Display "Example" in the body.',
    'Body: This document is synthetic.',
    'Write "For training use only." below the heading.',
])
def test_explicit_literal_cue_instructions_fail_before_generation(prompt,tmp_path):
    request=Request(category='document',prompt=prompt)
    with pytest.raises(ValueError,match='visible text'):
        validate_requested_presentation(request)
    backend=FakeBackend()
    with pytest.raises(ValueError,match='visible text'):
        ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)),backend).run(request)
    assert backend.calls==[]
    assert not list(tmp_path.rglob('*.pdf'))


@pytest.mark.parametrize('text',[
    'The sample was collected during the training session.',
    'This material is synthetic resin.',
    'The training room is reserved for the curator.',
    'The demonstration describes an archive preservation method.',
])
def test_legitimate_in_world_material_and_training_prose_stays_valid(text):
    assert not cue_in_text(text)
    validate_presentation_html('<p>'+text+'</p>')
    validate_requested_presentation(Request(topic='A fictional story',prompt='Write an example of an archive note.'))


def test_generated_disclaimer_requires_revision_before_actual_browser_output(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    page=dict(title='Archive Notes',webpage=dict(site_name='Atrium Notes',host='model.example',navigation=['Home']))
    backend.responses['Content'].extend([dict(page,paragraphs=DISCLAIMERS),dict(page,paragraphs=['The reading room opens soon.'])])
    result=ArtifactWorkflow(settings,backend).run(Request(category='webpage',platform='article',prompt='Archive note',target_words=5),require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error')
    assert result['attempts']==2
    assert result['content']['paragraphs']==['The reading room opens soon.']
    assert any(finding['criterion']=='self_reference' for correction in result['corrections'] for finding in correction['findings'])
    assert Path(result['artifacts'][0]['path']).exists()


@pytest.mark.parametrize('token',['test','test123','example','example2','invalid','localhost','fake','sample','fixture','training','generated','000001','user12345'])
def test_version_two_paths_reject_reserved_and_serial_segments(token):
    path='/articles/'+token
    with pytest.raises(ValueError,match='path'):
        validate_path_v2(path)
    with pytest.raises(ValueError,match='path'):
        webpage_address_v2('Atrium Notes',token,'article',path=path)
    assert webpage_address('Atrium Notes',token,'article',path=path)['path']==path


@pytest.mark.parametrize('category,platform',[('social_media','reddit'),('social_media','instagram'),('social_media','x'),('video_platform','youtube_comments'),('video_platform','livestream_chat'),('messaging','discord'),('email','gmail')])
@pytest.mark.parametrize('field',['context','title'])
def test_platform_address_context_cannot_hide_cues_behind_a_derived_path(category,platform,field):
    values=dict(context='Archive Circle',title='Reading Plans')
    values[field]='Test'
    with pytest.raises(ValueError,match='path'):
        desktop_address_v2(category,platform,**values)
    assert desktop_address(category,platform,**values)['url_derivation_version']==1


def test_explicit_reserved_page_path_rejected_before_any_model_or_render(tmp_path):
    backend=FakeBackend()
    rendered=[]
    request=Request(category='webpage',platform='article',prompt='Title: Test',site_name='Atrium Notes',site_host='atrium-notes.net',page_path='/articles/test')
    with pytest.raises(ValueError,match='path'):
        ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)),backend,lambda *args,**kwargs:rendered.append(True)).run(request)
    assert not backend.calls and not rendered and not list(tmp_path.rglob('*.png'))


def test_generated_reserved_path_fails_without_rendering_or_silent_rewrite(tmp_path):
    backend=FakeBackend()
    settings=Settings.model_validate(settings_data(tmp_path))
    backend.responses['Content'].extend([dict(title='Test',paragraphs=['The room opens soon.'],webpage=dict(site_name='Atrium Notes',host='model.example',navigation=['Home']))]*settings.limits.attempts)
    rendered=[]
    result=ArtifactWorkflow(settings,backend,lambda *args,**kwargs:rendered.append(True)).run(Request(category='webpage',platform='article',prompt='Archive note'))
    assert result['status']=='quarantined'
    assert result['attempts']==settings.limits.attempts
    assert result['findings'][0]['criterion']=='address'
    assert all(correction['source']['title']=='Test' for correction in result['corrections'])
    assert not rendered and not list(tmp_path.rglob('*.png'))


def test_versioned_metadata_cannot_bypass_path_validation():
    value=webpage_address_v2('Atrium Notes','Reading Plans','article')
    value.update(path='/articles/test',address=value['host']+'/articles/test')
    with pytest.raises(ValueError,match='path'):
        WebAddress.model_validate(value)


def test_path_word_fragments_and_calendar_years_are_not_serial_placeholders():
    assert validate_path_v2('/articles/latest-contest-2026')=='/articles/latest-contest-2026'
