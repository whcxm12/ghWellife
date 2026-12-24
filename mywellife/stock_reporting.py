"""Read-only period reporting over the effective public ledger snapshots.

Trade rows are additive event contributions: sales own realized matches,
remaining purchase/bonus lots own valuation changes, cash receipts own dividends.
The same sale match is never summed from both purchase and sale records.
"""
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal, localcontext


class StockReportingMixin:
    def period_profit(self, period='month', anchor=None, *, start=None, end=None):
        from .stock import BEIJING, money
        from datetime import datetime
        requested_start, requested_end = start, end
        anchor = date.fromisoformat(self._day(anchor)) if anchor else datetime.now(BEIJING).date()
        if period not in ('month', 'quarter', 'year'):
            raise ValueError('请选择月、季或年。')
        month = anchor.month if period == 'month' else ((anchor.month - 1) // 3 * 3 + 1 if period == 'quarter' else 1)
        last_month = month + (0 if period == 'month' else 2 if period == 'quarter' else 11)
        start = date(anchor.year, month, 1)
        end = date(anchor.year, last_month, monthrange(anchor.year, last_month)[1])
        if requested_start is not None or requested_end is not None:
            if requested_start is None or requested_end is None: raise ValueError('请填写完整起止日期。')
            start, end = date.fromisoformat(self._day(requested_start)), date.fromisoformat(self._day(requested_end))
            if start > end or start.year < 2: raise ValueError('起止日期范围无效。')
        opening_day = (start - timedelta(days=1)).isoformat()
        before = self.snapshot(opening_day, view='workspace')
        after = self.snapshot(end.isoformat(), view='workspace')
        fields = ('realized', 'opening_unrealized', 'closing_unrealized', 'net_dividend')
        def row(**identity):
            return dict(**identity, **{f: Decimal(0) for f in fields}, opening_prices=[], closing_prices=[], missing_prices=[])
        stocks, cycles, trades = {}, {}, {}
        total = row(label='全部股票')
        def targets(record):
            key = record['exchange'] + record['code']
            sid = record.get('cycle_id')
            return (total,
                stocks.setdefault(key, row(key=key, label=record.get('name') or key)),
                cycles.setdefault((key, sid), row(key=key, cycle_id=sid, label=f'{key} · 周期 {sid or "待确认"}')),
                trades.setdefault(record['id'], row(record_id=record['id'], kind=record['kind'], key=key,
                    cycle_id=sid, occurred_at=record['occurred_at'], label=f'#{record["id"]} {key}')))
        with localcontext() as context:
            context.prec = 60
            for state, field, prefix in ((before, 'opening_unrealized', 'opening'), (after, 'closing_unrealized', 'closing')):
                quotes = {(s['exchange'], s['code']): s for s in state['stocks']}
                for record in state['records']:
                    if record['kind'] not in ('buy', 'bonus_shares') or not record.get('remaining_quantity'):
                        continue
                    quote = quotes[(record['exchange'], record['code'])]
                    price = dict(key=record['exchange'] + record['code'], price_date=quote['price_date'],
                        close=quote['close'], quantity=record['remaining_quantity'],
                        cost=record.get('remaining_cost_exact', record['remaining_cost']))
                    for target in targets(record):
                        target[prefix + '_prices'].append(price)
                        if quote['close'] is None:
                            target['missing_prices'].append(dict(**price, boundary=prefix))
                        else:
                            target[field] += Decimal(quote['close']) * record['remaining_quantity'] - Decimal(price['cost'])
            for record in after['records']:
                if not start.isoformat() <= record['occurred_at'][:10] <= end.isoformat():
                    continue
                if record['kind'] == 'sell':
                    amount = Decimal(record.get('realized_exact', record['realized']))
                    for target in targets(record): target['realized'] += amount
                elif record['kind'] in ('dividend', 'dividend_tax'):
                    amount = Decimal(record['amount']) * (-1 if record['kind'] == 'dividend_tax' else 1)
                    for target in targets(record): target['net_dividend'] += amount
            def finish(target):
                profit = target['realized'] + target['closing_unrealized'] - target['opening_unrealized'] + target['net_dividend']
                target['exact_values']={f:format(target[f], 'f') for f in fields}
                target['exact_values']['profit']=format(profit, 'f')
                target.update(profit=None if target['missing_prices'] else money(profit), valuation_complete=not target['missing_prices'])
                for field in fields: target[field] = money(target[field])
                return target
            return dict(period=period, anchor=anchor.isoformat(), start=start.isoformat(), end=end.isoformat(), opening_date=opening_day,
                formula='本期卖出已实现盈亏 ＋ 期末浮动盈亏 − 期初浮动盈亏 ＋ 本期实收净股息',
                total=finish(total), stocks=[finish(r) for r in stocks.values()], cycles=[finish(r) for r in cycles.values()],
                trades=[finish(r) for r in trades.values()],
                repo_net_income=money(Decimal(after['repo_net_income']) - Decimal(before['repo_net_income'])))
