from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.engine import Engine
from test_contracts import settings_data


def test_new_pdf_run_saves_policy_two_without_showing_internal_topic(tmp_path):
    engine = Engine(Settings.model_validate(settings_data(tmp_path)), FakeBackend(), renderer=False)
    run_id = engine.submit(Request(topic='A fictional story', target_words=80))
    result = engine.execute(run_id)
    assert result['run']['request']['presentation_policy_version'] == 2
    assert result['documents'][0]['status'] == 'review_passed'
    assert result['documents'][0]['content']['presentation_policy_version'] == 2


def test_new_pdf_generation_rejects_visible_origin_cue_before_render(tmp_path):
    backend = FakeBackend()
    backend.responses['Content'].append(dict(title='Example document', paragraphs=['ordinary prose']))
    engine = Engine(Settings.model_validate(settings_data(tmp_path)), backend, renderer=False)
    run_id = engine.submit(Request(topic='An invented archive', target_words=2))
    result = engine.execute(run_id)
    version = result['documents'][0]
    assert version['status'] == 'failed'
    assert version['issues'][0]['criterion'] == 'execution'
    assert 'origin cue' in version['issues'][0]['fix']
    assert version.get('pdf_path') is None

