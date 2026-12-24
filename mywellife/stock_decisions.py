"""Private append-only review journal. New accounts need no migration on read."""
from datetime import datetime
from decimal import Decimal
import hashlib
import json
import re

from .stock import BEIJING

INTENTS = ('计划内分批', '固定计划', '依据更新', '减仓或退出', '待核实', '其他')


def versions(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_decisions'").fetchone():
        return {}
    out = {}
    for rid, payload in db.execute('SELECT trade_id, payload FROM stock_decisions ORDER BY rowid'):
        out.setdefault(rid, []).append(json.loads(payload))
    return out


def revision(db, rid):
    return db.execute("SELECT coalesce(max(id),0) FROM stock_revisions WHERE object_type='stock_record' AND object_id=?",
                      (str(rid),)).fetchone()[0]


def _validate(ledger, fields):
    if not isinstance(fields, dict) or set(fields) != {'intent','basis','invalid','budget','due','reviewed'}:
        raise ValueError('请检查决策字段。')
    note = dict(fields)
    for field in ('intent','basis','invalid','budget','due'):
        if not isinstance(note[field], str) or len(note[field]) > 500:
            raise ValueError('决策文本每项最多 500 字。')
        note[field] = note[field].strip()
    if note['intent'] not in INTENTS or not note['basis'] or type(note['reviewed']) is not bool:
        raise ValueError('请选择决策类型并填写依据。')
    if note['budget']:
        if not re.fullmatch(r'[0-9]{1,14}(?:\.[0-9]{1,2})?', note['budget']) or Decimal(note['budget']) <= 0:
            raise ValueError('投入上限须为正数，最多两位小数。')
    if note['due']:
        ledger._day(note['due'])
    return note


def save_decision(ledger, data, create_trade=None):
    """The transaction also covers an optional new trade, including network retries."""
    op = data.get('operation')
    if not isinstance(op, str) or not re.fullmatch('[A-Za-z0-9-]{16,80}', op):
        raise ValueError('请刷新并重新核实本次操作。')
    fields = _validate(ledger, data.get('decision'))
    signature = hashlib.sha256(json.dumps(
        {k:v for k,v in data.items() if k != 'csrf_token'}, sort_keys=True).encode()).hexdigest()
    with ledger.command_transaction() as db:
        ledger._history_schema(db)
        db.execute('CREATE TABLE IF NOT EXISTS stock_decisions (operation TEXT PRIMARY KEY, '
                   'fingerprint TEXT NOT NULL, trade_id INTEGER NOT NULL, payload TEXT NOT NULL)')
        existing = db.execute('SELECT fingerprint,trade_id FROM stock_decisions WHERE operation=?',(op,)).fetchone()
        if existing:
            if signature != existing[0]:
                raise ValueError('该操作已保存，内容已变化，请刷新核对。')
            return existing[1]
        rid = create_trade()['id'] if create_trade else data.get('record_id')
        if type(rid) is not int or not 0 < rid < 2**63:
            raise ValueError('成交引用无效。')
        trade = next((r for r in ledger._records(db) if r['id']==rid and r['kind'] in ('buy','sell')), None)
        if not trade:
            raise ValueError('成交已变更或不存在，请刷新核对。')
        rev = revision(db, rid)
        n = db.execute('SELECT count(*) FROM stock_decisions WHERE trade_id=?',(rid,)).fetchone()[0]
        if not create_trade and (type(data.get('version')) is not int or data['version'] != n
                                 or type(data.get('revision')) is not int or data['revision'] != rev):
            raise ValueError('成交或决策已更新，请重新查看后再保存。')
        now = datetime.now(BEIJING)
        if fields['due'] and fields['due'] < trade['occurred_at'][:10]:
            raise ValueError('复核日期不能早于成交日。')
        origin = '随成交录入' if create_trade and now.date().isoformat()==trade['occurred_at'][:10] else '事后补记'
        fields.update(origin=origin, recorded=now.isoformat(timespec='seconds'), revision=rev, version=n+1)
        db.execute('INSERT INTO stock_decisions VALUES (?,?,?,?)',
                   (op,signature,rid,json.dumps(fields,ensure_ascii=False)))
        return rid
