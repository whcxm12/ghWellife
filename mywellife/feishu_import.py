"""Bound attachment staging and stock workbook commands; no path or URL inputs."""
from copy import deepcopy
import hashlib
import json
import re
from uuid import uuid4
from .audit import audit_context
from .stock_transactions import StockCommandConflict


def binding_for(config):
    return hashlib.sha256((config.sender_id+'\0'+config.chat_id).encode()).hexdigest()


class WorkbookCommands:
    def __init__(self, ledger, binding):
        self.ledger, self.binding = ledger, binding

    def _schema(self, db):
        db.execute('CREATE TABLE IF NOT EXISTS feishu_workbooks (id TEXT PRIMARY KEY, binding TEXT NOT NULL, message TEXT NOT NULL, digest TEXT NOT NULL, preview TEXT NOT NULL, UNIQUE(binding,message))')

    def upload(self, content, message):
        digest=hashlib.sha256(content).hexdigest()
        with self.ledger.command_transaction() as db:
            self._schema(db)
            old=db.execute('SELECT id,digest,preview FROM feishu_workbooks WHERE binding=? AND message=?',(self.binding,message)).fetchone()
            if old:
                if old[1]!=digest: raise StockCommandConflict('request_conflict')
                return dict(upload_id=old[0],preview=json.loads(old[2]),duplicate=True)
            preview=self.ledger.preview_workbook(content)
            token=uuid4().hex
            db.execute('INSERT INTO feishu_workbooks VALUES (?,?,?,?,?)',(token,self.binding,message,digest,json.dumps(preview,ensure_ascii=False)))
            return dict(upload_id=token,preview=preview,duplicate=False)

    def _load(self, token):
        with self.ledger.command_transaction() as db:
            self._schema(db)
            item=db.execute('SELECT message,preview FROM feishu_workbooks WHERE id=? AND binding=?',(token,self.binding)).fetchone()
            if not item: raise KeyError('attachment')
            return item[0],json.loads(item[1])

    def validate(self, action, payload):
        required={'upload_id'} if action=='import.workbook.query' else {'upload_id','rows'}
        if action not in ('import.workbook','import.workbook.query') or set(payload)!=required:
            raise ValueError('附件导入字段无效。')
        if not isinstance(payload['upload_id'],str) or not re.fullmatch('[a-f0-9]{32}',payload['upload_id']):
            raise ValueError('附件标识无效。')
        if 'rows' in payload:
            if not isinstance(payload['rows'],list) or not 1<=len(payload['rows'])<=10000: raise ValueError('请选择导入行。')
            for row in payload['rows']:
                if not isinstance(row,dict) or not {'sheet','row'}<=set(row) or set(row)-{'sheet','row','updates','historical_reason_confirmed','order_confirmed'}:
                    raise ValueError('选中行字段无效。')
                for key in ('historical_reason_confirmed','order_confirmed'):
                    if key in row and type(row[key]) is not bool: raise ValueError('请逐行确认。')

    def query(self, action, payload, now):
        self.validate(action,payload)
        message,preview=self._load(payload['upload_id'])
        return dict(upload_id=payload['upload_id'],upload_message=message,preview=preview)

    def needs_confirmation(self, action, payload, now): return True

    def _write(self, payload):
        message,preview=self._load(payload['upload_id'])
        with audit_context(actor='bound-owner',platform='feishu',source_reference=message):
            return self.ledger.confirm_workbook(preview['token'],deepcopy(payload['rows']),actor='bound-owner',platform='feishu')

    def preview(self, action, payload, now):
        self.validate(action,payload)
        message,uploaded=self._load(payload['upload_id'])
        with self.ledger.command_transaction() as db:
            version=self.ledger.stock_version(db)
            before=len(self.ledger.snapshot()['audit'])
            db.execute('SAVEPOINT workbook_preview')
            try:
                effect=self._write(payload)
                events=self.ledger.snapshot()['audit'][before:]
                normalized=[dict(sheet=e['after']['import_source']['sheet'],row=e['after']['import_source']['row'],record=e['after']) for e in events if e['operation']=='import']
            finally:
                db.execute('ROLLBACK TO workbook_preview')
                db.execute('RELEASE workbook_preview')
        return dict(upload_id=payload['upload_id'],upload_message=message,rows=deepcopy(payload['rows']),normalized_rows=normalized,effect=effect,stock_version=version)

    def dispatch(self, action, payload, now, *, operation_id, binding, expected_version, valid=True):
        self.validate(action,payload)
        message,uploaded=self._load(payload['upload_id'])
        fingerprint=hashlib.sha256(json.dumps(dict(action=action,payload=payload,binding=binding,upload_message=message,batch=uploaded['token']),sort_keys=True).encode()).hexdigest()
        return self.ledger.apply_command(operation_id,fingerprint,expected_version,lambda:self._write(payload),valid=valid)
