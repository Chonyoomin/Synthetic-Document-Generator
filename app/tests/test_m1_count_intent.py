import pytest

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Request
from synthdoc.intent_agent import IntentAgent
from synthdoc.message_count_intent import explicit_message_count
from test_contracts import settings_data


@pytest.mark.parametrize('phrase,count',[
    ('8 exchanges',8),('eight total exchanges',8),('eight turns',8),
    ('12 texts',12),('20 bubbles',20),('21 messages',21),
    ('twenty-one messages',21),('one hundred messages',100),('1,000 messages',1000),
    ('12-message chat',12),('twelve-message chat',12),
    ('8 back-and-forth pairs',16),('eight back and forth pairs',16),
])
def test_explicit_visible_item_counts_and_structured_parity(phrase,count):
    prompt='Create a two-sided archive chat with '+phrase
    expected=dict(minimum=count,maximum=count)
    assert explicit_message_count(prompt)==expected
    assert Request(category='messaging',prompt=prompt).message_count.model_dump()==expected


@pytest.mark.parametrize('phrase,expected',[
    ('3 to 7 messages',dict(minimum=3,maximum=7)),
    ('between three and seven texts',dict(minimum=3,maximum=7)),
    ('20-21 messages',dict(minimum=20,maximum=21)),
    ('1,000 to 2,000 messages',dict(minimum=1000,maximum=2000)),
    ('1,000-2,000 messages',dict(minimum=1000,maximum=2000)),
    ('1,234-2,345 messages',dict(minimum=1234,maximum=2345)),
    ('2 to 4 back-and-forth pairs',dict(minimum=4,maximum=8)),
])
def test_explicit_ranges_preserve_requested_bounds(phrase,expected):
    assert explicit_message_count('An archive chat with '+phrase)==expected


@pytest.mark.parametrize('phrase,issue',[
    ('8 pairs','Ambiguous'),('0 messages','positive'),('7 to 3 messages','maximum'),
    ('8 messages and 12 bubbles','Conflicting'),
    ('1.5 messages','whole number'),('1.5 to 3 messages','whole number'),
    ('3 to 4.5 messages','whole number'),('.5 messages','whole number'),
    ('.5-message chat','whole number'),('-3 messages','positive'),
    ('1,23 messages','malformed comma'),('1,234,56 messages','malformed comma'),
    ('1,23-2,345 messages','malformed comma'),('1,234-2,34 messages','malformed comma'),
    ('zero messages','positive'),('zero to three messages','positive'),
    ('minus three messages','positive'),('negative 3 messages','positive'),
    ('minus three to five messages','positive'),
    ('one-sided chat with 4 back-and-forth pairs','two-sided'),
    ('group chat with 4 back-and-forth pairs','two-sided'),
    ('a chat among three friends with 4 back-and-forth pairs','two-sided'),
    ('10-person chat with 4 back-and-forth pairs','two-sided'),
    ('group of ten with 4 back-and-forth pairs','two-sided'),
    ('a chat among twelve friends with 4 back-and-forth pairs','two-sided'),
])
def test_ambiguous_or_invalid_counts_fail_before_intent(phrase,issue):
    with pytest.raises(ValueError,match=issue):
        explicit_message_count(phrase)


def test_pair_participant_conflict_and_unanswered_topic():
    with pytest.raises(ValueError,match='exactly two'):
        explicit_message_count('8 back-and-forth pairs',{'minimum':3,'maximum':3})
    assert explicit_message_count('8 back-and-forth pairs about unanswered questions')==dict(minimum=16,maximum=16)
    for phrase in ('two-person chat','2 people','group of two','group chat with 2 participants'):
        assert explicit_message_count(phrase+' with 4 back-and-forth pairs')==dict(minimum=8,maximum=8)


def test_revision_uses_new_count_and_ignores_negated_old_count():
    assert explicit_message_count('Change from 8 to 12 messages',revision=True)==dict(minimum=12,maximum=12)
    assert explicit_message_count('Change this to a 12-message chat',revision=True)==dict(minimum=12,maximum=12)
    assert explicit_message_count('Use twelve total exchanges instead of 8 messages',revision=True)==dict(minimum=12,maximum=12)
    assert explicit_message_count('Use twenty turns',revision=True)==dict(minimum=20,maximum=20)
    assert explicit_message_count('Do not change the 8 messages',revision=True) is None


def test_literal_count_phrase_is_not_a_chat_quantity():
    assert explicit_message_count('Write a chat about the phrase eight messages') is None
    assert explicit_message_count('A chat titled "Eight Messages"') is None
    assert explicit_message_count('An eight-message chat about an age 1.5 years')==dict(minimum=8,maximum=8)
    assert explicit_message_count('Make 8 messages about an age 1.5 years')==dict(minimum=8,maximum=8)
    assert explicit_message_count('Do not make 1.5 messages',revision=True) is None
    assert explicit_message_count('2026-11-30 messages were filed') is None
    assert explicit_message_count('Eight messages, not zero messages')==dict(minimum=8,maximum=8)
    assert explicit_message_count('Do not make minus three messages') is None


@pytest.mark.parametrize('prompt,expected',[
    ('Create a Discord desktop chat without profanity with 12 messages',dict(minimum=12,maximum=12)),
    ('Create a one-sided Discord desktop chat without replies with 12 messages',dict(minimum=12,maximum=12)),
    ('Create a chat with 12 messages without replies',dict(minimum=12,maximum=12)),
    ('Create a chat without profanity with 3 to 7 messages',dict(minimum=3,maximum=7)),
])
def test_independent_exclusions_do_not_negate_affirmative_count(tmp_path,prompt,expected):
    assert explicit_message_count(prompt)==expected
    assert Request(category='messaging',prompt=prompt).message_count.model_dump()==expected
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging',message_count=dict(minimum=8,maximum=8),
                                                 participants=dict(minimum=1,maximum=1) if 'one-sided' in prompt else None))
    planned=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    assert planned['request']['message_count']==expected


@pytest.mark.parametrize('prompt,model_count,expected',[
    ('Archive chat',dict(minimum=12,maximum=12),8),
    ('A chat with eight exchanges',None,8),
    ('A chat with eight turns',dict(minimum=16,maximum=16),8),
    ('A two-sided chat with eight back-and-forth pairs',dict(minimum=8,maximum=8),16),
    ('A chat with 21 messages',dict(minimum=20,maximum=20),21),
])
def test_intent_uses_local_count_semantics_over_missing_or_invented_model_values(tmp_path,prompt,model_count,expected):
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging',message_count=model_count))
    plan=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan(prompt)
    assert plan['request']['message_count']==dict(minimum=expected,maximum=expected)
    assert plan['request_fields']['message_count']==dict(minimum=expected,maximum=expected)
    assert backend.calls[0]['schema']=='IntentSlots'


def test_intent_count_is_per_artifact_and_not_phone_capture_count(tmp_path):
    backend=FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging',quantity=2,capture_count=3,
                                                 message_count=dict(minimum=4,maximum=4)))
    plan=IntentAgent(Settings.model_validate(settings_data(tmp_path)),backend).plan('Make two archive chats with eight messages each and three screenshots per chat')
    assert plan['request']['quantity']==2
    assert plan['request']['capture_count']==3
    assert plan['request']['message_count']==dict(minimum=8,maximum=8)
