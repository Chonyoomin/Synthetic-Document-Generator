from activity_helpers import fill_activity
import json
from pathlib import Path

import pytest

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Request, parse_category_request
from synthdoc.fixtures import generate_identity
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import ArtifactWorkflow
from synthdoc.personas import plan_turns
from synthdoc.routing import Result
from test_contracts import settings_data
from test_new_workflow import fixture_renderer


def people():
    return [generate_identity(index, seed=2).model_dump() for index in (1, 2)]


@pytest.mark.parametrize('count', [None, {'minimum': 1, 'maximum': 1}, {'minimum': 12, 'maximum': 12}, {'minimum': 3, 'maximum': 7}])
def test_messaging_defaults_and_explicit_bounds_survive_serialization(count):
    request = parse_category_request(dict(category='messaging', prompt='Archive chat', message_count=count))
    assert request.message_count.model_dump() == (count or {'minimum': 8, 'maximum': 8})
    assert parse_category_request(json.loads(request.model_dump_json())) == request
    assert Request(category='document', prompt='Archive notes').message_count is None
    assert Request(category='social_media', prompt='Archive post').message_count is None


@pytest.mark.parametrize('count', [None, {'minimum': 12, 'maximum': 12}, {'minimum': 3, 'maximum': 7}])
def test_intent_defaults_only_unspecified_message_bounds(tmp_path, count):
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging', message_count=count))
    prompt = 'Archive chat' if count is None else 'An archive chat with twelve messages' if count['minimum'] == 12 else 'An archive chat with three to seven messages'
    plan = IntentAgent(Settings.model_validate(settings_data(tmp_path)), backend).plan(prompt)
    assert plan['request']['message_count'] == (count or {'minimum': 8, 'maximum': 8})
    assert plan['request_fields']['message_count'] == plan['request']['message_count']
    assert plan['request']['visual_parameters']['height'] >= 844


def test_intent_uses_native_phone_height_for_new_mobile_counts(tmp_path):
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging', request_version=1, visual_parameters={'theme':'dark'}))
    plan = IntentAgent(Settings.model_validate(settings_data(tmp_path)), backend).plan('A dark archive chat')
    assert plan['request']['request_version']==2
    assert plan['request']['visual_parameters']['height']==852
    assert plan['request']['visual_parameters']['theme']=='dark'
    assert plan['request']['message_count']==dict(minimum=8,maximum=8)


def test_intent_rejects_explicit_nonprofile_height_instead_of_resizing(tmp_path):
    backend = FakeBackend()
    backend.responses['IntentSlots'].extend([dict(category='messaging',request_version=1,visual_parameters={'height':900,'theme':'dark'})]*2)
    with pytest.raises(ValueError,match='dimensions must match a phone profile'):
        IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan('A dark archive chat at height 900')


def test_explicit_range_counts_vary_reproducibly_per_artifact_and_seed():
    request = Request(category='messaging', prompt='Archive chat', message_count=dict(minimum=1, maximum=10))
    plans = [plan_turns(request, people(), {}, index, seed=7, job_id='JOB_COUNTS') for index in range(1, 41)]
    assert {plan['bubble_count'] for plan in plans} == set(range(1, 11))
    assert plans == [plan_turns(request, people(), {}, index, seed=7, job_id='JOB_COUNTS') for index in range(1, 41)]
    assert plans != [plan_turns(request, people(), {}, index, seed=8, job_id='JOB_COUNTS') for index in range(1, 41)]
    assert all(sum(turn['bubble_count'] for turn in plan['turns']) == plan['bubble_count'] for plan in plans)


@pytest.mark.parametrize('count', [1, 12, 20, 21, 1001])
def test_explicit_counts_never_vary(count):
    request = Request(category='messaging', prompt='Archive chat', message_count=dict(minimum=count, maximum=count))
    assert {plan_turns(request, people(), {}, index, seed=index)['bubble_count'] for index in range(1, 20)} == {count}


def test_explicit_range_respects_required_speakers_and_other_categories_stay_unchanged():
    request = Request(category='messaging', prompt='Archive group', participants=dict(minimum=2, maximum=2),
                      message_count=dict(minimum=1, maximum=6))
    counts = {plan_turns(request, people(), {}, index)['bubble_count'] for index in range(1, 40)}
    assert counts == set(range(2, 7))
    other = Request(category='customer_service', prompt='Support chat', message_count=dict(minimum=1, maximum=6))
    assert plan_turns(other, people(), {}, 1)['bubble_count'] == 6


