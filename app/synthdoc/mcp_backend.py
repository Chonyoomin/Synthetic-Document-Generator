import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import yaml


SAFE_ID = re.compile(r'[A-Za-z0-9_-]{1,64}\Z')


def now():
    return datetime.now(timezone.utc).isoformat()


def data_root():
    selected = os.environ.get('SYNTHDOC_MCP_DATA_DIR')
    root = Path(selected).expanduser() if selected else Path.home() / '.local' / 'share' / 'synthdoc-mcp'
    if any(part.is_symlink() for part in (root, *root.parents)):
        raise ValueError('MCP data root cannot contain symlinks')
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def config_path():
    custom = os.environ.get('SYNTHDOC_MCP_CONFIG')
    if custom:
        return Path(custom).expanduser().resolve()
    root = data_root()
    target = root / 'config.yaml'
    if not target.exists():
        source = Path(__file__).with_name('codex.yaml')
        config = yaml.safe_load(source.read_text(encoding='utf-8'))
        config['data_dir'] = str(root / 'data')
        config['accepted_dir'] = str(root / 'accepted')
        config['output_dir'] = str(root / 'output')
        native = os.environ.get('SYNTHDOC_MCP_NATIVE_LIBRARY_DIR')
        config['native_library_dir'] = native or None
        temporary = target.with_suffix('.tmp')
        temporary.write_text(yaml.safe_dump(config, sort_keys=False), encoding='utf-8')
        os.replace(temporary, target)
    return target


def connect():
    db = sqlite3.connect(data_root() / 'mcp_jobs.sqlite', timeout=20)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE, kind TEXT NOT NULL, input_json TEXT NOT NULL, status TEXT NOT NULL, pid INTEGER, result_json TEXT, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)')
    db.commit()
    return db


def safe_id(value):
    if not SAFE_ID.fullmatch(value):
        raise ValueError('Invalid local identifier')
    return value


def _public_job(row):
    record = dict(row)
    record.pop('input_json', None)
    record.pop('pid', None)
    record['result'] = json.loads(record.pop('result_json')) if record.get('result_json') else None
    return record


def get_job(job_id):
    safe_id(job_id)
    with connect() as db:
        row = db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone()
    if row is None:
        raise ValueError('Unknown MCP job ID')
    if row['status'] in {'queued', 'running'} and row['pid']:
        try:
            os.kill(row['pid'], 0)
        except ProcessLookupError:
            with connect() as db:
                db.execute("UPDATE jobs SET status='failed', error='Worker exited before saving a result', updated_at=? WHERE id=? AND status IN ('queued','running')", (now(), job_id))
            return get_job(job_id)
    return _public_job(row)


def start_job(kind, payload, idempotency_key):
    if kind not in {'prompt', 'request', 'revise_document', 'revise_artifact', 'confirm_count'}:
        raise ValueError('Unsupported job kind')
    safe_id(idempotency_key)
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    with connect() as db:
        row = db.execute('SELECT * FROM jobs WHERE idempotency_key=?', (idempotency_key,)).fetchone()
        if row:
            if row['kind'] != kind or row['input_json'] != encoded:
                raise ValueError('Idempotency key already belongs to different input')
            return _public_job(row)
        job_id = 'MCP_' + uuid.uuid4().hex[:20].upper()
        db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)', (job_id, idempotency_key, kind, encoded, 'queued', None, None, None, now(), now()))
    try:
        log = data_root() / 'worker.log'
        with log.open('ab') as stream:
            process = subprocess.Popen([sys.executable, '-m', 'synthdoc.mcp_worker', job_id], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=stream, start_new_session=True, cwd=data_root())
        with connect() as db:
            db.execute('UPDATE jobs SET pid=?, updated_at=? WHERE id=?', (process.pid, now(), job_id))
    except OSError as error:
        with connect() as db:
            db.execute("UPDATE jobs SET status='failed', error=?, updated_at=? WHERE id=?", (str(error), now(), job_id))
    return get_job(job_id)


def run_cli(args):
    command = [sys.executable, '-m', 'synthdoc', '--config', str(config_path()), *args]
    result = subprocess.run(command, capture_output=True, text=True, cwd=data_root())
    output = result.stdout.strip() or result.stderr.strip()
    try:
        parsed = json.loads(output)
    except json.JSONDecodeError:
        raise ValueError('Generator returned invalid JSON') from None
    if result.returncode and not isinstance(parsed, dict):
        raise ValueError('Generator command failed')
    return parsed


