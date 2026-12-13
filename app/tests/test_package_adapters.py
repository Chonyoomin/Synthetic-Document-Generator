import json
import sys
from types import ModuleType

import pytest

import synthdoc.__main__ as cli
import synthdoc.mcp_backend as mcp_backend
import synthdoc.mcp_server as mcp_server


FINGERPRINT = 'a' * 64
PACKAGE_ID = 'PKG_1234567890abcdef'


def test_package_cli_status_and_explicit_accept_use_review_service(capsys, monkeypatch):
    calls = []
    settings = object()

    class Review:
        def __init__(self, configured):
            assert configured is settings

        def close(self):
            calls.append(('close',))

        def status(self, package_id):
            calls.append(('status', package_id))
            return dict(package_id=package_id, status='pending_human_review', fingerprint=FINGERPRINT,
                        members=[dict(index=1)], preview_paths=['/isolated/draft.pdf'], output_path=None)

        def accept(self, package_id, fingerprint, human_approved=False):
            calls.append(('accept', package_id, fingerprint, human_approved))
            return dict(package_id=package_id, status='accepted', fingerprint=fingerprint,
                        publication_pending=True, output_path=None)

    module = ModuleType('synthdoc.package_review')
    module.PackageReview = Review
    monkeypatch.setitem(sys.modules, 'synthdoc.package_review', module)
    monkeypatch.setattr(cli, 'load_settings', lambda path: settings)
    assert cli.main(['package-status', PACKAGE_ID]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status['fingerprint'] == FINGERPRINT and status['output_path'] is None
    assert cli.main(['accept-package', PACKAGE_ID, '--fingerprint', FINGERPRINT, '--human-approved']) == 0
    accepted = json.loads(capsys.readouterr().out)
    assert accepted['status'] == 'accepted' and accepted['publication_pending'] is True
    assert calls == [('status', PACKAGE_ID), ('close',), ('accept', PACKAGE_ID, FINGERPRINT, True), ('close',)]


def test_package_cli_requires_separate_fingerprint_and_human_approval():
    for values in ([PACKAGE_ID], [PACKAGE_ID, '--fingerprint', FINGERPRINT],
                   [PACKAGE_ID, '--human-approved']):
        with pytest.raises(SystemExit):
            cli.parser().parse_args(['accept-package', *values])
    parsed = cli.parser().parse_args(['accept-package', PACKAGE_ID, '--fingerprint', FINGERPRINT,
                                      '--human-approved'])
    assert parsed.human_approved is True and parsed.fingerprint == FINGERPRINT


def test_package_cli_surfaces_review_rejection_without_acceptance(capsys, monkeypatch):
    class Review:
        def __init__(self, settings):
            pass

        def close(self):
            calls.append('close')

        def accept(self, package_id, fingerprint, human_approved=False):
            assert human_approved is True
            raise ValueError('Package fingerprint is stale')

    module = ModuleType('synthdoc.package_review')
    module.PackageReview = Review
    monkeypatch.setitem(sys.modules, 'synthdoc.package_review', module)
    monkeypatch.setattr(cli, 'load_settings', lambda path: object())
    calls = []
    assert cli.main(['accept-package', PACKAGE_ID, '--fingerprint', FINGERPRINT,
                     '--human-approved']) == 2
    assert json.loads(capsys.readouterr().err)['error'] == 'Package fingerprint is stale'
    assert calls == ['close']


def test_mcp_backend_routes_only_exact_approved_package_action(monkeypatch):
    calls = []
    def run_cli(arguments):
        calls.append(arguments)
        return dict(package_id=PACKAGE_ID, status='pending_human_review' if arguments[0] == 'package-status' else 'accepted',
                    fingerprint=FINGERPRINT)
    monkeypatch.setattr(mcp_backend, 'run_cli', run_cli)
    assert mcp_backend.inspect_package(PACKAGE_ID)['status'] == 'pending_human_review'
    assert mcp_backend.accept_package(PACKAGE_ID, FINGERPRINT, True)['status'] == 'accepted'
    assert calls == [['package-status', PACKAGE_ID],
                     ['accept-package', PACKAGE_ID, '--fingerprint', FINGERPRINT, '--human-approved']]
    for fingerprint, approved in [(FINGERPRINT, False), (FINGERPRINT, 'yes'), ('bad', True)]:
        with pytest.raises(ValueError):
            mcp_backend.accept_package(PACKAGE_ID, fingerprint, approved)
    with pytest.raises(ValueError, match='identifier'):
        mcp_backend.inspect_package('../other')
    assert len(calls) == 2


def test_mcp_backend_promotes_cli_package_errors(monkeypatch):
    monkeypatch.setattr(mcp_backend, 'run_cli', lambda arguments: dict(error='Package is incomplete'))
    with pytest.raises(ValueError, match='incomplete'):
        mcp_backend.inspect_package(PACKAGE_ID)
    with pytest.raises(ValueError, match='incomplete'):
        mcp_backend.accept_package(PACKAGE_ID, FINGERPRINT, True)


def test_mcp_tools_expose_inspection_and_explicit_approval(monkeypatch):
    seen = []
    monkeypatch.setattr(mcp_server.backend, 'inspect_package', lambda package_id: seen.append(('inspect', package_id)) or dict(package_id=package_id))
    monkeypatch.setattr(mcp_server.backend, 'accept_package', lambda package_id, fingerprint, approved:
                        seen.append(('accept', package_id, fingerprint, approved)) or dict(status='accepted'))
    assert mcp_server.inspect_package(PACKAGE_ID)['package_id'] == PACKAGE_ID
    assert mcp_server.accept_package(PACKAGE_ID, FINGERPRINT, True)['status'] == 'accepted'
    assert seen == [('inspect', PACKAGE_ID), ('accept', PACKAGE_ID, FINGERPRINT, True)]


def test_package_cli_real_pdf_review_and_member_guard(tmp_path, capsys, monkeypatch):
    from pathlib import Path

    from synthdoc.decisions import Decisions
    from test_package_review import pdf_package

    engine, review, generated = pdf_package(tmp_path)
    package_id = generated['package']['package_id']
    monkeypatch.setattr(cli, 'load_settings', lambda path: engine.settings)
    try:
        with pytest.raises(ValueError, match='accept-package'):
            Decisions(engine).accept(generated['documents'][0]['document_id'], 1)
        assert cli.main(['package-status', package_id]) == 0
        status = json.loads(capsys.readouterr().out)
        assert status['status'] == 'pending_human_review'
        assert len(status['members']) == 2
        assert status['output_path'] is None
        assert cli.main(['accept-package', package_id, '--fingerprint', status['fingerprint'],
                         '--human-approved']) == 0
        accepted = json.loads(capsys.readouterr().out)
        assert accepted['status'] == 'accepted'
        assert accepted['publication_pending'] is False
        assert Path(accepted['output_path']).is_dir()
        assert len(list(Path(engine.settings.accepted_dir).rglob('*.pdf')))==2
        assert len(list(Path(accepted['output_path']).glob('*.pdf')))==2
    finally:
        review.close()
        engine.store.close()