def test_messaging_word_defaults_are_concise_without_changing_explicit_lengths_or_other_categories():
    assert Request(category='messaging', prompt='Archive chat').target_words == 120
    assert Request(category='messaging', platform='slack', prompt='Archive chat', visual_parameters={'surface': 'desktop_app'}).target_words == 150
    assert Request(category='messaging', prompt='Archive chat', target_words=800).target_words == 800
    assert Request(category='document', prompt='Archive prose').target_words == 800


def test_structured_messaging_sizes_only_omitted_mobile_height():
    request = Request(category='messaging', prompt='Archive chat')
    assert request.visual_parameters.height == 1040 and request.visual_parameters.width == 390
    assert type(request).model_validate_json(request.model_dump_json()) == request
    assert Request(category='messaging', prompt='Archive chat', visual_parameters={'theme': 'dark'}).visual_parameters.height == 1040
    assert Request(category='messaging', prompt='Archive chat', visual_parameters={'height': 900}).visual_parameters.height == 900
    assert Request(category='messaging', prompt='Archive chat', visual_parameters={'surface': 'desktop_app'}, platform='discord').visual_parameters.height == 900
    assert Request(category='social_media', prompt='Archive post').visual_parameters.height == 844


class CountBackend(FakeBackend):
    def __init__(self, wrong_first=False):
        super().__init__()
        self.wrong_first = wrong_first
        self.generations = []
        self.reviews = []

    def invoke(self, spec, effort, schema, messages, output_tokens):
        payload = json.loads(messages[-1]['content'])
        if schema.__name__ == 'QualityReport':
            self.reviews.append(payload)
        if schema.__name__ != 'Content':
            return super().invoke(spec, effort, schema, messages, output_tokens)
        self.generations.append(payload)
        speakers = [turn['identity_id'] for turn in payload['turn_plan']['turns'] for _ in range(turn['bubble_count'])]
        if self.wrong_first and len(self.generations) == 1:
            speakers = speakers + speakers[:1] if len(speakers) < payload['request']['message_count']['maximum'] else speakers[:-1]
        vocabulary = 'amber books cedar desk elm fern grove hall iris juniper key lamp maple north oak paper quill room shelf table urn vine willow yard'.split()
        count = len(speakers)
        words = payload['request']['target_words']
        content = dict(title='Archive chat', paragraphs=[], messages=[
            dict(sender=sender, text=' '.join(vocabulary[index::count]) if words == 24 else ' '.join([vocabulary[index % len(vocabulary)]] * (words // count + (index < words % count))),
                 timestamp=f'2026-11-25T18:{index:02d}:00') for index, sender in enumerate(speakers)])
        return Result(fill_activity(content,payload), self.usage)


@pytest.mark.parametrize('one_sided', [False, True])
def test_one_message_uses_two_identities_without_requiring_two_senders(tmp_path, one_sided):
    backend = CountBackend()
    request = Request(category='messaging', prompt='One-sided archive chat' if one_sided else 'Archive chat',
                      job_id='JOB_SINGLE', target_words=24, output_formats=['png'], message_count=dict(minimum=1, maximum=1))
    result = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend, fixture_renderer).run(request, require_human_review=True)
    assert result['status'] == 'pending_human_review', result['findings']
    assert len(result['identities']) == 2 and len(result['content']['messages']) == 1
    assert result['turn_plan']['bubble_count'] == 1


def test_selected_count_is_enforced_and_stable_during_repairs_and_revision(tmp_path):
    backend = CountBackend(wrong_first=True)
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend, fixture_renderer)
    request = Request(category='messaging', prompt='Archive chat', job_id='JOB_REPAIR_COUNT', target_words=24,
                      output_formats=['png'], message_count=dict(minimum=3, maximum=7))
    result = workflow.run(request, seed=5, require_human_review=True)
    assert result['status'] == 'pending_human_review', result['findings']
    assert result['attempts'] == 2
    assert any(item['criterion'] == 'message_count' for item in result['corrections'][0]['findings'])
    selected = result['turn_plan']['bubble_count']
    assert len(result['content']['messages']) == selected
    assert all(item['turn_plan']['bubble_count'] == selected for item in backend.generations + backend.reviews)
    accepted = workflow.decide_artifact(result['job_id'], result['artifact_id'], 'accept')
    original_record = Path(result['ground_truth_path']).read_bytes()
    original_bytes = Path(accepted['artifacts'][0]['path']).read_bytes()
    revised = workflow.revise_artifact(result['job_id'], result['artifact_id'], 'Keep the subject and make the tone clear')
    assert revised['status'] == 'pending_human_review', revised['findings']
    assert revised['turn_plan']['bubble_count'] == selected
    assert Path(result['ground_truth_path']).read_bytes() == original_record
    assert Path(accepted['artifacts'][0]['path']).read_bytes() == original_bytes


