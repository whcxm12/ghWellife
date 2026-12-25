"""Public, whitelisted stock query and literal Excel export shared by web/Feishu."""
from datetime import datetime
from decimal import Decimal
import re
from .xlsx import workbook

KINDS = {'deposit':'转入','withdrawal':'转出','buy':'买入','sell':'卖出',
         'dividend':'股息入账','dividend_tax':'实际后扣税','bonus_shares':'红股入账',
         'repo':'逆回购成交','repo_return':'到期回款','daily_bar':'日K行情'}
GROUPS = {'position':('buy','sell','dividend','dividend_tax','bonus_shares'),
          'funding':('deposit','withdrawal'), 'equity':('dividend','dividend_tax','bonus_shares'), 'trade':('buy','sell'),
          'dividend':('dividend',),'tax':('dividend_tax',),'bonus':('bonus_shares',),
          'repo':('repo','repo_return'),'daily_bar':('daily_bar',)}
FIELDS = [('id','记录号'),('kind_label','记录类型'),('exchange','交易所'),('code','股票代码'),
 ('name','股票名称'),('occurred_at','实际发生时间（北京时间）'),('cycle_id','持仓周期'),
 ('entitlement_cycles','权益周期'),('quantity','股数'),('price','成交单价'),('fee','费用'),
 ('unit_cost','单股成本价'),('cost','金额（成交成本）'),('net','卖出净额'),('amount','收付金额'),
 ('principal','逆回购本金'),('interest','逆回购利息'),('realized','已实现盈亏（成交展示）'),
 ('remaining_quantity','剩余股数'),('remaining_cost','剩余成本'),('unrealized','剩余浮动盈亏'),
 ('price_date','估值价格日期'),('reason','交易理由'),('note','备注')]
PROFIT_FIELDS = [('record_id','归属记录号'),('label','归属说明'),('realized','本期卖出已实现'),
 ('opening_unrealized','期初浮动盈亏'),('closing_unrealized','期末浮动盈亏'),
 ('net_dividend','本期实收净股息'),('profit','区间股票盈亏'),('explanation','公式代入及缺价说明'),
 ('opening_prices_text','期初行情价格日期及代入'),('closing_prices_text','期末行情价格日期及代入')]
BAR_FIELDS = [('exchange','交易所'),('code','股票代码'),('name','股票名称'),('date','交易日'),
 ('open','开盘价'),('high','最高价'),('low','最低价'),('close','收盘价'),('volume','成交量')]


def table(rows, fields):
    return [[label for _, label in fields]] + [[('估值不完整' if k in r and r[k] is None and k in ('profit','unrealized') else '' if r.get(k) is None else r[k]) for k,_ in fields] for r in rows]


