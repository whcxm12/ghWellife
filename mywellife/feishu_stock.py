"""Explicit stock business commands for the authenticated private bridge."""
from copy import deepcopy
import hashlib
import json

_ORDER = {'note', 'same_time_order_confirmed'}
_TRADE = {'exchange', 'code', 'quantity', 'price', 'fee', 'occurred_at', 'reason'}
_DISTRIBUTION = {'exchange', 'code', 'occurred_at'}
_DISTRIBUTION_OPTIONAL = _ORDER | {'name', 'record_date', 'cycle_id', 'broker_id'}
_SCHEMAS = {
    'stock.query': (set(), {'cutoff', 'exchange', 'code', 'cycle_id'}),
    'stock.history.query': (set(), {'voided'}),
    'stock.period.query': ({'period'}, {'anchor'}),
    'stock.funding': ({'kind', 'amount', 'occurred_at'}, _ORDER),
    'stock.buy': (_TRADE, _ORDER | {'name', 'broker_id'}),
    'stock.sell': (_TRADE, _ORDER | {'name', 'broker_id'}),
    'stock.dividend': (_DISTRIBUTION | {'amount'}, _DISTRIBUTION_OPTIONAL),
    'stock.dividend_tax': (_DISTRIBUTION | {'amount'}, _DISTRIBUTION_OPTIONAL),
    'stock.bonus_shares': (_DISTRIBUTION | {'quantity', 'record_date'}, _DISTRIBUTION_OPTIONAL | {'allocations'}),
    'stock.repo': ({'code', 'term_days', 'principal', 'fee', 'occurred_at', 'reason', 'confirmation_id'}, _ORDER | {'broker_id'}),
    'stock.repo_return': ({'repo_id', 'amount', 'interest', 'occurred_at', 'confirmation_id'}, _ORDER),
    'stock.watch': ({'exchange', 'code'}, {'name'}),
    'stock.correct': ({'record_id', 'changes', 'reason', 'version'}, set()),
    'stock.void': ({'record_id', 'reason', 'version'}, set()),
    'stock.restore': ({'record_id', 'reason', 'version'}, set()),
    'stock.bar.correct': ({'exchange', 'code', 'day', 'changes', 'reason', 'version'}, set()),
    'stock.bar.void': ({'exchange', 'code', 'day', 'reason', 'version'}, set()),
    'stock.bar.restore': ({'exchange', 'code', 'day', 'reason', 'version'}, set()),
}


class StockInputRequired(ValueError):
    def __init__(self, fields):
        self.fields = sorted(fields)


