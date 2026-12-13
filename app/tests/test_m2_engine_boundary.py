import pytest

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.engine import Engine
from test_contracts import settings_data


def messaging_request():
    return Request(category='messaging',platform='discord',prompt='Archive chat',
                   message_count=dict(minimum=21,maximum=21),target_words=24,
                   visual_parameters=dict(surface='desktop_app'),output_formats=['png'])


def engine_at(tmp_path):
    backend=FakeBackend()
    rendered=[]
    engine=Engine(Settings.model_validate(settings_data(tmp_path)),backend,
                  renderer=lambda *args:rendered.append(args))
    return engine,backend,rendered


def test_submit_rejects_ungated_messaging_before_run_or_model(tmp_path):
    engine,backend,rendered=engine_at(tmp_path)
    for count in (8,20,21):
        request=messaging_request().model_copy(update={'message_count':messaging_request().message_count.model_copy(update={'minimum':count,'maximum':count})})
        with pytest.raises(ValueError,match='ArtifactWorkflow.*confirmation gate'):
            engine.submit(request)
    assert engine.store.db.execute('SELECT COUNT(*) FROM runs').fetchone()[0]==0
    assert backend.calls==[] and rendered==[]


def test_execute_rejects_legacy_ungated_messaging_before_plan_and_render(tmp_path):
    engine,backend,rendered=engine_at(tmp_path)
    request=messaging_request()
    run=engine.store.create_run(request.model_dump(),engine.settings.model_dump())
    version=engine.store.create_version(run['id'])
    before=engine.store.version(version['document_id'],1)
    with pytest.raises(ValueError,match='ArtifactWorkflow.*confirmation gate'):
        engine.execute(run['id'])
    assert engine.store.version(version['document_id'],1)==before
    assert engine.store.run(run['id'])==run
    assert backend.calls==[] and rendered==[]


def test_completed_historical_messaging_run_remains_inspectable_without_work(tmp_path):
    engine,backend,rendered=engine_at(tmp_path)
    request=messaging_request()
    run=engine.store.create_run(request.model_dump(),engine.settings.model_dump())
    version=engine.store.create_version(run['id'])
    engine.store.update_version(version['document_id'],1,status='accepted',phase='rendered',
                                decision=dict(action='accept',hashes=dict(png='saved')))
    engine.store.update_run(run['id'],status='accepted')
    result=engine.execute(run['id'])
    assert result['documents'][0]['status']=='accepted'
    assert result['documents'][0]['decision']['hashes']==dict(png='saved')
    assert backend.calls==[] and rendered==[]


def test_ordinary_document_engine_generation_is_unchanged(tmp_path):
    engine,backend,_=engine_at(tmp_path)
    engine.renderer=None
    run_id=engine.submit(Request(topic='Invented archive note',target_words=80))
    result=engine.execute(run_id)
    assert result['run']['status']=='generation_complete'
    assert result['documents'][0]['status']=='review_passed'
    assert [call['schema'] for call in backend.calls]==['Plan','Content','QualityReport']