def test_missing_second_planned_speaker_requires_repair(tmp_path):
    class OneSpeakerFirst(CountBackend):
        def invoke(self, spec, effort, schema, messages, output_tokens):
            result = super().invoke(spec, effort, schema, messages, output_tokens)
            if schema.__name__ == 'Content' and len(self.generations) == 1:
                for message in result.data['messages']:
                    message['sender'] = result.data['messages'][0]['sender']
            return result

    backend = OneSpeakerFirst()
    result = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend, fixture_renderer).run(
        Request(category='messaging', prompt='Archive chat', job_id='JOB_TWO_VOICES', target_words=24,
                message_count=dict(minimum=2, maximum=2), output_formats=['png']), require_human_review=True)
    assert result['status'] == 'pending_human_review', result['findings']
    assert result['attempts'] == 2
    assert any(item['criterion'] == 'participants' for item in result['corrections'][0]['findings'])
    assert len({message['sender'] for message in result['content']['messages']}) == 2


def test_impossible_active_participant_count_fails_before_generation_but_recipient_pool_is_allowed(tmp_path):
    backend = CountBackend()
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend, fixture_renderer)
    with pytest.raises(ValueError, match='active participants'):
        workflow.run(dict(category='messaging', prompt='Archive group', participants=dict(minimum=11, maximum=11)))
    assert backend.calls == [] and backend.generations == []
    request = Request(category='messaging', prompt='Unanswered archive message', participants=dict(minimum=2, maximum=2),
                      message_count=dict(minimum=1, maximum=1), target_words=24, output_formats=['png'])
    result = workflow.run(request, require_human_review=True)
    assert result['status'] == 'pending_human_review', result['findings']


def test_legacy_null_message_bounds_resume_and_accept_without_rewriting_content(tmp_path):
    backend = CountBackend()
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend, fixture_renderer)
    request = Request(category='messaging', prompt='Archive chat', job_id='JOB_LEGACY_COUNT', target_words=24, output_formats=['png'])
    result = workflow.run(request, require_human_review=True)
    assert result['status'] == 'pending_human_review', result['findings']
    record = Path(result['ground_truth_path'])
    legacy = json.loads(record.read_text())
    legacy['request']['message_count'] = None
    record.write_text(json.dumps(legacy))
    original_record = record.read_bytes()
    original_bytes = Path(result['artifacts'][0]['path']).read_bytes()
    resumed = workflow.run(request, require_human_review=True)
    assert resumed['status'] == 'pending_human_review' and resumed['request']['message_count'] is None
    assert record.read_bytes() == original_record
    accepted = workflow.decide_artifact(result['job_id'], result['artifact_id'], 'accept')
    assert accepted['request']['message_count'] is None
    assert Path(accepted['artifacts'][0]['path']).read_bytes() == original_bytes
    assert workflow.decide_artifact(result['job_id'], result['artifact_id'], 'accept') == accepted


def test_batch_selects_per_artifact_counts_and_one_sided_plans_keep_one_sender(tmp_path):
    backend = CountBackend()
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend, fixture_renderer)
    results = workflow.run_batch(Request(category='messaging', prompt='One-sided archive notes without replies',
                                          job_id='JOB_COUNT_BATCH', quantity=4, target_words=24, output_formats=['png']),
                                 seed=5, require_human_review=True)
    counts = []
    for result in results:
        assert result['status'] == 'pending_human_review', result['findings']
        selected = result['turn_plan']['bubble_count']
        counts.append(selected)
        assert selected == 8 and len(result['content']['messages']) == selected
        assert len(result['identities']) == 2
        assert len({message['sender'] for message in result['content']['messages']}) == 1
    assert counts == [8, 8, 8, 8]


def test_legacy_revision_preserves_twelve_messages_and_original_accepted_record(tmp_path):
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), CountBackend(), fixture_renderer)
    request = Request(category='messaging', prompt='Archive chat', job_id='JOB_LEGACY_TWELVE', target_words=24,
                      message_count=dict(minimum=12, maximum=12), output_formats=['png'])
    result = workflow.run(request, require_human_review=True)
    assert result['status'] == 'pending_human_review', result['findings']
    record = Path(result['ground_truth_path'])
    legacy = json.loads(record.read_text())
    legacy['request']['message_count'] = None
    legacy['turn_plan']['bubble_count'] = None
    record.write_text(json.dumps(legacy))
    accepted = workflow.decide_artifact(result['job_id'], result['artifact_id'], 'accept')
    original = record.read_bytes()
    revised = workflow.revise_artifact(result['job_id'], result['artifact_id'], 'Keep the conversation concise')
    assert revised['status'] == 'pending_human_review', revised['findings']
    assert revised['turn_plan']['bubble_count'] == len(revised['content']['messages']) == 12
    assert record.read_bytes() == original
    assert accepted['request']['message_count'] is None


