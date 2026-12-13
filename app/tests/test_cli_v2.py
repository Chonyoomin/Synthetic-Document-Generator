import json
from pathlib import Path

import synthdoc.__main__ as cli


def test_generate_v2_routes_category_request_to_new_workflow(tmp_path, capsys, monkeypatch):
    request = tmp_path / 'request.yaml'
    request.write_text('category: messaging\nplatform: discord\nvisual_parameters:\n  surface: desktop_web\nprompt: Fictional chat\nquantity: 2\n')
    seen = {}

    class FakeWorkflow:
        def __init__(self, settings):
            seen['settings'] = settings

        def run_batch(self, parsed, seed=0):
            seen['request'] = parsed
            seen['seed'] = seed
            return [dict(job_id='JOB_1', status='approved', artifact_id=f'ART_{index}') for index in (1, 2)]

    import synthdoc.new_workflow as workflow

    monkeypatch.setattr(workflow, 'ArtifactWorkflow', FakeWorkflow)
    code = cli.main(['generate-v2', '--request', str(request), '--seed', '7'])
    output = json.loads(capsys.readouterr().out)

    assert code == 0
    assert output['status'] == 'approved'
    assert len(output['documents']) == 2
    assert seen['request'].category == 'messaging'
    assert seen['request'].output_formats == ['png']
    assert seen['request'].visual_parameters.surface == 'desktop_web'
    assert seen['seed'] == 7


def test_generate_v2_rejects_non_codex_config(tmp_path, capsys):
    request = tmp_path / 'request.yaml'
    request.write_text('category: messaging\nprompt: Fictional chat\n')
    config = Path('app/config/example.yaml')

    code = cli.main(['--config', str(config), 'generate-v2', '--request', str(request)])
    error = json.loads(capsys.readouterr().err)

    assert code == 2
    assert 'Codex' in error['error']


def test_template_v2_uses_codex_route_and_catalog(tmp_path, capsys, monkeypatch):
    import synthdoc.template_authoring as authoring

    seen = {}

    def author(spec, category, platform, brief, catalog_root, **options):
        seen.update(model=spec.model, category=category, platform=platform,
                    brief=brief, catalog=str(catalog_root), effort=options['effort'])
        return {'version': 'abc123', 'reused': False}

    monkeypatch.setattr(authoring, 'author_template', author)
    code = cli.main(['template-v2', '--category', 'medical', '--platform', 'clinical_note',
                     '--brief', 'Fictional clinical record layout', '--catalog-root', str(tmp_path)])
    output = json.loads(capsys.readouterr().out)

    assert code == 0
    assert output['version'] == 'abc123'
    assert seen['model'].startswith('codex:')
    assert seen['category'] == 'medical'
    assert seen['catalog'] == str(tmp_path)
