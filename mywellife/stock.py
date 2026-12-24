"""Single-account stock ledger. Decimal strings cross the public boundary."""
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation, localcontext
import copy
import json
from pathlib import Path
import re
import sqlite3
from .stock_market import StockMarketMixin
from .stock_history import StockHistoryMixin, read_ledger_entry
from .stock_transactions import StockTransactionMixin, _connection
from .stock_import import StockImportMixin
from .stock_reporting import StockReportingMixin
from .stock_export import StockExportMixin

BEIJING = timezone(timedelta(hours=8))


def money(value):
    return format(value.quantize(Decimal('0.01')), 'f')


from .stock_repo import StockRepoMixin


class StockLedger(StockTransactionMixin, StockImportMixin, StockHistoryMixin, StockMarketMixin, StockRepoMixin, StockReportingMixin, StockExportMixin):
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.execute('CREATE TABLE IF NOT EXISTS stock_records (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)')
            connection.execute('CREATE TABLE IF NOT EXISTS stock_audit (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)')

    @contextmanager
    def connect(self):
        active = _connection.get()
        if active is not None and active[0] is self:
            yield active[1]
            return
        connection = sqlite3.connect(self.path, timeout=30)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _normalize_record(self, record):
        record = copy.deepcopy(record)
        timestamp = record.get('occurred_at')
        date_only = isinstance(timestamp,str) and bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}',timestamp))
        if date_only and record.get('kind') not in ('buy','sell'):
            if type(record.get('business_order')) is not int or record['business_order'] <= 0 or record.get('order_confirmed') is not True:
                raise ValueError('仅日期流水须逐条确认当日业务顺序。')
        elif date_only:
            raise ValueError('成交必须填写实际时分秒。')
        if not date_only and (not isinstance(timestamp, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}', timestamp)):
            raise ValueError('实际发生时间必须填写日期和时分秒（北京时间）。')
        try:
            datetime.fromisoformat(timestamp)
        except ValueError:
            raise ValueError('实际发生时间无效。') from None
        if record['kind'] not in ('buy', 'sell', 'deposit', 'withdrawal', 'repo', 'repo_return', 'dividend', 'dividend_tax', 'bonus_shares'):
            raise ValueError('请选择转入、转出、买入或卖出。')
        if record['kind'] in ('repo', 'repo_return'):
            self._validate_repo(record)
        elif record['kind'] not in ('deposit', 'withdrawal'):
            if record['exchange'] not in ('SH', 'SZ', 'BJ') or not isinstance(record['code'], str) or not re.fullmatch(r'\d{6}', record['code']):
                raise ValueError('请选择沪深北交易所并填写六位股票代码。')
            if record['kind'] in ('dividend', 'dividend_tax', 'bonus_shares'):
                self._validate_distribution(record)
            else:
                self._validate_trade(record)
        else:
            record['amount'] = self._decimal(record['amount'], '资金金额', 2)
        for key in ('reason', 'note', 'name', 'broker_id'):
            if key in record and (not isinstance(record[key], str) or len(record[key]) > 2000):
                raise ValueError('文本字段不得超过2000字。')
        return record

    def _append(self, record, actor, platform):
        with self.connect() as connection:
            if not connection.in_transaction:
                connection.execute('BEGIN IMMEDIATE')
            return self._append_in_transaction(connection, record, actor, platform)

    def _append_in_transaction(self, connection, record, actor, platform):
        record = self._normalize_record(record)
        records = self._records(connection)
        self._validate_identity(self._identity_records(connection), record)
        if any(r['occurred_at'] == record['occurred_at'] for r in records) and record.get('same_time_order_confirmed') is not True and record.get('order_confirmed') is not True:
            raise ValueError('存在相同发生时间的流水，请核对券商顺序并确认本条在已有同秒记录之后。')
        record['id'] = max((r['id'] for r in self._all_records(connection)), default=0) + 1
        record['recorded_at'] = datetime.now(BEIJING).isoformat(timespec='seconds')
        self._state(copy.deepcopy([*records, record]))
        connection.execute('INSERT INTO stock_records VALUES (?, ?)', (record['id'], json.dumps(record, ensure_ascii=False)))
        self._market_audit(connection,actor,platform,'create','stock_record',record['id'],None,record)
        return record

    def _validate_trade(self, record):
        quantity = record['quantity']

        if type(quantity) is not int or quantity <= 0 or quantity > 1000000000:
            raise ValueError('成交股数必须为正整数。')
        if not isinstance(record['reason'], str) or not record['reason'].strip():
            raise ValueError('请填写交易理由。')
        record['price'] = self._decimal(record['price'], '成交单价', 4)
        record['fee'] = self._decimal(record['fee'], '交易费用', 2, zero=True)

    def _validate_distribution(self, record):
        if record.get('entitlement_cycle_id') is not None and type(record['entitlement_cycle_id']) is not int:
            raise ValueError('权益周期 ID 须为整数。')
        day = record.get('record_date')
        if day:
            try:
                if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day) or datetime.fromisoformat(day).date() > datetime.fromisoformat(record['occurred_at']).date():
                    raise ValueError()
            except (ValueError, TypeError):
                raise ValueError('股权登记日须为不晚于到账日的有效日期。') from None
        if record['kind'] == 'bonus_shares':
            if not day:
                raise ValueError('红股须填写股权登记日以追溯权益批次。')
            if type(record['quantity']) is not int or not 0 < record['quantity'] <= 1000000000:
                raise ValueError('红股到账股数须为正整数。')
        else:
            record['amount'] = self._decimal(record['amount'], '实收或实际扣税金额', 2)

    def _distribution(self, kind, *, exchange, code, occurred_at, actor, platform='web', name='', record_date=None,
                      cycle_id=None, amount=None, quantity=None, allocations=None, note='', broker_id='', same_time_order_confirmed=False):
        return self._append(dict(kind=kind, exchange=exchange, code=code, name=name, occurred_at=occurred_at,
            record_date=record_date, entitlement_cycle_id=cycle_id, amount=amount, quantity=quantity,
            allocations=allocations, note=note, broker_id=broker_id, same_time_order_confirmed=same_time_order_confirmed), actor, platform)

    def add_dividend(self, **kwargs):
        return self._distribution('dividend', **kwargs)

    def add_dividend_tax(self, **kwargs):
        return self._distribution('dividend_tax', **kwargs)

    def add_bonus_shares(self, **kwargs):
        return self._distribution('bonus_shares', **kwargs)

    @staticmethod
    def _decimal(value, label, places, zero=False):
        try:
            if isinstance(value, bool):
                raise ValueError()
            number = Decimal(str(value))
            if not number.is_finite() or number < 0 or (number == 0 and not zero) or number > Decimal('1000000000000') or number.as_tuple().exponent < -places:
                raise ValueError()
            return format(number, 'f')
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError(f'{label}须为有效的{"非负" if zero else "正"}数，最多{places}位小数。') from None

    @staticmethod
    def _all_records(connection):
        return [read_ledger_entry(row[0]) for row in connection.execute('SELECT payload FROM stock_records ORDER BY id')]

    def add_funding(self, kind, amount, occurred_at, *, actor, platform='web', note='', same_time_order_confirmed=False):
        return self._append(dict(kind=kind, amount=amount, occurred_at=occurred_at, note=note,
                                 same_time_order_confirmed=same_time_order_confirmed), actor, platform)

    def add_buy(self, *, exchange, code, name='', quantity, price, fee, occurred_at, reason,
                actor, platform='web', broker_id='', note='', same_time_order_confirmed=False):
        return self._append(dict(kind='buy', exchange=exchange, code=code, name=name,
                                 quantity=quantity, price=price, fee=fee, occurred_at=occurred_at,
                                 reason=reason, broker_id=broker_id, note=note,
                                 same_time_order_confirmed=same_time_order_confirmed), actor, platform)

    def add_sell(self, *, exchange, code, name='', quantity, price, fee, occurred_at, reason,
                 actor, platform='web', broker_id='', note='', same_time_order_confirmed=False):
        return self._append(dict(kind='sell', exchange=exchange, code=code, name=name,
                                 quantity=quantity, price=price, fee=fee, occurred_at=occurred_at,
                                 reason=reason, broker_id=broker_id, note=note,
                                 same_time_order_confirmed=same_time_order_confirmed), actor, platform)

    def _state(self, records):
        with localcontext() as context:
            context.prec = 60
            return self._replay(records)

    def _replay(self, records):
        cash, stocks = Decimal(0), {}
        repos, occupied, repo_income = {}, Decimal(0), Decimal(0)
        today = datetime.now(BEIJING).date()
        dates = {r['occurred_at'][:10] for r in records if len(r['occurred_at']) == 10}
        for day in dates:
            daily = [r for r in records if r['occurred_at'][:10] == day]
            if any(type(r.get('business_order')) is not int or r['business_order'] <= 0 or r.get('order_confirmed') is not True for r in daily) or len({r['business_order'] for r in daily}) != len(daily):
                raise ValueError('同日仅日期与其他流水须逐条确认不重复的业务顺序。')
        same_second_orders = set()
        seconds = {}
        for record in records:
            if record['occurred_at'][:10] not in dates:
                seconds.setdefault(record['occurred_at'], []).append(record)
        for timestamp, peers in seconds.items():
            if any(r.get('business_order') is not None for r in peers):
                if any(type(r.get('business_order')) is not int or r['business_order'] <= 0 or r.get('order_confirmed') is not True for r in peers) or len({r['business_order'] for r in peers}) != len(peers):
                    raise ValueError('同秒流水须逐条确认不重复的券商业务顺序。')
                same_second_orders.add(timestamp)
        ordered = sorted(records, key=lambda r: (r['occurred_at'][:10], r['business_order'] if r['occurred_at'][:10] in dates else r['occurred_at'][11:], r['business_order'] if r['occurred_at'] in same_second_orders else r['id'], r['id']))
        def cash_precision(value):
            cents = money(value)
            return cents if Decimal(cents) == value else format(value.normalize(), 'f')

        def change_cash(record, balance, amount):
            after = balance + amount
            if amount:
                record['cash_change'] = cash_precision(amount)
                record['cash_balance'] = cash_precision(after)
            return after

        for record in ordered:
            kind = record['kind']
            if kind == 'deposit':
                cash = change_cash(record, cash, Decimal(record['amount']))
            elif kind == 'withdrawal':
                cash = change_cash(record, cash, -Decimal(record['amount']))
            elif kind in ('repo', 'repo_return'):
                delta, principal_delta, income_delta = self._replay_repo(record, repos)
                cash = change_cash(record, cash, delta)
                occupied += principal_delta
                repo_income += income_delta
            else:
                key = (record['exchange'], record['code'])
                stock = stocks.setdefault(key, dict(exchange=key[0], code=key[1], name=record['name'],
                         quantity=0, cycles=[], batches=[], history=[], net_dividend=Decimal(0), realized=Decimal(0)))
                if record['name']:
                    stock['name'] = record['name']
                if kind in ('dividend', 'dividend_tax', 'bonus_shares'):
                    cash = change_cash(record, cash, self._apply_distribution(stock, record, today))
                    self._remember_holdings(stock, record)
                    if cash < 0:
                        raise ValueError('资金不足，请补齐实际资金流水。')
                    continue
                quantity = record['quantity']
                price, fee = Decimal(record['price']), Decimal(record['fee'])
                if kind == 'buy':
                    if not stock['quantity']:
                        stock['cycles'].append(dict(id=record['id'], ordinal=len(stock['cycles']) + 1,
                            opened_at=record['occurred_at'], closed_at=None, first_buy_at=record['occurred_at'],
                            latest_buy_at=record['occurred_at'], record_ids=[], net_dividend=Decimal(0), realized=Decimal(0)))
                    cycle = stock['cycles'][-1]
                    cycle['latest_buy_at'] = record['occurred_at']
                    if cycle['first_buy_at'] is None:
                        cycle['first_buy_at'] = record['occurred_at']
                    cost = price * quantity + fee
                    cash = change_cash(record, cash, -cost)
                    record.update(cost=money(cost), cost_exact=format(cost, 'f'), unit_cost=format(cost / quantity, 'f'),
                                  matches=[], remaining_quantity=quantity, remaining_cost=money(cost), remaining_cost_exact=format(cost, 'f'), realized='0.00',
                                  holding_days=(today - datetime.fromisoformat(record['occurred_at']).date()).days)
                    stock['batches'].append(dict(record=record, remaining=quantity, cost=cost, invested=price * quantity, acquired_at=record['occurred_at'], source_buy_id=record['id'], realized=Decimal(0)))
                    stock['quantity'] += quantity
                else:
                    if stock['quantity'] < quantity:
                        raise ValueError('卖出超出持仓，请补齐历史买入或更正业务时间。')
                    cycle = stock['cycles'][-1]
                    left, fee_left, cost, realized = quantity, fee, Decimal(0), Decimal(0)
                    record['matches'] = []
                    for batch in stock['batches']:
                        if not left:
                            break
                        if not batch['remaining']:
                            continue
                        buy = batch['record']
                        matched = min(left, batch['remaining'])
                        allocated_cost = batch['cost'] if matched == batch['remaining'] else batch['cost'] * matched / batch['remaining']
                        allocated_fee = fee_left if matched == left else fee_left * matched / left
                        profit = price * matched - allocated_fee - allocated_cost
                        match = dict(buy_id=buy['id'], sell_id=record['id'], quantity=matched,
                            source_buy_id=batch['source_buy_id'], buy_at=batch['acquired_at'], sell_at=record['occurred_at'],
                            cost=money(allocated_cost), cost_exact=format(allocated_cost, 'f'), fee=money(allocated_fee),
                            realized=money(profit), realized_exact=format(profit, 'f'),
                            holding_days=(datetime.fromisoformat(record['occurred_at']).date() - datetime.fromisoformat(batch['acquired_at']).date()).days)
                        record['matches'].append(match)
                        buy['matches'].append(match)
                        batch['invested'] -= batch['invested'] * matched / batch['remaining']
                        batch['remaining'] -= matched
                        batch['cost'] -= allocated_cost
                        batch['realized'] += profit
                        buy.update(remaining_quantity=batch['remaining'], remaining_cost=money(batch['cost']),
                                   remaining_cost_exact=format(batch['cost'], 'f'), realized=money(batch['realized']))
                        cost += allocated_cost
                        realized += profit
                        fee_left -= allocated_fee
                        left -= matched
                    net = price * quantity - fee
                    cash = change_cash(record, cash, net)
                    stock['quantity'] -= quantity
                    stock['realized'] += realized
                    cycle['realized'] += realized
                    record.update(cost=money(cost), cost_exact=format(cost, 'f'), unit_cost=format(cost / quantity, 'f'),
                                  net=money(net), realized=money(realized), realized_exact=format(realized, 'f'))
                    if not stock['quantity']:
                        cycle['closed_at'] = record['occurred_at']
                record['cycle_id'] = cycle['id']
                cycle['record_ids'].append(record['id'])
                cycle['quantity'] = stock['quantity']
                self._remember_holdings(stock, record)
            if cash < 0:
                raise ValueError('资金不足，请补齐实际资金流水或更正业务时间。')
        holdings, summaries = [], []
        for stock in stocks.values():
            batches = stock.pop('batches')
            stock.pop('history')
            stock['net_dividend'] = money(stock['net_dividend'])
            for bonus in {b['record']['id']: b['record'] for b in batches if b['record']['kind'] == 'bonus_shares'}.values():
                related = [b for b in batches if b['record'] is bonus]
                bonus.update(remaining_quantity=sum(b['remaining'] for b in related), remaining_cost=money(sum((b['cost'] for b in related), Decimal(0))), realized=money(sum((b['realized'] for b in related), Decimal(0))))
            cost = sum((batch['cost'] for batch in batches), Decimal(0))
            quantity = stock['quantity']
            stock.update(cost=money(cost), cost_exact=format(cost, 'f'),
                unit_cost=format(cost / quantity, 'f') if quantity else None,
                average_price=format(sum((b['invested'] for b in batches), Decimal(0)) / quantity, 'f') if quantity else None,
                cycle_count=len(stock['cycles']), current_cycle_id=stock['cycles'][-1]['id'] if quantity else None,
                first_buy_at=stock['cycles'][-1]['first_buy_at'] if quantity else None,
                latest_buy_at=stock['cycles'][-1]['latest_buy_at'] if quantity else None,
                realized=money(stock['realized']))
            for cycle in stock['cycles']:
                cycle['realized'] = money(cycle['realized'])
                cycle['net_dividend'] = money(cycle['net_dividend'])
            summaries.append(stock)
            if quantity:
                holdings.append(stock)
        return dict(cash=money(cash), repo_occupied=money(occupied), repo_net_income=money(repo_income),
                    repos=list(repos.values()), holdings=holdings, stocks=summaries, records=ordered,
                    valuation_complete=not bool(holdings))

    @staticmethod
    def _remember_holdings(stock, record):
        lots = {}
        for batch in stock['batches']:
            if batch['remaining']:
                key = batch['source_buy_id']
                lot = lots.setdefault(key, dict(buy_id=key, source_buy_id=key, quantity=0,
                    cycle_id=batch['record']['cycle_id'], buy_at=batch['acquired_at']))
                lot['quantity'] += batch['remaining']
        stock['history'].append((record['occurred_at'][:10], list(lots.values())))

    def _apply_distribution(self, stock, record, today):
        day = record.get('record_date')
        rights = []
        if day:
            for held_day, lots in stock['history']:
                if held_day <= day:
                    rights = lots
        candidates = {lot['cycle_id'] for lot in rights} if day else {c['id'] for c in stock['cycles']}
        explicit = record.get('entitlement_cycle_id')
        if explicit is not None:
            if explicit not in candidates:
                raise ValueError('指定周期不具有该次股息或红股权益。')
            candidates = {explicit}
            rights = [r for r in rights if r['cycle_id'] == explicit]
        cycle_id = next(iter(candidates)) if len(candidates) == 1 else None
        record.update(cycle_id=cycle_id, entitlement_cycle_ids=sorted(candidates),
                      attribution_status='confirmed' if cycle_id else 'pending')
        if record['kind'] == 'bonus_shares':
            return self._apply_bonus(stock, record, rights, today)
        amount = Decimal(record['amount']) * (1 if record['kind'] == 'dividend' else -1)
        stock['net_dividend'] += amount
        if cycle_id:
            cycle = next(c for c in stock['cycles'] if c['id'] == cycle_id)
            cycle['net_dividend'] += amount
            cycle['record_ids'].append(record['id'])
        return amount

    def _apply_bonus(self, stock, record, rights, today):
        if not rights:
            raise ValueError('股权登记日无持仓，无法分配红股。')
        by_id = {r['buy_id']: r for r in rights}
        allocations = record.get('allocations')
        if allocations is not None:
            if not isinstance(allocations, list) or not allocations:
                raise ValueError('券商分批明细须包含来源批次及正整数股数。')
            seen = set()
            for item in allocations:
                if not isinstance(item, dict) or type(item.get('buy_id')) is not int or item['buy_id'] not in by_id or item['buy_id'] in seen or type(item.get('quantity')) is not int or item['quantity'] <= 0:
                    raise ValueError('券商分批明细含无权益、重复批次或无效股数。')
                seen.add(item['buy_id'])
            if sum(a['quantity'] for a in allocations) != record['quantity']:
                raise ValueError('券商分批股数合计须与实际到账一致。')
        else:
            total = sum(r['quantity'] for r in rights)
            quotas = [(r, record['quantity'] * r['quantity']) for r in rights]
            allocated = {r['buy_id']: value // total for r, value in quotas}
            left = record['quantity'] - sum(allocated.values())
            for r, value in sorted(quotas, key=lambda pair: (-(pair[1] % total), pair[0]['buy_id']))[:left]:
                allocated[r['buy_id']] += 1
            allocations = [dict(buy_id=r['buy_id'], quantity=allocated[r['buy_id']]) for r in rights if allocated[r['buy_id']]]
        record['allocation_method'] = 'broker' if record.get('allocations') is not None else 'proportional'
        record['allocations'] = [dict(a, source_buy_id=by_id[a['buy_id']]['source_buy_id'],
            entitlement_cycle_id=by_id[a['buy_id']]['cycle_id'], buy_at=by_id[a['buy_id']]['buy_at']) for a in allocations]
        if not stock['quantity']:
            stock['cycles'].append(dict(id=record['id'], ordinal=len(stock['cycles'])+1, opened_at=record['occurred_at'],
                closed_at=None, first_buy_at=None, latest_buy_at=None, starting_event='bonus_shares',
                entitlement_cycle_ids=record['entitlement_cycle_ids'], record_ids=[], realized=Decimal(0), net_dividend=Decimal(0)))
        cycle = stock['cycles'][-1]
        record['cycle_id'] = cycle['id']
        record.update(matches=[], remaining_quantity=0, remaining_cost='0.00', realized='0.00')
        for a in record['allocations']:
            sources = [b for b in stock['batches'] if b['source_buy_id'] == a['buy_id']]
            source = next((b for b in sources if b['remaining']), sources[0])
            if source['remaining']:
                source['remaining'] += a['quantity']
                source['record'].update(remaining_quantity=source['remaining'], remaining_cost=money(source['cost']))
            else:
                stock['batches'].append(dict(record=record, remaining=a['quantity'], cost=Decimal(0), invested=Decimal(0),
                    acquired_at=a['buy_at'], source_buy_id=a['source_buy_id'], realized=Decimal(0)))
                record['remaining_quantity'] += a['quantity']
        stock['batches'].sort(key=lambda b: (b['acquired_at'], b['source_buy_id'], b['record']['id']))
        stock['quantity'] += record['quantity']
        cycle['quantity'] = stock['quantity']
        cycle['record_ids'].append(record['id'])
        for entitlement in stock['cycles']:
            if entitlement['id'] in record['entitlement_cycle_ids'] and record['id'] not in entitlement['record_ids']:
                entitlement['record_ids'].append(record['id'])
        return Decimal(0)

    def snapshot(self, cutoff=None, *, view='full'):
        """Keep full history for existing callers. Web views opt into bounded quote reads."""
        cutoff = self._day(cutoff) if cutoff is not None else datetime.now(BEIJING).date().isoformat()
        with self.connect() as connection:
            state = self._state([r for r in self._records(connection) if r['occurred_at'][:10] <= cutoff])
            self._value_market(connection, state, cutoff, view)
            state['audit'] = []
            if view in ('full', 'audit', 'receipts'):
                state['audit'] = list(self._audit_events(connection, receipts_only=view == 'receipts'))
            return state


class StockModule:
    def __init__(self, data_file=None):
        self.ledger = StockLedger(Path(data_file or Path.cwd() / 'data' / 'mywellife.json').with_suffix('.stock.sqlite3'))

    pages = (
        ('overview', '股票驾驶舱', 'stock/'),
        ('positions', '持仓与自选', 'stock/positions/'),
        ('trades', '成交记录', 'stock/trades/'),
        ('funds', '资金与权益', 'stock/funds/'),
        ('profit', '盈亏分析', 'stock/profit/'),
        ('data', '数据管理', 'stock/data/'),
    )

    def get_navigation_items(self):
        children = [dict(key='stock_' + key, label=title, path=path)
                    for key, title, path in self.pages]
        return (dict(key='stock', label='个人炒股系统', path='stock/', children=children),)

    def get_frontend_page(self, path, now):
        titles = {path: title for _, title, path in self.pages}
        title = titles.get(path)
        if re.fullmatch(r'stock/positions/(?:SH|SZ|BJ)[0-9]{6}/', path):
            title = '个股详情'
        if title:
            return {'title': title, 'sections': [], 'actions': []}
        return None

    def get_dashboard_sections(self, now):
        return self.dashboard_from_snapshot(self.ledger.snapshot(view='workspace'))

    @staticmethod
    def dashboard_from_snapshot(state):
        items = (
            ('持有股票', f"{len(state['holdings'])} 只", 'stock/positions/', '查看持有股'),
            ('持股价值', f"¥{state['market_value']}" if state['valuation_complete'] else '估值不完整',
             'stock/positions/', '查看持仓估值'),
            ('可用资金', f"¥{state['cash']}", 'stock/funds/?tab=cash', '查看资金明细'),
            ('总资产', f"¥{state['total_assets']}" if state['valuation_complete'] else '估值不完整',
             'stock/', '进入股票驾驶舱'),
        )
        return ({'title': '个人炒股系统', 'items': [
            dict(title=title, status=value, detail_path=path, link_label=label)
            for title, value, path, label in items]},)
