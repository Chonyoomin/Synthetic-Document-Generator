import pytest

from helpers import FakeBackend
from synthdoc.chat_presentation import chat_presentation
from synthdoc.config import Settings
from synthdoc.contracts import Content, Request
from synthdoc.intent_agent import IntentAgent
from synthdoc.new_workflow import presentation_content
from synthdoc.output_language import (UI, count_text_units, explicit_language, language_findings,
                                      localize_html, required_ui_strings, time_locale, validate_prompt_language)
from synthdoc.personas import assign_personas
from synthdoc.rendering import TemplateRegistry
from synthdoc.time_presentation import format_time, make_time_context
from test_contracts import settings_data
from test_personas import identities
from chat_helpers import chat_content


def test_english_default_and_any_explicit_language(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].append(dict(category='messaging'))
    default = IntentAgent(settings, backend).plan('Create a desktop Discord conversation.')
    assert default['request']['language'] == 'en'

    backend.responses['IntentSlots'].append(dict(category='messaging', language='ja'))
    japanese = IntentAgent(settings, backend).plan('Create a conversation in Japanese.')
    assert japanese['request']['language'] == 'ja'
    assert Request(category='messaging', prompt='A chat', language='sw').language == 'sw'
    assert Request(category='messaging', prompt='A chat', language='abcdef').language == 'abcdef'
    assert explicit_language('A conversation in Korean between four friends') == 'ko'
    assert explicit_language('Create a Japanese chat about the beach') == 'ja'
    assert explicit_language('A page in New York') == 'new york'


def test_language_invention_and_conflict_fail_before_generation(tmp_path):
    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    backend.responses['IntentSlots'].extend([dict(category='messaging', language='ko')]*2)
    with pytest.raises(ValueError, match='could not be validated'):
        IntentAgent(settings, backend).plan('Create an English chat.')
    with pytest.raises(ValueError, match='output language'):
        validate_prompt_language(Request(category='messaging', prompt='A chat in Japanese.', language='en'))
    with pytest.raises(ValueError, match='Conflicting'):
        explicit_language('Write in Korean. Then write in French.')


def test_korean_names_and_language_aware_personas():
    request = Request(category='messaging', prompt='A conversation in Korean.', language='ko', identity_group='LANGUAGE_VOICES', reuse_identities=True)
    assert request.faker.locale == 'ko_KR'
    people = identities(count=4)
    first, _ = assign_personas(people, request, 7, 'JOB_ONE')
    repeated, _ = assign_personas(people, request, 7, 'JOB_TWO')
    japanese, _ = assign_personas(people, Request(category='messaging', prompt='A conversation in Japanese.', language='ja', identity_group='LANGUAGE_VOICES', reuse_identities=True), 7, 'JOB_ONE')
    assert first == repeated and first != japanese
    assert len({profile['archetype'] for profile in first.values()}) == 4
    assert all(profile['abbreviation_frequency'] == 'none' and profile['slang_frequency'] == 'none'
               for profile in japanese.values())


def test_template_ui_catalog_and_localized_discord_html():
    required = required_ui_strings('messaging', 'discord', 'desktop_app')
    assert {'Find a conversation', 'CHANNELS', 'Conversation notes', 'Workspace', 'Channel', 'Message', 'participants', 'Conversation', 'Group chat'} <= set(required)
    assert not any('ui-split' in key or 'data-' in key for key in required)
    content = chat_content()
    content['title'] = '바다 여행 계획'
    content['fields'] = [{'label': 'Workspace', 'value': '느긋한 물결'}, {'label': 'Channel', 'value': '주말여행'}]
    for message in content['messages']:
        message['text'] = '토요일에 바다에서 만나자.'
    names = {person['identity_id']: name for person, name in zip(content['identities'], ('한서윤', '민도윤'))}
    content['display_names'] = [{'identity_id': key, 'name': value} for key, value in names.items()]
    translations = {key: UI['ko'].get(key, '표시') for key in required}
    translations['Quiet Waves'] = '조용한 물결'
    content['ui_translations'] = [{'source': key, 'text': value} for key, value in translations.items()]
    displayed = presentation_content(content, content['identities'])
    displayed['identity'] = dict(content['identity'], name=names[content['identity']['identity_id']])
    displayed['identities'] = [dict(person, name=names[person['identity_id']]) for person in content['identities']]
    chat = chat_presentation(displayed, 'discord', language='ko')
    assert chat['header'] == '주말여행'
    assert chat['adjacent'] == [chat['adjacent'][0]]
    assert chat['messages'][0]['sender'] == '한서윤'
    html, _, _ = TemplateRegistry().render_html(displayed, 'messaging', 'discord', language='ko', surface='desktop_app')
    assert '대화 찾기' in html and '대화 메모' in html and '서버' in html
    assert '한서윤' in html and '민도윤' in html
    assert 'Find a conversation' not in html and 'Conversation notes' not in html


def test_record_and_pdf_ui_catalogs_include_dynamic_labels():
    medical = required_ui_strings('medical', 'clinical_note', 'mobile')
    assert {'Clinical record', 'Clinical note', 'Patient and encounter', 'patient id', 'encounter id'} <= set(medical)
    dashboard = required_ui_strings('document', 'dashboard', 'pdf')
    assert {'Value', 'Not recorded', 'rows'} <= set(dashboard)
    assert '値 / 予定' in localize_html('<span>Value / 予定</span>', 'ja', {'Value': '値'})


def test_mixed_language_is_rejected_and_arbitrary_ui_map_is_used():
    findings = language_findings({'title': '바다 계획', 'messages': [{'text': 'We should go to the beach on Saturday.'}]}, 'ko')
    assert findings and findings[0]['criterion'] == 'output_language'
    assert language_findings({'title': '海辺へ', 'ui_translations': [{'source': 'Conversation', 'text': 'Conversation'}]}, 'ja')
    assert not language_findings({'title': 'Quoted phrase', 'paragraphs': ['The sign read 海辺へ.']}, 'en', 'The sign read "海辺へ".')
    assert localize_html('<html lang="sw"><body><span>Find a conversation</span></body></html>', 'sw',
                         {'Find a conversation': 'Tafuta mazungumzo'}) == '<html lang="sw"><body><span>Tafuta mazungumzo</span></body></html>'
    assert 'dir="rtl"' in localize_html('<html lang="ar"><body>Message</body></html>', 'ar', {'Message': 'رسالة'})


def test_structured_localization_records_and_numeric_fallback_time():
    content = Content(title='海辺の約束', messages=[{'sender': 'PERSON_000001', 'text': '土曜日に会おう。'}],
                      display_names=[{'identity_id': 'PERSON_000001', 'name': '星野あき'}],
                      ui_translations=[{'source': 'Message', 'text': 'メッセージ'}])
    assert content.model_dump()['display_names'][0]['name'] == '星野あき'
    context = make_time_context('ja', 'UTC', '2026-11-30T20:00:00+00:00')
    assert format_time('2026-11-29T19:00:00+00:00', context, 'chat_list') == '2026/11/29'
    assert format_time('2026-11-30T19:00:00+00:00', context, 'clock') == '19:00'
    assert time_locale('ja', 'en_US') == 'ja'
    assert time_locale('ko', 'ko_KR') == 'ko_KR'
    assert Request(category='messaging', prompt='A conversation in Japanese.', language='ja',
                   message_count={'minimum': 4, 'maximum': 4}).target_words == 60
    assert count_text_units(['土曜日に海辺で会おう。楽しみにしている。'], 'ja') > 3
    assert count_text_units(['We will meet by the shore.'], 'en') == 6