def test_legacy_twelve_participant_record_can_resume_and_receive_decision(tmp_path):
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), CountBackend(), fixture_renderer)
    result = workflow.run(Request(category='messaging', prompt='Archive group', job_id='JOB_OLD_GROUP', target_words=24,
                                  participants=dict(minimum=12, maximum=12), message_count=dict(minimum=12, maximum=12),
                                  output_formats=['png']), require_human_review=True)
    assert result['status'] == 'pending_human_review', result['findings']
    record = Path(result['ground_truth_path'])
    legacy = json.loads(record.read_text())
    legacy['request']['message_count'] = None
    record.write_text(json.dumps(legacy))
    before = record.read_bytes()
    pixels = Path(result['artifacts'][0]['path']).read_bytes()
    assert workflow.run(legacy['request'])['status'] == 'pending_human_review'
    assert record.read_bytes() == before
    accepted = workflow.decide_artifact(result['job_id'], result['artifact_id'], 'accept')
    assert accepted['request']['message_count'] is None
    assert Path(accepted['artifacts'][0]['path']).read_bytes() == pixels
    assert workflow.decide_artifact(result['job_id'], result['artifact_id'], 'accept') == accepted


@pytest.mark.parametrize('feedback,expected', [
    ('Make the tone clearer', (7, 7)), ('Use exactly twelve messages', (12, 12)), ('Use three to five messages', (3, 5)),
    ('Do not use twelve messages; keep the current seven', (7, 7)),
])
def test_legacy_range_revision_keeps_selected_count_unless_count_change_is_requested(tmp_path, feedback, expected):
    workflow = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), CountBackend(), fixture_renderer)
    result = workflow.run(Request(category='messaging', prompt='Archive chat', job_id='JOB_OLD_RANGE', target_words=24,
                                  message_count=dict(minimum=7, maximum=7), output_formats=['png']), require_human_review=True)
    assert result['status'] == 'pending_human_review', result['findings']
    record = Path(result['ground_truth_path'])
    legacy = json.loads(record.read_text())
    legacy['request']['message_count'] = dict(minimum=3, maximum=7)
    record.write_text(json.dumps(legacy))
    before = record.read_bytes()
    revised = workflow.revise_artifact(result['job_id'], result['artifact_id'], feedback)
    assert revised['status'] == 'pending_human_review', revised['findings']
    assert expected[0] <= revised['turn_plan']['bubble_count'] <= expected[1]
    assert len(revised['content']['messages']) == revised['turn_plan']['bubble_count']
    assert record.read_bytes() == before
    if expected == (7, 7):
        assert revised['request']['message_count'] == dict(minimum=3, maximum=7)


@pytest.mark.parametrize('count', [None, 1, 10])
@pytest.mark.parametrize('entry_point', ['intent', 'structured'])
def test_real_chromium_canvas_preserves_selected_bubbles(tmp_path, count, entry_point):
    backend = CountBackend()
    bounds = None if count is None else dict(minimum=count, maximum=count)
    prompt = 'An archive chat' if count is None else f'An archive chat with {count} messages'
    backend.responses['IntentSlots'].append(dict(category='messaging', request_version=1, message_count=bounds))
    settings = Settings.model_validate(settings_data(tmp_path))
    request = IntentAgent(settings, backend).plan(prompt)['request'] if entry_point == 'intent' else dict(
        category='messaging', prompt=prompt, message_count=bounds)
    count = count or 8
    result = ArtifactWorkflow(settings, backend).run(request, require_human_review=True)
    assert result['status'] == 'pending_human_review', result['error'] or result['findings']
    assert len(result['content']['messages']) == result['turn_plan']['bubble_count'] == count
    assert len({message['sender'] for message in result['content']['messages']}) == min(count, 2)
    assert Path(result['artifacts'][0]['path']).read_bytes().startswith(b'\x89PNG\r\n\x1a\n')


def test_unanswered_questions_do_not_turn_a_two_speaker_chat_into_one_sided(tmp_path):
    backend=CountBackend()
    workflow=ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)),backend,fixture_renderer)
    request=Request(category='messaging',prompt='An archive chat discussing unanswered questions.',participants=dict(minimum=2,maximum=2),
                    message_count=dict(minimum=2,maximum=2),target_words=24,output_formats=['png'])
    result=workflow.run(request,require_human_review=True)
    assert result['status']=='pending_human_review',result['findings']
    assert len({message['sender'] for message in result['content']['messages']})==2
    assert len(result['turn_plan']['turns'])==2
