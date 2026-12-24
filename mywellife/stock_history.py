"""Immutable originals and transactional history revisions."""
import copy
import json


def _public_source(item):
    # Old import records also occur inside correction snapshots and revisions.
    if 'batch' in item and 'sheet' in item and 'row' in item:
        item.pop('batch')
        if item.get('receipt_id'):
            item['batch'] = item['receipt_id']
    return item


def read_ledger_entry(payload):
    """Read the public provenance of a ledger entry without changing its original."""
    return json.loads(payload, object_hook=_public_source)


class StockHistoryMixin:
    @staticmethod
    def _history_schema(connection):
        connection.execute('CREATE TABLE IF NOT EXISTS stock_revisions (id INTEGER PRIMARY KEY, object_type TEXT NOT NULL, object_id TEXT NOT NULL, payload TEXT, voided INTEGER NOT NULL, reason TEXT NOT NULL)')

    def _revision(self, connection, kind, key):
        self._history_schema(connection)
        row = connection.execute('SELECT payload,voided FROM stock_revisions WHERE object_type=? AND object_id=? ORDER BY id DESC LIMIT 1',(kind,str(key))).fetchone()
        return (read_ledger_entry(row[0]),bool(row[1])) if row else None

    def _records(self, connection):
        records=[]
        for original in self._all_records(connection):
            revision=self._revision(connection,'stock_record',original['id'])
            if not revision or not revision[1]: records.append(revision[0] if revision else original)
        return records

    def _identity_records(self, connection):
        self._history_schema(connection)
        return self._all_records(connection)+[read_ledger_entry(row[0]) for row in connection.execute("SELECT payload FROM stock_revisions WHERE object_type='stock_record'")]

    def _validate_identity(self, records, record):
        if record['kind'] in ('repo','repo_return'): self._repo_duplicate(records,record)
        for original in records:
            if record.get('broker_id') and record['broker_id'] == original.get('broker_id'):
                raise ValueError(f'券商流水已保留，原记录 #{original["id"]}，请更正或恢复原记录。')

    @staticmethod
    def _audit_events(connection, *, receipts_only=False):
        query = 'SELECT id,payload FROM stock_audit'
        if receipts_only:
            # Skip standalone market imports before decoding their full payloads.
            query += " WHERE instr(payload, 'receipt_id') > 0"
        for row_id, payload in connection.execute(query + ' ORDER BY id'):
            event = read_ledger_entry(payload)
            if receipts_only:
                after = event.get('after') or {}
                source = after.get('import_source') or {}
                if event['operation'] != 'import' or not source.get('receipt_id'):
                    continue
                event['after'] = {k: after[k] for k in ('kind', 'date', 'occurred_at', 'name', 'exchange',
                                                       'code', 'amount', 'quantity') if k in after}
                event['after']['import_source'] = {k: source.get(k) for k in ('receipt_id', 'sheet', 'row')}
            if event['operation'] == 'import_failed':
                event['object_id'] = f'failed-{row_id}'
                after = event.get('after') or {}
                event['after'] = {key: after[key] for key in ('row_count', 'failure_reason') if key in after}
            yield event

    def history(self):
        with self.connect() as connection:
            self._market_schema(connection)
            result=[]
            for original in self._all_records(connection):
                revision=self._revision(connection,'stock_record',original['id'])
                result.append(dict(id=original['id'],original=original,effective=revision[0] if revision else original,voided=revision[1] if revision else False))
            bars=[]
            for row in connection.execute('SELECT payload FROM stock_bars ORDER BY day,exchange,code'):
                original=read_ledger_entry(row[0]);key=self._bar_key(original)
                revision=self._revision(connection,'daily_bar',key)
                bars.append(dict(id=key,original=original,effective=revision[0] if revision else original,voided=revision[1] if revision else False))
            changes=[e for e in self._audit_events(connection) if e['operation'] in ('correct','void','restore')]
            return dict(records=result,daily_bars=bars,changes=changes)

    def _change(self, kind, key, changes, operation, reason, actor, platform):
        if not isinstance(reason,str) or not reason.strip() or len(reason)>2000: raise ValueError('请填写本次更正、作废或恢复原因（最多2000字）。')
        with self.connect() as connection:
            if not connection.in_transaction:
                connection.execute('BEGIN IMMEDIATE')
            self._history_schema(connection)
            if kind == 'stock_record':
                if type(key) is not int: raise ValueError('记录编号无效。')
                originals=self._all_records(connection)
                original=next((r for r in originals if r['id']==key),None)
            else:
                self._market_schema(connection)
                original=next((read_ledger_entry(row[0]) for row in connection.execute('SELECT payload FROM stock_bars') if self._bar_key(read_ledger_entry(row[0]))==key),None)
            if original is None: raise ValueError('原记录不存在。')
            revision=self._revision(connection,kind,key)
            before,voided=revision if revision else (original,False)
            if operation == 'restore' and not voided: raise ValueError('记录尚未作废。')
            if operation != 'restore' and voided: raise ValueError('记录已作废，请先恢复。')
            after=copy.deepcopy(before)
            if operation == 'correct':
                if not isinstance(changes,dict) or not changes: raise ValueError('请选择需要更正的字段。')
                allowed=set(original)&{'occurred_at','exchange','code','name','quantity','price','fee','amount','reason','note','broker_id','record_date','entitlement_cycle_id','allocations','principal','interest','term_days','repo_id','confirmation_id','same_time_order_confirmed','business_order','order_confirmed'} if kind=='stock_record' else {'name','open','high','low','close','volume'}
                if set(changes)-allowed: raise ValueError('包含不可更正字段。')
                after.update(changes)
                if kind=='stock_record':
                    after=self._normalize_record(after)
                    others=[r for r in self._identity_records(connection) if r['id']!=key]
                    # Both original and latest identities remain reserved.
                    others += [r for r in self._records(connection) if r['id']!=key]
                    self._validate_identity(others,after)
                    peers=[r for r in self._records(connection) if r['id']!=key]
                    if after['occurred_at']!=before['occurred_at'] and any(r['occurred_at']==after['occurred_at'] for r in peers) and not after.get('same_time_order_confirmed') and not after.get('order_confirmed'):
                        raise ValueError('业务时间冲突，请确认同秒顺序。')
                else:
                    after=self._bar([after['exchange'],after['code'],after['name'],after['date'],after['open'],after['high'],after['low'],after['close'],str(after['volume'])])
            now_void=operation=='void'
            connection.execute('INSERT INTO stock_revisions(object_type,object_id,payload,voided,reason) VALUES (?,?,?,?,?)',(kind,str(key),json.dumps(after,ensure_ascii=False),int(now_void),reason))
            # Replay everything before audit or commit; exceptions roll back the revision too.
            self._state(copy.deepcopy(self._records(connection)))
            self._market_audit(connection,actor,platform,operation,kind,key,dict(record=before,voided=voided),dict(record=after,voided=now_void,reason=reason))
        return dict(saved=True)

    def correct_record(self, record_id, changes, *, reason, actor, platform='web'):
        return self._change('stock_record',record_id,changes,'correct',reason,actor,platform)

    def void_record(self, record_id, *, reason, actor, platform='web'):
        return self._change('stock_record',record_id,None,'void',reason,actor,platform)

    def restore_record(self, record_id, *, reason, actor, platform='web'):
        return self._change('stock_record',record_id,None,'restore',reason,actor,platform)

    @staticmethod
    def _bar_key(bar): return ':'.join((bar['exchange'],bar['code'],bar['date']))

    def _recent_bars(self, connection, cutoff, exchange, code, limit):
        # The primary key supports a backwards range scan. Count only live prices
        # so a voided close falls back to the preceding effective market day.
        rows = connection.execute(
            'SELECT day,payload FROM stock_bars WHERE exchange=? AND code=? AND day<=? ORDER BY day DESC',
            (exchange, code, cutoff))
        bars = []
        for day, payload in rows:
            revision = self._revision(connection, 'daily_bar', f'{exchange}:{code}:{day}')
            if revision and revision[1]:
                continue
            bars.append(revision[0] if revision else read_ledger_entry(payload))
            if len(bars) == limit:
                break
        return bars[::-1]

    def _history_bars(self, connection, cutoff):
        bars=[]
        for row in connection.execute('SELECT payload FROM stock_bars WHERE day<=? ORDER BY day,exchange,code',(cutoff,)):
            original=read_ledger_entry(row[0]);revision=self._revision(connection,'daily_bar',self._bar_key(original))
            if not revision or not revision[1]: bars.append(revision[0] if revision else original)
        return bars

    def correct_daily_bar(self, exchange, code, day, changes, *, reason, actor, platform='web'):
        self._stock_key(exchange,code); self._day(day)
        return self._change('daily_bar',':'.join((exchange,code,day)),changes,'correct',reason,actor,platform)

    def void_daily_bar(self, exchange, code, day, *, reason, actor, platform='web'):
        self._stock_key(exchange,code); self._day(day)
        return self._change('daily_bar',':'.join((exchange,code,day)),None,'void',reason,actor,platform)

    def restore_daily_bar(self, exchange, code, day, *, reason, actor, platform='web'):
        self._stock_key(exchange,code); self._day(day)
        return self._change('daily_bar',':'.join((exchange,code,day)),None,'restore',reason,actor,platform)
