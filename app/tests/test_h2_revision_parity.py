import copy
import json
from pathlib import Path

import pytest
import yaml

from helpers import FakeBackend
from synthdoc.config import Settings, load_request
from synthdoc.contracts import Request
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.web_addresses import slug
from test_contracts import settings_data


def page(title='Reading Room Plans'):
    return dict(title=title,paragraphs=['The room opens soon.'],webpage=dict(site_name='Model Site',host='model.example',navigation=['Home']))


def requested(**updates):
    return Request(category='webpage',platform='article',prompt='Reading Room Plans for Atrium Notes',target_words=4,
                   output_formats=['png'],site_name='Atrium Notes',site_host='notes.atrium.org',
                   identity_handles={'author':'quietmoss7'},**updates)


def setup(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path))
    settings.evaluation.semantic_sample_rate=0
    backend=FakeBackend()
    return ArtifactWorkflow(settings,backend),backend


def test_prompted_and_structured_handles_site_host_path_match_through_workflow(tmp_path):
    settings=Settings.model_validate(settings_data(tmp_path/'intent'))
    backend=FakeBackend()
    slots=dict(category='webpage',platform='article',target_words=4,site_name='Atrium Notes',site_host='notes.atrium.org',
               page_path='/articles/reading-room-plans',identity_handles={'author':'@quietmoss7'})
    backend.responses['IntentSlots'].append(slots)
    prompt='Create a desktop article titled Reading Room Plans for Atrium Notes at notes.atrium.org/articles/reading-room-plans by @quietmoss7.'
    plan=IntentAgent(settings,backend).plan(prompt)
    path=tmp_path/'request.yaml'
    path.write_text(yaml.safe_dump(dict(slots,prompt=prompt,presentation_policy_version=2)))
    structured=load_request(path)
    interpreted=Request.model_validate(plan['request'])
    assert interpreted.model_dump()==structured.model_dump()
    results=[]
    for name,request in [('prompt',interpreted),('structured',structured)]:
        workflow,writer=setup(tmp_path/name)
        writer.responses['Content'].append(page())
        result=workflow.run(request.model_copy(update={'job_id':'JOB_ADDRESS_PARITY'}),seed=5,require_human_review=True)
        assert result['status']=='pending_human_review',result.get('error')
        assert result['artifacts'][0]['web_address']==result['web_address']==result['content']['web_address']
        assert result['web_address']['address']=='notes.atrium.org/articles/reading-room-plans'
        assert result['identity']['handle']=='quietmoss7'
        results.append(result)
    assert results[0]['identities']==results[1]['identities']
    assert results[0]['web_address']==results[1]['web_address']
    assert results[0]['artifacts'][0]['sha256']==results[1]['artifacts'][0]['sha256']


def test_explicit_handle_and_title_revision_keeps_accepted_record_image_and_decision_bytes(tmp_path):
    workflow,backend=setup(tmp_path)
    backend.responses['Content'].extend([page(),page(),page()])
    original=workflow.run(requested(job_id='JOB_ADDRESS_REVISION',page_path='/articles/reading-room-plans'),require_human_review=True)
    assert original['status']=='pending_human_review',original.get('error')
    accepted=workflow.decide_artifact(original['job_id'],original['artifact_id'],'accept')
    record_path=Path(accepted['ground_truth_path'])
    record_before=record_path.read_bytes()
    original_path=Path(original['artifacts'][0]['path'])
    accepted_path=Path(accepted['artifacts'][0]['path'])
    bytes_before={path:path.read_bytes() for path in (original_path,accepted_path)}
    decision_before=json.dumps(accepted['decision'],sort_keys=True)
    revised=workflow.revise_artifact(accepted['job_id'],accepted['artifact_id'],'Use the new author account and title; preserve the body.',
                                     identity_handles={'speaker_1':'@paperfern8'},title='Evening Reading Plans')
    assert revised['status']=='pending_human_review',revised.get('error')
    assert revised['artifact_id']!=accepted['artifact_id']
    assert revised['identity']['identity_id']==accepted['identity']['identity_id']
    assert revised['identity']['handle']=='paperfern8'
    assert revised['identity']['email']==accepted['identity']['email']
    assert revised['content']['title']=='Evening Reading Plans'
    assert revised['web_address']['address']=='notes.atrium.org/articles/evening-reading-plans'
    assert revised['artifacts'][0]['web_address']==revised['web_address']
    assert record_path.read_bytes()==record_before
    assert all(path.read_bytes()==expected for path,expected in bytes_before.items())
    assert json.dumps(json.loads(record_path.read_text())['decision'],sort_keys=True)==decision_before
    tone=workflow.revise_artifact(revised['job_id'],revised['artifact_id'],'Keep the title and accounts; adjust tone slightly.')
    assert tone['status']=='pending_human_review',tone.get('error')
    assert tone['identity']['handle']=='paperfern8'
    assert tone['web_address']['host']==accepted['web_address']['host']
    assert record_path.read_bytes()==record_before


def test_long_valid_title_gets_bounded_address_without_changing_visible_title(tmp_path):
    workflow,backend=setup(tmp_path)
    title='Reading Room Plans for the Archive Circle and the Evening Catalogue Discussion Session'
    backend.responses['Content'].append(page(title))
    result=workflow.run(requested(),require_human_review=True)
    assert result['status']=='pending_human_review',result.get('error')
    assert result['content']['title']==title
    assert result['web_address']['path']=='/articles/'+slug(title)
    assert len(result['web_address']['title_slug'])<=64
    assert result['artifacts'][0]['web_address']==result['web_address']


def test_revision_cli_exposes_typed_handle_and_title_controls():
    from synthdoc.__main__ import parser
    args=parser().parse_args(['revise-artifact','JOB_ADDRESS','ART_000001','--feedback','Keep the body',
                              '--identity-handle','author=@quietmoss7','--title','Evening Reading Plans'])
    assert args.identity_handle==['author=@quietmoss7'] and args.title=='Evening Reading Plans'


@pytest.mark.parametrize('fields,prompt',[(dict(site_host='invented.org'),'Create an article for Atrium Notes.'),
                                        (dict(page_path='/articles/unrequested'),'Create an article for Atrium Notes.')])
def test_intent_rejects_unrequested_site_or_path(tmp_path,fields,prompt):
    backend=FakeBackend()
    backend.responses['IntentSlots'].extend([dict(category='webpage',platform='article',**fields)]*2)
    with pytest.raises(ValueError,match='explicitly present'):
        IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)


def test_legacy_reserved_host_spelling_remains_parseable_without_address_migration():
    from synthdoc.contracts import Content
    raw=page()
    raw['webpage']['host']='notes--west.atrium.example'
    parsed=Content.model_validate(raw).model_dump()
    assert parsed['webpage']['host']=='notes--west.atrium.example'
    assert 'path' not in parsed['webpage'] and 'web_address' not in parsed
