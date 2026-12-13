import json
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


RECORD_TABLES = frozenset({
    'identities','organizations','scenarios','templates','artifacts','evaluations',
    'token_usage','execution_logs','corrections','ground_truth','personas',
})


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=15)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript('''
CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS versions (
 document_id TEXT NOT NULL, version INTEGER NOT NULL, run_id TEXT NOT NULL,
 data TEXT NOT NULL, PRIMARY KEY(document_id, version));
CREATE TABLE IF NOT EXISTS events (
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, run_id TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS html_graph_seals (id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS artifact_decision_authorizations (id TEXT PRIMARY KEY, run_id TEXT NOT NULL, state TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS packages (id TEXT PRIMARY KEY, owner_type TEXT NOT NULL, owner_id TEXT NOT NULL, data TEXT NOT NULL, UNIQUE(owner_type,owner_id));
''')
        for table in RECORD_TABLES:
            self.db.execute(f'CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, run_id TEXT NOT NULL, data TEXT NOT NULL)')
            self.db.execute(f'CREATE INDEX IF NOT EXISTS idx_{table}_run ON {table}(run_id)')
        self.db.execute('INSERT OR IGNORE INTO jobs SELECT id,data FROM runs')
        self.db.commit()

    def close(self):
        self.db.close()

    @contextmanager
    def transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def create_run(self, request, config, parent=None):
        identifier = uuid.uuid4().hex
        data = dict(id=identifier, request=request, config=config, parent=parent,
                    status='queued', spent=0, created_at=now(), issues=[])
        with self.db:
            self.db.execute('INSERT INTO runs VALUES (?,?)', (identifier,json.dumps(data)))
            self.db.execute('INSERT INTO jobs VALUES (?,?)', (identifier,json.dumps(data)))
        return data

    def run(self, identifier):
        row = self.db.execute('SELECT data FROM runs WHERE id=?',(identifier,)).fetchone()
        if row is None:
            raise ValueError('Unknown run ID')
        return json.loads(row['data'])

    def update_run(self, identifier, **changes):
        with self.transaction():
            data = self.run(identifier)
            data.update(changes, updated_at=now())
            self.db.execute('UPDATE runs SET data=? WHERE id=?',(json.dumps(data),identifier))
            self.db.execute('UPDATE jobs SET data=? WHERE id=?',(json.dumps(data),identifier))
        return data

    def charge(self, identifier, allowance, limit, reserve=0):
        with self.transaction():
            data = self.run(identifier)
            if min(allowance,reserve)<0:
                raise ValueError('Token allowances cannot be negative')
            if data['spent'] + allowance + reserve > limit:
                raise ValueError('Token budget exhausted')
            data['spent'] += allowance
            self.db.execute('UPDATE runs SET data=? WHERE id=?',(json.dumps(data),identifier))
            self.db.execute('UPDATE jobs SET data=? WHERE id=?',(json.dumps(data),identifier))

    def refund(self, identifier, tokens):
        with self.transaction():
            data = self.run(identifier)
            data['spent'] = max(0, data['spent'] - tokens)
            self.db.execute('UPDATE runs SET data=? WHERE id=?',(json.dumps(data),identifier))
            self.db.execute('UPDATE jobs SET data=? WHERE id=?',(json.dumps(data),identifier))

    def create_version(self, run_id, document_id=None, parent=None, feedback=''):
        document_id = document_id or uuid.uuid4().hex
        with self.transaction():
            number = self.db.execute('SELECT COALESCE(MAX(version),0)+1 FROM versions WHERE document_id=?',(document_id,)).fetchone()[0]
            data = dict(document_id=document_id, version=number, run_id=run_id,
                        parent_version=parent, feedback=feedback, status='queued', phase='new',
                        attempt=0, issues=[], created_at=now())
            self.db.execute('INSERT INTO versions VALUES (?,?,?,?)',(document_id,number,run_id,json.dumps(data)))
        return data

    def version(self, document_id, number):
        row = self.db.execute('SELECT data FROM versions WHERE document_id=? AND version=?',(document_id,number)).fetchone()
        if row is None:
            raise ValueError('Unknown document version')
        return json.loads(row['data'])

    def versions(self, run_id):
        return [json.loads(r['data']) for r in self.db.execute('SELECT data FROM versions WHERE run_id=? ORDER BY rowid',(run_id,))]

    def update_version(self, document_id, number, **changes):
        with self.transaction():
            data = self.version(document_id,number)
            data.update(changes, updated_at=now())
            self.db.execute('UPDATE versions SET data=? WHERE document_id=? AND version=?',(json.dumps(data),document_id,number))
        return data

    def event(self, kind, run_id, **data):
        identifier = uuid.uuid4().hex
        data = dict(data, id=identifier, kind=kind, run_id=run_id, created_at=now())
        with self.db:
            self.db.execute('INSERT INTO events VALUES (?,?,?,?)',(identifier,kind,run_id,json.dumps(data)))
            self.db.execute('INSERT INTO execution_logs VALUES (?,?,?)',(identifier,run_id,json.dumps(data)))
        return data

    def save_record(self, table, run_id, data, identifier=None):
        if table not in RECORD_TABLES:
            raise ValueError('Unknown record table')
        if not isinstance(data,dict):
            raise ValueError('Record data must be a mapping')
        if table in {'identities','organizations','artifacts','ground_truth'} and data.get('synthetic') is not True:
            raise ValueError('Synthetic provenance is required')
        self.run(run_id)
        identifier = identifier or uuid.uuid4().hex
        record = dict(data, id=identifier, run_id=run_id, recorded_at=now())
        with self.db:
            self.db.execute(f'INSERT INTO {table} VALUES (?,?,?)',(identifier,run_id,json.dumps(record)))
        return record

    def record(self, table, identifier):
        if table not in RECORD_TABLES:
            raise ValueError('Unknown record table')
        row=self.db.execute(f'SELECT data FROM {table} WHERE id=?',(identifier,)).fetchone()
        if row is None:
            raise ValueError('Unknown record ID')
        return json.loads(row['data'])

    def records(self, table, run_id):
        if table not in RECORD_TABLES:
            raise ValueError('Unknown record table')
        return [json.loads(row['data']) for row in self.db.execute(
            f'SELECT data FROM {table} WHERE run_id=? ORDER BY rowid',(run_id,))]

    def events(self, run_id, kind=None):
        sql = 'SELECT data FROM events WHERE run_id=?'
        args = [run_id]
        if kind:
            sql += ' AND kind=?'
            args.append(kind)
        return [json.loads(r['data']) for r in self.db.execute(sql+' ORDER BY rowid',args)]

    def commit_decision(self, document_id, number, action, **details):
        with self.transaction():
            data=self.version(document_id,number)
            decision=dict(action=action,document_id=document_id,version=number,
                          pdf_hash=data['pdf_hash'],decided_at=now(),**details)
            data.update(status='accepted' if action=='accept' else 'rejected',decision=decision)
            self.db.execute('UPDATE versions SET data=? WHERE document_id=? AND version=?',
                            (json.dumps(data),document_id,number))
            event=dict(decision,id=uuid.uuid4().hex,kind='decision',run_id=data['run_id'])
            self.db.execute('INSERT INTO events VALUES (?,?,?,?)',
                            (event['id'],'decision',data['run_id'],json.dumps(event)))
        return data

    def create_package(self, owner_type, owner_id, request, slots, source_root):
        if owner_type not in {'pdf_run','artifact_job'} or len(slots)<2 or len(slots)!=request['quantity']:
            raise ValueError('Invalid connected package owner or quantity')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',owner_id):
            raise ValueError('Package owner ID is unsafe')
        source_root=str(Path(source_root).resolve())
        if owner_type=='pdf_run':
            self.run(owner_id)
            for slot in slots:
                version=self.version(slot['document_id'],slot['version'])
                if version['run_id']!=owner_id or version['index']+1!=slot['index']:
                    raise ValueError('Package document belongs to a different run or order')
            keys=[(slot['document_id'],slot['version']) for slot in slots]
        else:
            if request.get('job_id')!=owner_id or Path(source_root).name!=owner_id or Path(source_root).parent.name!='generated':
                raise ValueError('Package job must match its request and exact generation root')
            keys=[slot['artifact_id'] for slot in slots]
            if any(slot['artifact_id']!=f"ART_{slot['index']:06d}" for slot in slots):
                raise ValueError('Package artifact membership must be unique and ordered')
        if len(set(keys))!=len(keys) or [slot['index'] for slot in slots]!=list(range(1,len(slots)+1)):
            raise ValueError('Package membership must be unique and ordered')
        with self.transaction():
            existing=self.db.execute('SELECT data FROM packages WHERE owner_type=? AND owner_id=?',(owner_type,owner_id)).fetchone()
            if existing:
                data=json.loads(existing['data'])
                if data['request']!=request or (data.get('history') or [data])[0]['slots']!=slots or data['source_root']!=source_root:
                    raise ValueError('Package owner is already bound to different exact membership')
                return data
            identifier='PKG_'+uuid.uuid4().hex
            data=dict(package_id=identifier,owner_type=owner_type,owner_id=owner_id,request=request,slots=slots,
                      source_root=source_root,status='generating',members=[dict(slot,generation_status='queued',review_state='pending',files=[]) for slot in slots],synthetic=True,created_at=now())
            self.db.execute('INSERT INTO packages VALUES (?,?,?,?)',(identifier,owner_type,owner_id,json.dumps(data)))
        return data

    def package(self, identifier):
        row=self.db.execute('SELECT data FROM packages WHERE id=?',(identifier,)).fetchone()
        if row is None:
            raise ValueError('Unknown package ID')
        return json.loads(row['data'])

    def update_package_members(self, identifier, members):
        with self.transaction():
            data=self.package(identifier)
            if data.get('decision') or data.get('history') or data['status']=='blocked':
                raise ValueError('Package review selection is managed by package-status and revision')
            if len(members)>len(data['slots']):
                raise ValueError('Package has unexpected members')
            from .packages import source_file
            paths=[]
            for slot,member in zip(data['slots'],members):
                if any(member.get(key)!=value for key,value in slot.items()):
                    raise ValueError('Package member does not match its reserved owner order')
                if member['generation_status']=='pending_human_review' and (not member['files'] or member['review_state']!='pending'):
                    raise ValueError('Package member is incomplete or already decided')
                if data['owner_type']=='pdf_run':
                    version=self.version(slot['document_id'],slot['version'])
                    if version['run_id']!=data['owner_id'] or version['status']!=member['generation_status']:
                        raise ValueError('Package document state or run does not match saved version')
                    member_root=Path(data['source_root'])/slot['document_id']/str(slot['version'])
                    if member['files'] and (len(member['files'])!=1 or member['files'][0]['path']!=version.get('pdf_path') or member['files'][0]['sha256']!=version.get('pdf_hash')):
                        raise ValueError('Package PDF does not match its exact saved version')
                else:
                    member_root=Path(data['source_root'])
                    source=member_root/(slot['artifact_id']+'.json')
                    source_file(str(source),None,member_root,'json','internal')
                    from .packages import artifact_member
                    saved=json.loads(source.read_text())
                    if saved.get('batch_quantity')!=len(data['slots']) or artifact_member(saved,data['owner_id'],member_root,identifier)!=member:
                        raise ValueError('Package member does not match its saved job artifact')
                for file in member['files']+[member[key] for key in ('source_record','capture_manifest') if key in member]:
                    if file['format'] not in {'pdf','png','html','json'}:
                        raise ValueError('Unsupported package file format')
                    source_file(file['path'],file['sha256'],member_root,file['format'],file['role'])
                paths.extend(file['path'] for file in member['files'])
            if len(paths)!=len(set(paths)):
                raise ValueError('Package deliverable paths must be unique')
            complete=len(members)==len(data['slots']) and all(member['generation_status']=='pending_human_review' for member in members)
            if members==data['members']:
                return data
            data.update(members=members+[dict(slot,generation_status='queued',review_state='pending',files=[]) for slot in data['slots'][len(members):]],
                        status='pending_human_review' if complete else 'incomplete',updated_at=now())
            self.db.execute('UPDATE packages SET data=? WHERE id=?',(json.dumps(data),identifier))
        return data

    def member_package(self, document_id=None, version=None, job_id=None, artifact_id=None):
        for row in self.db.execute('SELECT data FROM packages'):
            package=json.loads(row['data'])
            for selection in [package,*package.get('history',[])]:
                if artifact_id and selection['owner_id']!=job_id:
                    continue
                for slot in selection['slots']:
                    if document_id and slot.get('document_id')==document_id and slot.get('version')==version or artifact_id and slot.get('artifact_id')==artifact_id:
                        return package['package_id']
        return None
