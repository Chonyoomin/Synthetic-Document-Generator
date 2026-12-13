import hashlib
import json
import struct
from copy import deepcopy
from pathlib import Path

import pytest
from pypdf import PdfReader

from email_helpers import email_content
from synthdoc.contracts import Content, EmailContent, parse_category_request, validate_category_content
from synthdoc.email_presentation import email_presentation
from synthdoc.rendering import TemplateRegistry, render_local


EMAIL_SURFACES = [('gmail', 'desktop_web'), ('outlook', 'desktop_web'), ('hotmail', 'desktop_web'),
                  ('yahoo_mail', 'desktop_web'), ('outlook', 'desktop_app'), ('apple_mail', 'desktop_app')]


def test_email_default_body_length_is_concise_and_explicit_lengths_survive_roundtrip():
    payload = {'category': 'email', 'platform': 'gmail', 'prompt': 'Evening update'}
    request = parse_category_request(payload)
    assert request.target_words == 150
    assert parse_category_request(request.model_dump()).target_words == 150
    for words in (80, 800):
        explicit = parse_category_request(dict(payload, target_words=words))
        assert explicit.target_words == words
        assert parse_category_request(explicit.model_dump()).target_words == words
    assert parse_category_request({'category': 'messaging', 'platform': 'discord', 'prompt': 'Evening update'}).target_words == 120
    assert parse_category_request({'category': 'corporate', 'artifact_type': 'internal_email', 'prompt': 'Evening update'}).target_words == 800


@pytest.mark.parametrize('missing', ['sender', 'to', 'sent_at', 'summary'])
def test_email_rejects_missing_required_envelope_fields(missing):
    content = email_content()
    del content['email'][missing]
    with pytest.raises(ValueError):
        Content.model_validate(content)


@pytest.mark.parametrize('address', ['luma@gmail.com', 'luma@sub.example.com', 'bad@@example.org',
                                     '.luma@example.net', 'luma..vey@example.com', 'luma.@example.org'])
def test_email_rejects_nonreserved_or_malformed_addresses(address):
    content = email_content()
    content['email']['sender']['address'] = address
    with pytest.raises(ValueError):
        Content.model_validate(content)


def test_email_rejects_duplicate_recipients_bounds_and_invalid_dates():
    content = email_content()
    content['email']['cc'] = [dict(content['email']['to'][0], address='EREN.SOLM@EXAMPLE.ORG')]
    with pytest.raises(ValueError, match='must not repeat'):
        Content.model_validate(content)
    for changes in [{'unread_count': -1}, {'sent_at': '2026-11-25'}, {'sent_at': '2026-14-99T16:40:00'},
                    {'to': []}, {'inbox': email_content()['email']['inbox'] * 5}]:
        content = email_content()
        content['email'].update(changes)
        with pytest.raises(ValueError):
            Content.model_validate(content)
    for change in [{'paragraphs': []}, {'title': 'x' * 241}]:
        with pytest.raises(ValueError):
            Content.model_validate(dict(email_content(), **change))
    request = parse_category_request({'category': 'email', 'platform': 'gmail', 'prompt': 'Evening update'})
    with pytest.raises(ValueError, match='requires sender'):
        validate_category_content(request, Content(title='Subject', paragraphs=['Body']), [])


def test_email_selected_row_is_derived_and_identity_names_do_not_leak():
    content = email_content()
    original = deepcopy(content)
    content['email']['sender']['name'] = 'PERSON_000001'
    content['messages'] = [{'sender': 'PERSON_000001', 'text': 'I have the cards.', 'timestamp': '2026-11-25T16:30:00'}]
    content['identities'] = [{'identity_id': 'PERSON_000001', 'name': 'Luma Vey'}]
    normalized = email_presentation(content)
    assert normalized['sender']['name'] == normalized['selected']['sender']['name'] == 'Luma Vey'
    assert normalized['messages'][0]['sender'] == 'Luma Vey'
    assert normalized['selected']['subject'] == content['title']
    assert normalized['selected']['summary'] == content['email']['summary']
    assert normalized['selected']['sent_at'] == content['email']['sent_at']
    assert content['email']['sender']['name'] == content['messages'][0]['sender'] == 'PERSON_000001'
    content['messages'][0]['sender'] = 'eren.solm@example.org'
    assert email_presentation(content)['messages'][0]['sender'] == 'Eren Solm'
    assert EmailContent.model_validate(original['email']).sender.address == 'luma.vey@example.com'


@pytest.mark.parametrize('platform,surface', EMAIL_SURFACES)
def test_email_templates_escape_envelope_body_fields_and_thread(platform, surface):
    content = email_content()
    content['title'] = 'Evening <archive> update'
    content['paragraphs'][0] = 'Bring <b>notebooks</b> & pencils.'
    content['email']['to'][0]['name'] = 'Eren <Solm>'
    content['email']['sender']['name'] = 'PERSON_000001'
    content['identities'] = [{'identity_id': 'PERSON_000001', 'name': 'Luma Vey'}]
    content['messages'] = [{'sender': 'PERSON_000001', 'text': '<script>Thread note</script>', 'timestamp': '16:30'}]
    html, selected, version = TemplateRegistry().render_html(content, 'email', platform, surface=surface)
    canonical = 'outlook' if platform == 'hotmail' else platform
    assert selected.template_id == f'{surface}__email__{canonical}'
    assert selected.html_file == 'desktop_email.html'
    for value in ['Evening &lt;archive&gt; update', 'Bring &lt;b&gt;notebooks&lt;/b&gt; &amp; pencils.',
                  'Eren &lt;Solm&gt;', 'luma.vey@example.com', 'eren.solm@example.org', 'navi.orrel@example.net',
                  'North reading alcove', '&lt;script&gt;Thread note&lt;/script&gt;', 'Luma Vey']:
        assert value in html
    assert 'PERSON_' not in html and 'SYNTHETIC FICTIONAL DOCUMENT' not in html
    assert len(version) == 16