class StockExportMixin:
    def _count_export_bars(self, stock, start, end):
        # Quote corrections cannot change the key. Only the latest void/restore matters.
        with self.connect() as connection:
            self._market_schema(connection)
            self._history_schema(connection)
            stock_filter = ' AND exchange=? AND code=?' if stock else ''
            params = (start, end, stock[:2], stock[2:]) if stock else (start, end)
            return connection.execute("""
                WITH latest AS (
                    SELECT MAX(id) AS id FROM stock_revisions
                    WHERE object_type='daily_bar' GROUP BY object_id
                )
                SELECT COUNT(*) FROM stock_bars
                WHERE day BETWEEN ? AND ?
                AND exchange || ':' || code || ':' || day NOT IN (
                    SELECT object_id FROM stock_revisions JOIN latest USING(id) WHERE voided=1
                )
            """ + stock_filter, params).fetchone()[0]

    def export_view(self, filters=None, *, summary=False):
        from .stock import BEIJING, money
        filters = {} if filters is None else filters
        if not isinstance(filters,dict) or set(filters)-{'stock','cycle_id','start','end','kind','cutoff'}:
            raise ValueError('导出筛选条件无效。')
        stock, kind = filters.get('stock') or '', filters.get('kind', '')
        if kind is None: kind=''
        if not isinstance(stock,str) or (stock and not re.fullmatch(r'(SH|SZ|BJ)\d{6}',stock)):
            raise ValueError('请选择沪深北股票和六位代码。')
        if not isinstance(kind,str): raise ValueError('请选择有效记录类型。')
        if kind and kind not in KINDS and kind not in GROUPS: raise ValueError('请选择有效记录类型。')
        kinds = GROUPS.get(kind,(kind,)) if kind else tuple(KINDS)
        cycle = filters.get('cycle_id') or None
        if cycle is not None:
            if isinstance(cycle,bool) or not str(cycle).isdigit() or int(cycle)<1 or not stock:
                raise ValueError('筛选周期前请先选择股票，并填写有效周期。')
            cycle=int(cycle)
        end = self._day(filters.get('end') or filters.get('cutoff') or datetime.now(BEIJING).date().isoformat())
        if filters.get('cutoff'):
            end = min(end, self._day(filters['cutoff']))
        start = self._day(filters.get('start') or '1900-01-01')
        if start>end or start<'0002-01-01': raise ValueError('开始日期不能晚于结束日期。')
        include_bars = 'daily_bar' in kinds and not cycle
        state=self.snapshot(end, view='full' if include_bars and not summary else 'workspace')
        def belongs(r):
            return (not stock or r.get('exchange','')+r.get('code','')==stock) and (cycle is None or r.get('cycle_id')==cycle or cycle in r.get('entitlement_cycle_ids',[]))
        raw=[r for r in state['records'] if belongs(r) and r['kind'] in kinds and start<=r['occurred_at'][:10]<=end]
        rows=[]
        for r in (() if summary else raw):
            item={key:r[key] for key,_ in FIELDS if key in r}
            for key in ('kind','recorded_at','holding_days','repo_id','term_days','record_date','attribution_status','allocation_method','entitlement_cycle_ids'):
                if key in r: item[key]=r[key]
            item['matches']=[{k:m[k] for k in ('source_buy_id','buy_id','sell_id','quantity','buy_at','sell_at','cost','fee','realized','holding_days') if k in m} for m in r.get('matches',[])]
            item['allocations']=[{k:a[k] for k in ('buy_id','quantity','buy_at','entitlement_cycle_id') if k in a} for a in (r.get('allocations') or [])]
            item['kind_label']=KINDS[r['kind']]
            item['entitlement_cycles']='、'.join(map(str,r.get('entitlement_cycle_ids',[]))) or ('待确认' if r.get('attribution_status')=='pending' else '')
            rows.append(item)
        bars=[{k:r.get(k,'') for k,_ in BAR_FIELDS} for r in state['daily_bars'] if (not stock or r['exchange']+r['code']==stock) and start<=r['date']<=end]
        report=self.period_profit(start=start,end=end)
        # Period contributions include opening lots even when their purchase predates start.
        # Identity is read from the same effective snapshot; no matching is summed twice.
        identities={r['id']:r for r in state['records']}
        contributions=[]
        exact=[]
        for r in report['trades']:
            identity=identities.get(r['record_id'])
            if not identity or not belongs(identity) or identity['kind'] not in kinds: continue
            item={k:r.get(k,'') for k,_ in PROFIT_FIELDS}
            item['explanation']=f"{r['realized']} + {r['closing_unrealized']} − {r['opening_unrealized']} + {r['net_dividend']} = {r['profit'] if r['profit'] is not None else '估值不完整（期初或期末缺价）'}"
            for prefix in ('opening','closing'):
                item[prefix+'_prices_text']='；'.join(f"{p['key']} {p['price_date'] or '缺价'}：{p['quantity']}股 × {p['close'] or '缺价'} − 成本{p['cost']}" for p in r[prefix+'_prices']) or '无持仓，无需价格'
            contributions.append(item)
            exact.append(r['exact_values'])
        total={key:money(sum((Decimal(r[key]) for r in exact),Decimal(0))) for key in ('realized','opening_unrealized','closing_unrealized','net_dividend')}
        total['profit']=None if any(r['profit'] is None for r in contributions) else money(sum((Decimal(r['profit']) for r in exact),Decimal(0)))
        total.update(label='筛选范围合计',explanation=f"{total['realized']} + {total['closing_unrealized']} − {total['opening_unrealized']} + {total['net_dividend']} = {total['profit'] if total['profit'] is not None else '估值不完整'}")
        detail = (dict(record_count=len(raw), daily_bar_count=self._count_export_bars(stock, start, end) if include_bars else 0)
                  if summary else dict(records=rows, daily_bars=bars))
        return dict(filters=dict(stock=stock,cycle_id=cycle,start=start,end=end,kind=kind),
            generated_at=datetime.now(BEIJING).isoformat(timespec='seconds'),**detail,
            contributions=contributions,profit=total,formula=report['formula'],opening_date=report['opening_date'],
            notes='业务记录按实际发生日筛选；区间盈亏按同类型的事件贡献计算，含期初已有批次的浮盈变动。买入展示的已实现盈亏仅供逐笔查看，汇总只计卖出端一次。红股可能同时归属持仓周期和权益周期，单次查询每条记录只列一次。逆回购及资金流水不计入股票盈亏；周期筛选不包含账户资金、逆回购或日K。行情价格仅取边界日或此前最近价；缺价不计为零。金额按完整精度成本计算，单股成本价仅展示取舍。盈亏合计先以完整精度加总再取分，可能与逐行已取分值之和相差一分。')

    def export_workbook(self, filters=None, *, actor, platform='web'):
        if isinstance(filters, dict) and 'view' in filters:
            return self._export_page(filters, actor, platform)
        view=self.export_view(filters)
        f=view['filters']
        conditions=[['股票',f['stock'] or '全部股票'],['交易周期',f['cycle_id'] or '全部周期'],
            ['开始日期',f['start']],['结束日期',f['end']],['记录类型',{'funding':'资金流水','equity':'股息与红股','trade':'股票成交','tax':'实际后扣税','bonus':'红股入账','repo':'通用回购逆回购'}.get(f['kind'],KINDS.get(f['kind'],'全部类型'))],
            ['生成时间（北京时间）',view['generated_at']],['业务记录数',len(view['records'])],['行情行数',len(view['daily_bars'])],
            ['期初估值日',view['opening_date']],['期末估值日',f['end']],['公式',view['formula']],['计算说明',view['notes']],
            ['空结果说明','无匹配业务记录或行情时，对应工作表只含表头；期间贡献仍可能包含期初已有持仓。']]
        sheets={'查询条件':conditions,'业务记录':table(view['records'],FIELDS),'区间盈亏':table([view['profit']]+view['contributions'],PROFIT_FIELDS),'日K行情':table(view['daily_bars'],BAR_FIELDS)}
        body=workbook(sheets)
        with self.connect() as connection:
            self._market_audit(connection,actor,platform,'export','stock_export','xlsx',None,
                dict(filters=f,record_ids=[r['id'] for r in view['records']],bar_keys=[r['exchange']+r['code']+':'+r['date'] for r in view['daily_bars']],contribution_record_ids=[r['record_id'] for r in view['contributions']],generated_at=view['generated_at']))
        return body

    def _export_page(self, filters, actor, platform):
        from .stock import BEIJING
        generated = datetime.now(BEIJING).isoformat(timespec='seconds')
        scope = filters['view']
        if scope in ('held', 'watch') and set(filters) <= {'view', 'cutoff'}:
            state = self.snapshot(filters.get('cutoff') or None)
            title = '持有股' if scope == 'held' else '自选股'
            rows = state['holdings'] if scope == 'held' else state['watchlist']
            fields = [('exchange', '交易所'), ('code', '股票代码'), ('name', '股票名称'), ('quantity', '持股数量')]
            if scope == 'held':
                fields.extend([('close', '估值收盘价'), ('price_date', '价格日期'), ('market_value', '持股市值')])
                rows = [dict(row, close=row['close'] or '—', price_date=row['price_date'] or '—',
                             market_value=row['market_value'] or '未估值') for row in rows]
            conditions = [['股票范围', title], ['估值日期', state['valuation_date']]]
            sheets = {title: table(rows, fields)}
        elif scope == 'cash' and set(filters) <= {'view', 'cutoff'}:
            state = self.snapshot(filters.get('cutoff') or None)
            rows = [dict(r, kind_label=KINDS[r['kind']]) for r in reversed(state['records']) if 'cash_change' in r]
            fields = [('id', '记录号'), ('occurred_at', '业务时间'), ('kind_label', '业务类型'),
                      ('exchange', '交易所'), ('code', '代码'), ('cash_change', '现金增减额'), ('cash_balance', '变动后余额')]
            conditions = [['估值日期', state['valuation_date']], ['可用资金', state['cash']]]
            sheets = {'现金收支明细': table(rows, fields)}
        elif scope == 'profit' and set(filters) == {'view', 'dimension', 'start', 'end'}:
            dimension = filters['dimension']
            titles = {'stocks': '按股票', 'cycles': '按交易周期', 'trades': '按逐笔贡献'}
            if not isinstance(dimension, str) or dimension not in titles:
                raise ValueError('请选择有效的盈亏维度。')
            report = self.period_profit(start=self._day(filters['start']), end=self._day(filters['end']))
            rows = [report['total'], *report[dimension]]
            fields = [('label','项目'), ('key','股票'), ('cycle_id','周期'), ('record_id','记录号'),
                      ('realized','卖出已实现'), ('opening_unrealized','期初浮盈'),
                      ('closing_unrealized','期末浮盈'), ('net_dividend','实收净股息'), ('profit','区间股票盈亏')]
            conditions = [['分析维度', titles[dimension]], ['开始日期', report['start']], ['结束日期', report['end']],
                          ['期初估值日', report['opening_date']], ['计算公式', report['formula']],
                          ['账户逆回购净收益', report['repo_net_income']]]
            prices = [['项目','估值边界','股票','价格日期','收盘价','股数','剩余成本']]
            for row in rows:
                for key, label in [('opening_prices','期初'), ('closing_prices','期末')]:
                    for quote in row[key]:
                        prices.append([row['label'], label, quote['key'], quote['price_date'] or '缺价',
                                       quote['close'] or '缺价', quote['quantity'], quote['cost']])
            sheets = {'区间盈亏': table(rows, fields), '估值价格': prices}
        else:
            raise ValueError('导出页面或筛选条件无效。')
        conditions.append(['生成时间（北京时间）', generated])
        body = workbook({'查询条件': conditions, **sheets})
        with self.connect() as connection:
            self._market_audit(connection, actor, platform, 'export', 'stock_export', 'xlsx', None,
                               dict(filters=filters, generated_at=generated, row_count=len(rows)))
        return body