def run_job(job_id):
    safe_id(job_id)
    with connect() as db:
        row = db.execute('SELECT kind,input_json FROM jobs WHERE id=?', (job_id,)).fetchone()
        if row is None:
            raise ValueError('Unknown MCP job ID')
        db.execute("UPDATE jobs SET status='running', updated_at=? WHERE id=?", (now(), job_id))
    payload = json.loads(row['input_json'])
    try:
        if row['kind'] == 'prompt':
            result = run_cli(['generate', '--prompt', payload['prompt']])
        elif row['kind'] == 'request':
            request_path = data_root() / (job_id + '.yaml')
            request_path.write_text(yaml.safe_dump(payload['request'], sort_keys=False), encoding='utf-8')
            result = run_cli(['generate', '--request', str(request_path)])
        elif row['kind'] == 'revise_document':
            result = run_cli(['revise', payload['document_id'], '--version', str(payload['version']), '--feedback', payload['feedback']])
        elif row['kind'] == 'revise_artifact':
            result = run_cli(['revise-artifact', payload['job_id'], payload['artifact_id'], '--feedback', payload['feedback']])
        else:
            result = run_cli(['confirm-count', payload['confirmation_id'], '--fingerprint', payload['fingerprint']])
        status = result.get('status') or result.get('run', {}).get('status') or 'incomplete'
        if status == 'generation_complete':
            status = 'pending_human_review'
        with connect() as db:
            db.execute('UPDATE jobs SET status=?, result_json=?, updated_at=? WHERE id=?', (status, json.dumps(result), now(), job_id))
    except Exception as error:
        with connect() as db:
            db.execute("UPDATE jobs SET status='failed', error=?, updated_at=? WHERE id=?", (str(error), now(), job_id))


def artifact_record(job_id, artifact_id):
    safe_id(job_id)
    if not re.fullmatch(r'ART_[0-9]{6}', artifact_id):
        raise ValueError('Invalid artifact ID')
    from synthdoc.config import load_settings
    root = Path(load_settings(config_path()).data_dir).resolve()
    path = root / 'generated' / job_id / (artifact_id + '.json')
    if path.is_symlink() or not path.is_file() or root not in path.resolve().parents:
        raise ValueError('Artifact record is missing or unsafe')
    record = json.loads(path.read_text(encoding='utf-8'))
    if record.get('job_id') != job_id or record.get('artifact_id') != artifact_id:
        raise ValueError('Artifact record does not match the requested ID')
    return record


def artifact_files(record):
    from synthdoc.config import load_settings
    root = Path(load_settings(config_path()).data_dir).resolve()
    if record.get('run_id') or 'html' in record.get('request',{}).get('output_formats',[]):
        from types import SimpleNamespace
        from .html_artifacts import validate_review_binding
        validate_review_binding(SimpleNamespace(_database_path=lambda:root/'system.sqlite'),record)
        if record.get('capture_manifest'):
            from .phone_review import validate_capture_set
            validate_capture_set(record)
    found = []
    for item in record.get('artifacts', []):
        path = Path(item.get('path', ''))
        if not path.is_absolute():
            path = (data_root() / path).resolve()
        if path.is_symlink() or not path.is_file() or root not in path.resolve().parents:
            raise ValueError('Artifact file is missing or unsafe')
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if digest!=item.get('sha256'):raise ValueError('Artifact bytes changed after review')
        if item.get('format')=='html':
            from .html_export import validate_saved_html
            validate_saved_html(path.read_bytes())
        found.append({'path': str(path), 'sha256': digest, 'format': item.get('format')})
    return found


def inspect_artifact(job_id, artifact_id):
    record = artifact_record(job_id, artifact_id)
    return {'job_id': job_id, 'artifact_id': artifact_id, 'status': record.get('status'), 'files': artifact_files(record)}


def list_pending_artifacts():
    from synthdoc.config import load_settings
    root = Path(load_settings(config_path()).data_dir).resolve() / 'generated'
    result = []
    if root.is_symlink():
        raise ValueError('Generated artifact directory cannot be a symlink')
    if not root.is_dir():
        return {'artifacts': result}
    for path in root.glob('*/ART_*.json'):
        if path.is_symlink() or not path.is_file() or root not in path.resolve().parents:
            continue
        record = json.loads(path.read_text(encoding='utf-8'))
        if record.get('status') == 'pending_human_review':
            result.append({'job_id': record.get('job_id'), 'artifact_id': record.get('artifact_id'), 'status': record['status']})
    return {'artifacts': result}


def accept_artifact(job_id, artifact_id, sha256):
    record = artifact_record(job_id, artifact_id)
    files = artifact_files(record)
    if record.get('status') != 'pending_human_review' or not files or sha256 not in {item['sha256'] for item in files}:
        raise ValueError('Artifact is not the pending version with the reviewed hash')
    return run_cli(['accept-artifact', job_id, artifact_id])


def inspect_document(document_id, version):
    safe_id(document_id)
    if version < 1:
        raise ValueError('Version must be positive')
    return run_cli(['inspect', document_id, '--version', str(version)])


def accept_document(document_id, version, sha256):
    record = inspect_document(document_id, version)
    if record.get('status') != 'pending_human_review' or record.get('pdf_hash') != sha256:
        raise ValueError('Document is not the pending version with the reviewed hash')
    return run_cli(['accept', document_id, '--version', str(version)])


def inspect_package(package_id):
    result=run_cli(['package-status', safe_id(package_id)])
    if isinstance(result,dict) and result.get('error'):
        raise ValueError(str(result['error']))
    return result


def accept_package(package_id, fingerprint, human_approved):
    safe_id(package_id)
    if not isinstance(fingerprint,str) or not re.fullmatch(r'[a-f0-9]{64}',fingerprint):
        raise ValueError('Exact reviewed package fingerprint is required')
    if human_approved is not True:
        raise ValueError('Explicit human approval is required for a package')
    result=run_cli(['accept-package',package_id,'--fingerprint',fingerprint,'--human-approved'])
    if isinstance(result,dict) and result.get('error'):
        raise ValueError(str(result['error']))
    return result
