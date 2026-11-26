"""Durable caption attempt outcomes: an unresolved launch is never replayed."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
import time

from tubeforge.claude_budget import BudgetExceededError
from tubeforge.providers.content.host_runner_protocol import HostRunnerSuccess

CONTRACT='clip-caption-receipts-v1'
MAX_RESULT_BYTES=2_000_000


class CaptionReceiptError(ValueError):
    invocation_started=True


def reused(result):
    return result.model_copy(update={'usage':{},'provenance':{**result.provenance,
        'receipt_reused':True,'model_calls':0,'original_usage':result.usage}})


class CaptionReceiptStore:
    def __init__(self,root):
        self.root=Path(root)
        self.path=self.root/'caption-calls.sqlite3'

    @staticmethod
    def key(request):
        return request.call_id or request.identity

    @contextmanager
    def database(self,*,readonly=False):
        if not readonly:
            self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        if readonly:
            from urllib.parse import quote
            db=sqlite3.connect('file:'+quote(str(self.path.resolve()))+'?mode=ro',uri=True,timeout=0)
        else:
            db=sqlite3.connect(self.path,timeout=0)
            self.path.chmod(0o600)
            db.execute('''CREATE TABLE IF NOT EXISTS caption_calls (
                call_id TEXT PRIMARY KEY, request_identity TEXT NOT NULL, runtime_identity TEXT NOT NULL,
                state TEXT NOT NULL, result_json TEXT, result_sha256 TEXT,
                created_at REAL NOT NULL, finished_at REAL)''')
        db.row_factory=sqlite3.Row
        try:yield db
        finally:db.close()

    def view(self,row,request,runtime_identity):
        if row['request_identity']!=request.identity or row['runtime_identity']!=runtime_identity:
            raise CaptionReceiptError('Caption attempt is bound to different source input or host resources; no new call started')
        result=None
        if row['result_json'] is not None:
            encoded=row['result_json'].encode()
            if len(encoded)>MAX_RESULT_BYTES or hashlib.sha256(encoded).hexdigest()!=row['result_sha256']:
                raise CaptionReceiptError('Saved caption outcome failed its integrity check; no new call started')
            result=json.loads(row['result_json'])
        return {'receipt_contract':CONTRACT,'call_id':row['call_id'],'request_identity':request.identity,
                'state':row['state'],'result':result if row['state']=='succeeded' else None,
                'failure':result if row['state']=='failed' else None}

    def inspect(self,request,runtime_identity):
        if not self.path.is_file():
            return {'receipt_contract':CONTRACT,'call_id':self.key(request),'request_identity':request.identity,
                    'state':'not_found','result':None,'failure':None}
        try:
            with self.database(readonly=True) as db:
                row=db.execute('SELECT * FROM caption_calls WHERE call_id=?',(self.key(request),)).fetchone()
                if row:return self.view(row,request,runtime_identity)
        except sqlite3.OperationalError as error:
            raise CaptionReceiptError('Caption outcome storage is busy or unavailable; inspect again without replaying') from error
        return {'receipt_contract':CONTRACT,'call_id':self.key(request),'request_identity':request.identity,
                'state':'not_found','result':None,'failure':None}

    def execute(self,request,runtime_identity,*,check,invoke):
        key=self.key(request)
        try:
            with self.database() as db:
                db.execute('BEGIN IMMEDIATE')
                row=db.execute('SELECT * FROM caption_calls WHERE call_id=?',(key,)).fetchone()
                if row:
                    view=self.view(row,request,runtime_identity)
                    if view['state']=='succeeded':return reused(HostRunnerSuccess.model_validate(view['result']))
                    if view['state']!='not_started':
                        raise CaptionReceiptError('Caption attempt is failed or unresolved; inspect its outcome before explicitly admitting a new attempt. No automatic paid repair.')
                check()  # Proven pre-launch refusal creates no new running attempt.
                if row:
                    db.execute("UPDATE caption_calls SET state='unresolved',result_json=NULL,result_sha256=NULL WHERE call_id=?",(key,))
                else:
                    db.execute('INSERT INTO caption_calls(call_id,request_identity,runtime_identity,state,created_at) VALUES(?,?,?,?,?)',
                               (key,request.identity,runtime_identity,'unresolved',time.time()))
                db.commit()
        except sqlite3.OperationalError as error:
            raise CaptionReceiptError('Caption outcome storage is busy; inspect before retrying dispatch') from error
        try:
            result=invoke()
            result=result.model_copy(update={'provenance':{**result.provenance,'receipt_contract':CONTRACT,'call_id':key}})
            state='succeeded';body=result.model_dump(mode='json')
        except BudgetExceededError:
            # The CLI adapter proves no launch occurred. The same attempt may retry after headroom returns.
            self.finish(key,'not_started',None)
            raise
        except Exception as error:
            evidence=getattr(error,'caption_evidence',None)
            message=('Caption output does not match the current phrase contract' if evidence is not None
                     else 'Caption invocation failed')
            self.finish(key,'failed',{'code':'invalid_output','message':'Caption invocation failed; no automatic paid repair',
                                      'error_type':type(error).__name__,'invocation_started':True,
                                      'evidence':evidence})
            raise CaptionReceiptError(message+'; no automatic paid repair. Inspect the saved outcome.') from error
        self.finish(key,state,body)
        return result

    def finish(self,key,state,body):
        encoded=json.dumps(body,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False) if body is not None else None
        if encoded is not None and len(encoded.encode())>MAX_RESULT_BYTES:
            raise CaptionReceiptError('Caption result exceeds persistence bounds; attempt remains unresolved')
        try:
            with self.database() as db:
                db.execute('BEGIN IMMEDIATE')
                changed=db.execute("UPDATE caption_calls SET state=?,result_json=?,result_sha256=?,finished_at=? WHERE call_id=? AND state='unresolved'",
                    (state,encoded,hashlib.sha256(encoded.encode()).hexdigest() if encoded else None,time.time(),key)).rowcount
                if changed!=1:raise CaptionReceiptError('Caption attempt changed before result persistence; inspect before replaying')
                db.commit()
        except sqlite3.OperationalError as error:
            raise CaptionReceiptError('Caption result could not be committed; attempt remains unresolved and will not replay') from error
