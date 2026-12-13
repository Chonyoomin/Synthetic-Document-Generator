import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from time import sleep


_INITIALIZATION_LOCK=Lock()


def select_message_count(request, story_index=1, seed=0, job_id='', *, one_sided=False, selected_count=None):
    if getattr(request,'category',None)!='messaging' or getattr(request,'message_count',None) is None:
        raise ValueError('A messaging request with message_count is required')
    if type(story_index) is not int or story_index<1 or type(seed) is not int or not isinstance(job_id,str):
        raise ValueError('Message count selection needs a positive story index, integer seed and job ID')
    if type(one_sided) is not bool:
        raise ValueError('One-sided selection must be a boolean')
    minimum=request.message_count.minimum
    maximum=request.message_count.maximum
    if request.participants and not one_sided and request.platform!='ai_chatbot':
        minimum=max(minimum,request.participants.minimum)
    if minimum>maximum:
        raise ValueError('Minimum active participants cannot exceed the maximum message count')
    if selected_count is not None:
        if type(selected_count) is not int or not minimum<=selected_count<=maximum:
            raise ValueError('Saved message count is outside the feasible request bounds')
        return selected_count
    key=f'{seed}:{job_id or request.job_id or ""}:{story_index}:message_count'
    return minimum+int(hashlib.sha256(key.encode()).hexdigest(),16)%(maximum-minimum+1)


def confirmation_fingerprint(request_dict,selected_counts,seed,job_id,revision_identity=''):
    if not isinstance(request_dict,dict) or not isinstance(selected_counts,list) or not selected_counts or any(type(value) is not int or value<1 for value in selected_counts):
        raise ValueError('Confirmation requires a normalized request and positive selected counts')
    if type(seed) is not int or not isinstance(job_id,str) or not job_id or not isinstance(revision_identity,str):
        raise ValueError('Confirmation requires an integer seed, job ID and revision identity')
    payload=dict(version=1,request=request_dict,selected_counts=selected_counts,seed=seed,
                 job_id=job_id,revision_identity=revision_identity)
    try:
        canonical=json.dumps(payload,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    except (TypeError,ValueError) as error:
        raise ValueError('Confirmation request must contain JSON values') from error
    return hashlib.sha256(canonical.encode()).hexdigest()


def _now():
    return datetime.now(timezone.utc).isoformat()


class ConfirmationLedger:
    def __init__(self,path):
        path=Path(path).absolute()
        if path.suffix!='.sqlite' or any(parent.is_symlink() for parent in (path,*path.parents)):
            raise ValueError('Confirmation database path must be a local non-symlink SQLite file')
        path.parent.mkdir(parents=True,exist_ok=True)
        if path.exists() and (not path.is_file() or path.is_symlink()):
            raise ValueError('Confirmation database path is unsafe')
        self.path=path
        for attempt in range(4):
            db=sqlite3.connect(path,timeout=3)
            db.row_factory=sqlite3.Row
            try:
                with _INITIALIZATION_LOCK:
                    mode=db.execute('PRAGMA journal_mode=WAL').fetchone()[0]
                    if mode.lower()!='wal':
                        raise sqlite3.OperationalError('Confirmation database journal mode is busy')
                    db.execute('CREATE TABLE IF NOT EXISTS confirmations (confirmation_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL UNIQUE, data TEXT NOT NULL)')
                    db.commit()
                self.db=db
                return
            except sqlite3.OperationalError as error:
                db.close()
                if attempt==3 or 'locked' not in str(error).lower() and 'busy' not in str(error).lower():
                    raise
                sleep(.05*(attempt+1))
            except BaseException:
                db.close()
                raise

    def close(self):
        self.db.close()

    @contextmanager
    def _transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def get(self,confirmation_id):
        if not isinstance(confirmation_id,str) or not confirmation_id:
            raise ValueError('Confirmation ID is required')
        row=self.db.execute('SELECT data FROM confirmations WHERE confirmation_id=?',(confirmation_id,)).fetchone()
        if row is None:
            raise ValueError('Unknown confirmation ID')
        return json.loads(row['data'])

    def create_pending(self,request,selected_counts,seed,job_id,execution,revision_identity=''):
        if not isinstance(execution,dict):
            raise ValueError('Confirmation execution must be a mapping')
        fingerprint=confirmation_fingerprint(request,selected_counts,seed,job_id,revision_identity)
        try:
            normalized_request=json.loads(json.dumps(request,sort_keys=True,ensure_ascii=False,allow_nan=False))
            normalized_execution=json.loads(json.dumps(execution,sort_keys=True,ensure_ascii=False,allow_nan=False))
        except (TypeError,ValueError) as error:
            raise ValueError('Confirmation execution must contain JSON values') from error
        with self._transaction():
            row=self.db.execute('SELECT data FROM confirmations WHERE fingerprint=?',(fingerprint,)).fetchone()
            if row is not None:
                existing=json.loads(row['data'])
                if existing['execution']!=normalized_execution:
                    raise ValueError('Confirmation execution conflicts with an existing selected plan')
                return existing
            record=dict(confirmation_id=uuid.uuid4().hex,fingerprint=fingerprint,status='confirmation_required',
                        request=normalized_request,selected_counts=list(selected_counts),seed=seed,job_id=job_id,
                        execution=normalized_execution,revision_identity=revision_identity,
                        created_at=_now(),decision_at=None)
            self.db.execute('INSERT INTO confirmations VALUES (?,?,?)',
                            (record['confirmation_id'],fingerprint,json.dumps(record,sort_keys=True)))
            return record

    def _decide(self,confirmation_id,fingerprint,status):
        if not isinstance(fingerprint,str) or len(fingerprint)!=64:
            raise ValueError('Expected confirmation fingerprint is required')
        with self._transaction():
            record=self.get(confirmation_id)
            if record['fingerprint']!=fingerprint:
                raise ValueError('Confirmation fingerprint is stale or unrelated')
            if record['status']==status:
                return record
            if record['status']!='confirmation_required':
                raise ValueError('Confirmation has already received a different decision')
            record=dict(record,status=status,decision_at=_now())
            self.db.execute('UPDATE confirmations SET data=? WHERE confirmation_id=?',
                            (json.dumps(record,sort_keys=True),confirmation_id))
            return record

    def confirm(self,confirmation_id,fingerprint):
        return self._decide(confirmation_id,fingerprint,'confirmed')

    def cancel(self,confirmation_id,fingerprint):
        return self._decide(confirmation_id,fingerprint,'canceled')