def test_hotmail_and_outlook_web_share_the_exact_visual_template():
    registry = TemplateRegistry()
    assert registry.render_html(email_content(), 'email', 'hotmail', surface='desktop_web') == registry.render_html(
        email_content(), 'email', 'outlook', surface='desktop_web')
    versions = {registry.render_html(email_content(), 'email', platform, surface=surface)[2]
                for platform, surface in EMAIL_SURFACES}
    assert len(versions) == 5


@pytest.mark.parametrize('platform,surface', EMAIL_SURFACES)
@pytest.mark.parametrize('width,height', [(1440, 900), (1280, 800)])
def test_real_chromium_email_clients_keep_required_content_visible(tmp_path, platform, surface, width, height):
    content = email_content()
    content['messages'] = [{'sender': 'Eren Solm', 'text': 'The reading room is ready.', 'timestamp': '16:20'}]
    result = render_local(content, 'email', tmp_path / 'email.png', platform=platform, surface=surface,
                          viewport=(width, height))
    assert struct.unpack('>II', Path(result['path']).read_bytes()[16:24]) == (width, height)
    assert result['requested_alias'] == ('hotmail' if platform == 'hotmail' else '')


@pytest.mark.parametrize('platform,surface', [('gmail', 'desktop_web'), ('outlook', 'desktop_web'), ('apple_mail', 'desktop_app')])
def test_real_chromium_long_subject_multiple_recipients_and_dark_theme(tmp_path, platform, surface):
    content = email_content()
    content['title'] = 'Reading room plans, revised catalogue notes, and the shared checklist for our next evening archive session'
    content['email']['to'] += [{'name': 'Solen Ivale', 'address': 'solen.ivale@example.com'},
                                {'name': 'Mira Toven', 'address': 'mira.toven@example.org'}]
    content['email']['cc'] += [{'name': 'Elin Rovel', 'address': 'elin.rovel@example.net'}]
    result = render_local(content, 'email', tmp_path / 'long-email.png', platform=platform, surface=surface,
                          viewport=(1280, 800), theme='dark')
    assert Path(result['path']).exists()


def test_email_browser_pdf_preserves_body_envelope_and_fields(tmp_path):
    content = email_content()
    result = render_local(content, 'email', tmp_path / 'email.pdf', output_format='pdf', platform='outlook', surface='desktop_web')
    text = ''.join(page.extract_text() or '' for page in PdfReader(result['path']).pages)
    assert 'luma.vey@example.com' in text and 'eren.solm@example.org' in text and 'navi.orrel@example.net' in text
    assert 'North reading alcove' in text and content['paragraphs'][0] in text


def test_email_roundtrips_in_ground_truth_and_word_count_excludes_adjacent_metadata(tmp_path):
    from helpers import FakeBackend
    from synthdoc.config import Settings
    from synthdoc.new_workflow import ArtifactWorkflow
    from test_contracts import settings_data

    content = email_content()
    for party in [content['email']['sender'], *content['email']['to'], *content['email']['cc'], *[row['sender'] for row in content['email']['inbox']]]:
        party['address'] = party['address'].split('@')[0] + '@atrium-notes.org'
    content['email']['summary'] = ' '.join(f'brief{index}' for index in range(30))
    expected = Content.model_validate(content).model_dump()
    body_words = len(' '.join(content['paragraphs'] + [field['value'] for field in content['fields']]).split())
    backend = FakeBackend()
    backend.responses['Content'].append(content)

    def renderer(payload, category, path, **options):
        registry = TemplateRegistry()
        _, selected, version = registry.render_html(payload, category, options['platform'], surface=options['surface'])
        path.write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 24)
        return dict(path=str(path), format='png', synthetic=True, platform=options['platform'],
                    surface=options['surface'], requested_alias=options['requested_alias'],
                    viewport={'width': options['viewport'][0], 'height': options['viewport'][1]},
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest(), template_id=selected.template_id, template_version=version)

    result = ArtifactWorkflow(Settings.model_validate(settings_data(tmp_path)), backend, renderer).run(dict(
        category='email', artifact_type='hotmail', prompt='Evening update', target_words=body_words,
        activity_counts={'inbox_rows':{'minimum':len(content['email']['inbox']),'maximum':len(content['email']['inbox'])}}))
    assert result['status'] == 'approved', result['error'] or result['findings']
    saved = json.loads(Path(result['ground_truth_path']).read_text())
    expected['web_address']=saved['web_address']
    expected['presentation_policy_version']=2
    expected['time_presentation']=saved['time_presentation']
    assert saved['time_presentation']['time_zone']=='UTC'
    assert saved['web_address']['address']=='outlook.com/mail/inbox/evening-update'
    assert saved['content'] == expected
    assert saved['request']['platform'] == 'outlook' and saved['request']['requested_alias'] == 'hotmail'
    assert saved['artifacts'][0]['template_id'] == 'desktop_web__email__outlook'
