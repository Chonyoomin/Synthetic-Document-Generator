import hashlib
import json
from pathlib import Path

import pytest

from synthdoc.contracts import Content, Request, parse_category_request
from synthdoc.rendering import TemplateRegistry


PLATFORMS = [('social_media', 'reddit'), ('social_media', 'instagram'), ('social_media', 'x'),
             ('video_platform', 'youtube_comments'), ('video_platform', 'livestream_chat')]


@pytest.mark.parametrize('category,platform', PLATFORMS)
def test_platform_and_artifact_type_resolve_identically(category, platform):
    base = dict(category=category, prompt='A reading room conversation')
    by_platform = parse_category_request(dict(base, platform=platform))
    by_type = parse_category_request(dict(base, artifact_type=platform))
    assert by_platform.model_dump() == by_type.model_dump()
    assert by_platform.platform == by_platform.artifact_type == platform
    assert TemplateRegistry().resolve(category, platform).template_id == platform


@pytest.mark.parametrize('category,platform,artifact_type', [
    ('social_media', 'reddit', 'x'), ('social_media', 'instagram', 'reddit'),
    ('video_platform', 'youtube_comments', 'livestream_chat'),
    ('social_media', 'unknown', ''), ('social_media', '', 'youtube_comments'),
    ('video_platform', 'reddit', ''), ('video_platform', '', 'unknown'),
])
def test_invalid_or_conflicting_platforms_fail_before_generation(category, platform, artifact_type):
    with pytest.raises(ValueError):
        Request(category=category, platform=platform, artifact_type=artifact_type, prompt='Reading notes')


@pytest.mark.parametrize('field', ['likes', 'comments', 'shares', 'views'])
def test_social_counts_reject_negative_values(field):
    with pytest.raises(ValueError):
        Content(title='Notes', paragraphs=['A short update.'], social={field: -1})


@pytest.mark.parametrize('updates', [
    {'likes': -1}, {'parent_id': 'missing'}, {'message_id': 'first', 'parent_id': 'first'},
])
def test_invalid_message_counts_and_parents_are_rejected(updates):
    with pytest.raises(ValueError):
        Content(title='Notes', messages=[dict(sender='Luma Vey', text='An update.', **updates)])


def test_reply_ids_must_be_unique_and_earlier():
    for messages in [
        [{'message_id': 'first', 'parent_id': 'second'}, {'message_id': 'second'}],
        [{'message_id': 'first'}, {'message_id': 'first'}],
        [{}, {'message_id': 'message_1'}],
    ]:
        with pytest.raises(ValueError):
            Content(title='Notes', messages=[dict(sender='Luma Vey', text='An update.', **item) for item in messages])
    valid = Content(title='Notes', messages=[{'sender': 'Luma Vey', 'text': 'First note.'},
                                            {'sender': 'Eren Solm', 'text': 'Reply.', 'parent_id': 'message_1'}])
    assert Content.model_validate_json(valid.model_dump_json()) == valid


@pytest.mark.parametrize('field,length', [('context', 101), ('author', 101), ('handle', 81), ('timestamp', 41)])
def test_social_presentation_text_is_bounded(field, length):
    with pytest.raises(ValueError):
        Content(title='Notes', paragraphs=['An update.'], social={field: 'a' * length})


def test_all_five_template_versions_are_distinct_stable_and_escape_legacy_content():
    registry = TemplateRegistry()
    content = dict(title='<Archive>', paragraphs=['Bring <b>notes</b>.'],
                   messages=[dict(sender='PERSON_000001', text='<script>hello</script>')],
                   fields=[dict(label='Place', value='North alcove')])
    versions = set()
    for category, platform in PLATFORMS:
        html, spec, version = registry.render_html(content, category, platform)
        assert spec.template_id == platform
        assert '&lt;Archive&gt;' in html and '&lt;b&gt;notes&lt;/b&gt;' in html
        assert '&lt;script&gt;hello&lt;/script&gt;' in html and 'North alcove' in html
        assert 'PERSON_' not in html and 'SYNTHETIC FICTIONAL DOCUMENT' not in html
        assert version == registry.render_html(dict(content, title='Changed title'), category, platform)[2]
        versions.add(version)
    assert len(versions) == 5
    for category in ('social_media', 'video_platform', 'video_comments'):
        assert registry.resolve(category).template_id == category
        assert registry.resolve(category).html_file == 'screen.html'
    assert 'SYNTHETIC FICTIONAL DOCUMENT' not in registry.render_html({'title': 'Visit note'}, 'medical')[0]