class StockCommands:
    def __init__(self, ledger):
        self.ledger = ledger

    def validate(self, action, payload):
        if action not in _SCHEMAS or not isinstance(payload, dict):
            raise ValueError('股票动作无效。')
        required, optional = _SCHEMAS[action]
        if set(payload) - required - optional:
            raise ValueError('包含不支持的股票字段。')
        missing = {k for k in required if k not in payload or payload[k] is None or payload[k] == ''}
        if action in ('stock.buy', 'stock.sell') and isinstance(payload.get('occurred_at'), str) and len(payload['occurred_at']) == 10:
            missing.add('occurred_at')
        if missing:
            raise StockInputRequired(missing)
        if action == 'stock.funding' and payload['kind'] not in ('deposit', 'withdrawal'):
            raise ValueError('资金方向无效。')
        if 'version' in payload and (not isinstance(payload['version'], str) or len(payload['version']) != 64):
            raise ValueError('请先读取最新账本版本。')
        if 'record_id' in payload and (type(payload['record_id']) is not int or payload['record_id'] <= 0):
            raise ValueError('记录编号无效。')
        if action == 'stock.query':
            if ('exchange' in payload) != ('code' in payload):
                raise StockInputRequired({'exchange', 'code'} - set(payload))
            if 'exchange' in payload:
                self.ledger._stock_key(payload['exchange'], payload['code'])
            if 'cycle_id' in payload and (type(payload['cycle_id']) is not int or payload['cycle_id'] <= 0 or 'code' not in payload):
                raise ValueError('周期查询须指定股票与周期编号。')
        if 'voided' in payload and type(payload['voided']) is not bool:
            raise ValueError('作废筛选无效。')

    def query(self, action, payload, now):
        self.validate(action, payload)
        with self.ledger.command_transaction() as connection:
            version = self.ledger.stock_version(connection)
            if action == 'stock.history.query':
                history = self.ledger.history()
                if 'voided' in payload:
                    for key in ('records', 'daily_bars'):
                        history[key] = [r for r in history[key] if r['voided'] == payload['voided']]
                return {'history': history, 'version': version}
            if action == 'stock.period.query':
                return {'report': self.ledger.period_profit(**payload), 'version': version}
            if action != 'stock.query':
                raise ValueError('请使用查询动作。')
            state = self.ledger.snapshot(payload.get('cutoff'))
            if 'exchange' in payload:
                def matches(item):
                    return item.get('exchange') == payload['exchange'] and item.get('code') == payload['code']
                for key in ('stocks', 'holdings', 'watchlist', 'records', 'daily_bars', 'unvalued_holdings'):
                    state[key] = [item for item in state[key] if matches(item)]
                if 'cycle_id' in payload:
                    state['records'] = [r for r in state['records'] if r.get('cycle_id') == payload['cycle_id'] or payload['cycle_id'] in r.get('entitlement_cycle_ids',[])]
                    for stock in state['stocks']:
                        stock['cycles'] = [c for c in stock['cycles'] if c['id'] == payload['cycle_id']]
            return {'snapshot': state, 'version': version}

    def needs_confirmation(self, action, payload, now):
        self.validate(action, payload)
        return action in ('stock.funding', 'stock.buy', 'stock.sell', 'stock.dividend',
            'stock.dividend_tax', 'stock.bonus_shares', 'stock.repo', 'stock.repo_return', 'stock.watch')

    def preview(self, action, payload, now):
        self.validate(action, payload)
        with self.ledger.command_transaction() as connection:
            version = self.ledger.stock_version(connection)
            connection.execute('SAVEPOINT stock_preview')
            try:
                effect = self._write(action, deepcopy(payload))
            finally:
                connection.execute('ROLLBACK TO stock_preview')
                connection.execute('RELEASE stock_preview')
            return {'action': action, 'fields': deepcopy(payload), 'effect': effect, 'stock_version': version}

    def _write(self, action, payload):
        identity = {'actor': 'bound-owner', 'platform': 'feishu'}
        if action == 'stock.funding':
            return {'record': self.ledger.add_funding(**payload, **identity)}
        if action == 'stock.buy':
            return {'record': self.ledger.add_buy(**payload, **identity)}
        if action == 'stock.sell':
            return {'record': self.ledger.add_sell(**payload, **identity)}
        if action == 'stock.dividend':
            return {'record': self.ledger.add_dividend(**payload, **identity)}
        if action == 'stock.dividend_tax':
            return {'record': self.ledger.add_dividend_tax(**payload, **identity)}
        if action == 'stock.bonus_shares':
            return {'record': self.ledger.add_bonus_shares(**payload, **identity)}
        if action == 'stock.repo':
            return {'record': self.ledger.add_repo(**payload, **identity)}
        if action == 'stock.repo_return':
            return {'record': self.ledger.settle_repo(**payload, **identity)}
        if action == 'stock.watch':
            self.ledger.add_watchlist(**payload, **identity)
            return {'saved': True}
        payload = {k: v for k, v in payload.items() if k != 'version'}
        if action == 'stock.correct':
            return self.ledger.correct_record(**payload, **identity)
        if action == 'stock.void':
            return self.ledger.void_record(**payload, **identity)
        if action == 'stock.restore':
            return self.ledger.restore_record(**payload, **identity)
        if action == 'stock.bar.correct':
            return self.ledger.correct_daily_bar(**payload, **identity)
        if action == 'stock.bar.void':
            return self.ledger.void_daily_bar(**payload, **identity)
        if action == 'stock.bar.restore':
            return self.ledger.restore_daily_bar(**payload, **identity)
        raise ValueError('股票动作无效。')

    def dispatch(self, action, payload, now, *, operation_id, binding, expected_version, valid=True):
        self.validate(action, payload)
        fingerprint = hashlib.sha256(json.dumps(dict(action=action, payload=payload, binding=binding), sort_keys=True).encode()).hexdigest()
        return self.ledger.apply_command(operation_id, fingerprint, expected_version,
            lambda: self._write(action, deepcopy(payload)), valid=valid)
