import hashlib
import json
import os
from pathlib import Path

import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters

from synthdoc import mcp_backend
from synthdoc.mcp_server import mcp


@pytest.mark.anyio
async def test_tools_are_discoverable():
    async with Client(mcp) as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
        assert {'generate_from_prompt', 'generate_from_request', 'get_job_status', 'inspect_document', 'inspect_artifact', 'accept_document', 'accept_artifact', 'confirm_count'} <= names
        result = await client.call_tool('get_job_status', {'mcp_job_id': 'missing'})
        assert result.is_error


@pytest.mark.anyio
async def test_stdio_process_serves_tools(tmp_path):
    executable = tmp_path / 'venv' / 'bin' / 'python'
    executable.parent.mkdir(parents=True)
    executable.write_text('#!/bin/sh\nexec "' + os.sys.executable + '" "$@"\n', encoding='utf-8')
    executable.chmod(0o755)
    parameters = StdioServerParameters(
        command=os.sys.executable,
        args=[str(Path('scripts/start_mcp.py').resolve())],
        cwd=os.getcwd(),
        env={'SYNTHDOC_MCP_DATA_DIR': str(tmp_path), 'PYTHONPATH': str(Path('app').resolve())},
    )
    async with Client(parameters) as client:
        result = await client.call_tool('list_pending_documents', {})
        assert not result.is_error
        assert result.structured_content == {'documents': []}


def test_prompt_job_runs_existing_generate_path(tmp_path, monkeypatch):
    monkeypatch.setenv('SYNTHDOC_MCP_DATA_DIR', str(tmp_path))
    class Process:
        pid = os.getpid()
    monkeypatch.setattr(mcp_backend.subprocess, 'Popen', lambda *args, **kwargs: Process())
    calls = []
    monkeypatch.setattr(mcp_backend, 'run_cli', lambda args: calls.append(args) or {'status': 'pending_human_review', 'generation': {'document_id': 'DOC_1'}})
    first = mcp_backend.start_job('prompt', {'prompt': 'A fictional report'}, 'request_one')
    again = mcp_backend.start_job('prompt', {'prompt': 'A fictional report'}, 'request_one')
    assert first['id'] == again['id']
    with pytest.raises(ValueError, match='different input'):
        mcp_backend.start_job('prompt', {'prompt': 'Another prompt'}, 'request_one')
    mcp_backend.run_job(first['id'])
    assert calls == [['generate', '--prompt', 'A fictional report']]
    assert mcp_backend.get_job(first['id'])['status'] == 'pending_human_review'


def test_structured_request_uses_request_file(tmp_path, monkeypatch):
    monkeypatch.setenv('SYNTHDOC_MCP_DATA_DIR', str(tmp_path))
    monkeypatch.setattr(mcp_backend.subprocess, 'Popen', lambda *args, **kwargs: type('Process', (), {'pid': os.getpid()})())
    calls = []
    monkeypatch.setattr(mcp_backend, 'run_cli', lambda args: calls.append(args) or {'status': 'incomplete'})
    job = mcp_backend.start_job('request', {'request': {'category': 'document', 'prompt': 'Fictional record'}}, 'request_two')
    mcp_backend.run_job(job['id'])
    assert calls[0][:2] == ['generate', '--request']
    assert os.path.isfile(calls[0][2])
    assert mcp_backend.get_job(job['id'])['status'] == 'incomplete'


def test_exact_hash_required_for_acceptance(monkeypatch):
    monkeypatch.setattr(mcp_backend, 'inspect_document', lambda document_id, version: {'status': 'pending_human_review', 'pdf_hash': 'abc'})
    calls = []
    monkeypatch.setattr(mcp_backend, 'run_cli', lambda args: calls.append(args) or {'status': 'accepted'})
    with pytest.raises(ValueError, match='reviewed hash'):
        mcp_backend.accept_document('DOC_1', 1, 'wrong')
    assert not calls
    assert mcp_backend.accept_document('DOC_1', 1, 'abc')['status'] == 'accepted'
    assert calls == [['accept', 'DOC_1', '--version', '1']]


def test_artifact_acceptance_checks_saved_file_and_hash(tmp_path, monkeypatch):
    monkeypatch.setenv('SYNTHDOC_MCP_DATA_DIR', str(tmp_path))
    folder = tmp_path / 'data' / 'generated' / 'JOB_1'
    folder.mkdir(parents=True)
    image = folder / 'screen.png'
    image.write_bytes(b'pending bytes')
    record = {'job_id': 'JOB_1', 'artifact_id': 'ART_000001', 'status': 'pending_human_review', 'artifacts': [{'path': str(image), 'format': 'png', 'sha256': hashlib.sha256(b'pending bytes').hexdigest()}]}
    (folder / 'ART_000001.json').write_text(json.dumps(record), encoding='utf-8')
    details = mcp_backend.inspect_artifact('JOB_1', 'ART_000001')
    assert len(details['files'][0]['sha256']) == 64
    calls = []
    monkeypatch.setattr(mcp_backend, 'run_cli', lambda args: calls.append(args) or {'status': 'accepted'})
    with pytest.raises(ValueError, match='reviewed hash'):
        mcp_backend.accept_artifact('JOB_1', 'ART_000001', 'wrong')
    assert not calls
    mcp_backend.accept_artifact('JOB_1', 'ART_000001', details['files'][0]['sha256'])
    assert calls == [['accept-artifact', 'JOB_1', 'ART_000001']]