@pytest.mark.parametrize('category,platform', PLATFORMS)
def test_canonical_platform_and_structured_content_survive_ground_truth(tmp_path, category, platform):
    from helpers import FakeBackend
    from synthdoc.config import Settings
    from synthdoc.fixtures import generate_identity
    from synthdoc.new_workflow import ArtifactWorkflow
    from test_contracts import settings_data

    settings = Settings.model_validate(settings_data(tmp_path))
    backend = FakeBackend()
    job_id = 'JOB_PLATFORM_' + platform.upper()
    person = generate_identity(1, job_id=job_id).model_dump()
    content = Content(title='Reading room notes', paragraphs=['Bring a notebook.'],
                      social={'context': 'Atrium pages', 'author': person['identity_id'], 'likes': 7, 'comments':2},
                      messages=[{'sender': person['identity_id'], 'text': 'First update.',
                                 'message_id': 'first', 'timestamp': '2026-11-25T09:40:00'},
                                {'sender': person['identity_id'], 'text': 'Second update.', 'message_id':'second',
                                 'parent_id': '' if platform=='livestream_chat' else 'first', 'timestamp': '2026-11-25T09:41:00'}])
    backend.responses['Content'].append(content.model_dump())
    seen = []

    def renderer(payload, render_category, path, **options):
        html, spec, version = TemplateRegistry().render_html(payload, render_category, options['platform'])
        assert 'PERSON_' not in html
        assert payload['identity']['handle'] in html
        assert payload['identity']['handle_recipe_version']==1
        assert not any(character.isdigit() for character in payload['identity']['handle'])
        assert payload['identity']['username']==person['username']
        from synthdoc.web_addresses import invented_email_v2
        assert payload['identity']['address_policy_version']==2
        assert payload['identity']['email']==invented_email_v2(person['identity_id'],job_id,display_name=person['name'])
        assert person['email'].endswith('@example.com')
        assert options['platform'] == platform
        seen.append((render_category, spec.template_id))
        path.write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 24)
        return dict(path=str(path), format='png', synthetic=True, platform=platform,
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    template_id=spec.template_id, template_version=version)

    result = ArtifactWorkflow(settings, backend, renderer).run(
        Request(job_id=job_id, category=category, artifact_type=platform, prompt='Reading notes',
                output_formats=['png'], target_words=7,participants={'minimum':1,'maximum':1},
                activity_counts={'thread_entries':{'minimum':2,'maximum':2},**({} if platform=='livestream_chat' else {'replies':{'minimum':1,'maximum':1}})}))
    assert result['status'] == 'approved', result['error'] or result['findings']
    saved = json.loads(Path(result['ground_truth_path']).read_text())
    assert saved['request']['platform'] == saved['request']['artifact_type'] == platform
    expected=content.model_dump()
    expected['presentation_policy_version']=2
    expected['time_presentation']=saved['time_presentation']
    assert saved['time_presentation']['version']==1
    expected['social']['handle']=saved['identity']['handle']
    for message in expected['messages']:
        message['handle']=saved['identity']['handle']
    assert saved['content'] == expected
    assert saved['content']['messages'][1]['parent_id'] == ('' if platform=='livestream_chat' else 'first')
    assert saved['synthetic'] is True and saved['artifacts'][0]['synthetic'] is True
    assert saved['artifacts'][0]['template_id'] == platform
    assert saved['artifacts'][0]['platform'] == platform
    assert seen == [('video_comments' if category == 'video_platform' else category, platform)]


@pytest.mark.parametrize('platform', ['reddit', 'instagram', 'x'])
def test_authored_social_template_precedes_builtin(tmp_path, platform):
    from helpers import FakeBackend
    from synthdoc.config import Settings
    from synthdoc.new_workflow import ArtifactWorkflow
    from synthdoc.template_authoring import author_template
    from test_contracts import settings_data
    from test_template_authoring import Backend, spec

    settings = Settings.model_validate(settings_data(tmp_path))
    catalog = Path(settings.data_dir) / 'templates'
    authored = author_template(spec(), 'social_media', platform, 'Reading notes', catalog, backend=Backend())
    workflow = ArtifactWorkflow(settings, FakeBackend())
    selected = workflow._template_registry('social_media', platform).resolve('social_media', platform)
    assert selected.template_id == f'social_media/{platform}/{authored["version"]}'
