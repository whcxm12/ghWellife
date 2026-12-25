"""On-demand personal attribution, scoped to one consistent ledger read."""
from collections import defaultdict
from decimal import Decimal as D, localcontext
from statistics import median

from .stock import money
from .stock_risk import discipline
from .stock_transactions import _connection
from .stock_decisions import versions, revision
from .stock_review_events import (ZERO, age, batch_pnl, buys_and_sales, day, mid,
                                  observations, path, percent, price_series, sample, symbol)


def category(k):
    if k.startswith(('SH11','SZ12')):
        return 'bond'
    if k.startswith(('SH5','SZ15','SZ16','SZ18')):
        return 'fund'
    if k.startswith(('SH60','SH68','SZ00','SZ30','BJ4','BJ8','BJ92')):
        return 'equity'
    return 'other'


def cycle_stats(items, amount):
    ok = [(v,d) for v,d in items if v is not None]
    wins = [v for v,_ in ok if v>0]
    losses = [-v for v,_ in ok if v<0]
    ratio = (sum(wins)/len(wins))/(sum(losses)/len(losses)) if wins and losses else None
    return dict(medianWin=amount(median(wins)) if wins else None,
                medianLoss=amount(-median(losses)) if losses else None, n=len(items), wins=len(wins), losses=len(losses), flat=sum(v==0 for v,d in ok),
                missing=len(items)-len(ok), days=mid([d for _,d in items]),
                ratio=money(ratio) if ratio is not None else None)


def review(ledger, opts, today):
    if not isinstance(opts,dict) or set(opts)-{'start','end','asset','reveal','cash','page','instrument','journal'}:
        raise ValueError('复盘条件无效。')
    asset = opts.get('asset','all')
    page = opts.get('page',1)
    if (asset not in ('all','fund','equity','bond','other') or type(page) is not int or not 1<=page<=100000
            or any(type(opts.get(k,False)) is not bool for k in ('reveal','cash','journal'))):
        raise ValueError('请检查筛选条件。')
    reveal = opts.get('reveal',False)
    instrument = opts.get('instrument','')
    if instrument and (not reveal or not isinstance(instrument,str)):
        raise ValueError('请先显示证券身份。')
    end = ledger._day(opts.get('end') or today)
    start = ledger._day(opts['start']) if opts.get('start') else None
    if end>today or end<'0002-01-01' or (start and not '0002-01-01'<=start<=end):
        raise ValueError('请检查日期，截止日不能晚于今天。')
    with ledger.connect() as db, localcontext() as ctx:
        ctx.prec = 60
        db.execute('BEGIN')
        token = _connection.set((ledger,db))
        try:
            return _build(ledger, db, start, end, today, asset, instrument, reveal, opts.get('cash') and reveal, page, opts.get('journal'))
        finally:
            _connection.reset(token)
            db.rollback()


def _build(ledger, db, start, end, today, asset, instrument, reveal, cash, page, with_notes):
    with_notes = bool(with_notes and cash)
    snap = ledger.snapshot(end, view='workspace')
    records = [r for r in snap['records'] if r['kind'] in ('buy','sell','dividend','dividend_tax','bonus_shares')]
    first = min([day(r) for r in records] or [end])
    first = first[:4] + "-01-01"
    start = start or first
    denominator = sum((D(r['cost_exact']) for r in records if r['kind']=='buy'),ZERO)

    def amount(v):
        if v is None or (not cash and not denominator):
            return None
        return money(v if cash else v*10000/denominator)

    stocks = {symbol(s):s for s in snap['stocks']}
    keys = {k for k in stocks if (asset=='all' or category(k)==asset) and (not instrument or k==instrument)}
    reports = {}
    for d in (first,start,end[:4]+'-01-01'):
        if d not in reports:
            reports[d] = ledger.period_profit(start=d,end=end)
    full = reports[first]
    period = reports[start]
    yearly = reports[end[:4]+'-01-01']
    def indexed(rep):
        return {r['key']:r for r in rep['stocks'] if r['key'] in keys}
    all_rows, selected, year = map(indexed,(full,period,yearly))

    def raw(row):
        return D(row['exact_values']['profit']) if row['valuation_complete'] else None

    def combine(rows):
        rows = list(rows)
        def add(field):
            return sum((D(row['exact_values'][field]) for row in rows),ZERO)
        complete = all(row['valuation_complete'] for row in rows)
        return dict(real=amount(add('realized')), dividend=amount(add('net_dividend')),
                    change=amount(add('closing_unrealized')-add('opening_unrealized')) if complete else None,
                    p=amount(add('profit')) if complete else None)

    order = sorted(keys,key=lambda k:(raw(all_rows[k]) is None,raw(all_rows[k]) or ZERO,k))
    aliases = {k:f'S{i+1:02}' for i,k in enumerate(order)}
    by_cycle = defaultdict(list)
    rights = defaultdict(set)
    for r in records:
        k = symbol(r)
        by_cycle[k,r.get('cycle_id')].append(r)
        if r['kind'] in ('dividend','bonus_shares'):
            rights[k].update((day(r),r.get('record_date') or day(r)))
    cycles = {(c['key'],c['cycle_id']):c for c in full['cycles']}
    net = D(snap['market_value']) if snap['valuation_complete'] else None
    total_by_buy, unknown = batch_pnl(records,stocks)
    quotes = price_series(db,end,keys)
    journal = versions(db) if with_notes else {}
    marks, events, batches, matching = [], [], [], defaultdict(list)
    spans = defaultdict(list)
    receipts = []
    purchases = []
    missing = []
    unassigned = []
    due = complete = noted = late = count = inferred = 0
    for k in order:
        st = stocks[k]
        label = aliases[k]
        quote = quotes[k]
        dates = list(quote)
        sec = dict(alias=label, asset=category(k), held=bool(st['quantity']),
                   weight=percent(D(st['market_value']),net) if st['quantity'] and net else None,
                   stale=age(st['price_date'],end) if st['price_date'] and st['quantity'] else None,
                   full=combine([all_rows[k]]), period=combine([selected[k]] if k in selected else []),
                   year=combine([year[k]] if k in year else []), cycles=[])
        if reveal:
            sec.update(key=k,name=st['name'] or k,priceDate=st['price_date'] if st['quantity'] else None)
        for miss in selected.get(k,{}).get('missing_prices',[]):
            item = dict(alias=label, boundary=miss['boundary'])
            if item not in missing:
                missing.append(item)
        if (k,None) in cycles:
            unassigned.append(cycles[k,None])
        for cycle in st['cycles']:
            cid = cycle['id']
            rows = by_cycle[k,cid]
            held = not cycle['closed_at']
            stop = end if held else cycle['closed_at'][:10]
            days = age(cycle['opened_at'][:10], stop)
            r = cycles[k,cid]
            value = raw(r)
            spans['held' if held else 'closed'].append((value,days))
            invested = sum((D(t['cost_exact']) for t in rows if t['kind']=='buy'),ZERO)
            info = dict(ordinal=cycle['ordinal'],held=held,days=days,capital=amount(invested),
                        **combine([r]),**path(rows,quote,stop,amount))
            sec['cycles'].append(info)
            info['adds'] = 0
            for group in buys_and_sales(rows):
                typ = group['type']
                fills = group['fills']
                buy = group['side']=='buy'
                value = sum((D(t['cost_exact']) for t in fills),ZERO) if buy else ZERO
                if buy:
                    info['buys'] = info.get('buys',0)+1
                placement = any('配售' in t.get('reason','') or '非场内买入' in t.get('note','') for t in fills)
                if buy and not placement:
                    pnl = None if any(t['id'] in unknown for t in fills) else sum(total_by_buy[t['id']] for t in fills)
                    if typ!='first':
                        info['adds'] += 1
                    if group['date']>=start:
                        purchases.append((label,pnl,any(t['remaining_quantity'] for t in fills),typ))
                    batches.append(dict(alias=label, cycle=cycle['ordinal'], type=typ, cap=amount(value),
                                        p=amount(pnl), share=percent(value,denominator),
                                        gap=percent(group['price']/group['prior']-1) if group['prior'] else None,
                                        prior=money(group['prior']) if cash and group['prior'] else None,
                                        open=any(t['remaining_quantity'] for t in fills),
                                        **({'day':group['date']} if reveal else {})))
                if not placement and group['date']>=start:
                    events.append((k,typ,group['value'],sample(group,quote,dates,rights[k])))
                for t in fills:
                    rid = t['id']
                    if buy and t['remaining_quantity']:
                        matching['open'].append(age(day(t),end))
                    if not buy and day(t)>=start:
                        for m in t['matches']:
                            p = D(m['realized_exact'])
                            matching['win' if p>0 else 'loss' if p<0 else 'flat'].append(m['holding_days'])
                    count += 1
                    source = '系统推断' if t['reason'].startswith('【事后推断】') else '原始记录'
                    inferred += source=='系统推断'
                    if not with_notes:
                        continue
                    notes = journal.get(rid,[])
                    last = notes[-1] if notes else {}
                    rev = revision(db,rid)
                    changed = bool(last and last['revision']!=rev)
                    over = bool(last.get('budget') and invested>D(last['budget']))
                    expired = bool(last.get('due') and last['due']<=today and not last.get('reviewed'))
                    due += expired
                    noted += bool(last)
                    complete += bool(last.get('reviewed'))
                    late += bool(last and last['origin']=='事后补记')
                    receipts.append(dict(addition=buy and typ!="first",record_id=rid,alias=label,cycle=cycle['ordinal'],date=day(t),
                                         side=t['kind'],source=source,reason=t['reason'],revision=rev,
                                         version=len(notes),changed=changed,over=over,due=expired,
                                         invested=money(invested),notes=notes))
        marks.append(sec)
    for part in ('held','closed'):
        rows = spans[part]
        spans[part] = dict(**cycle_stats(rows,amount), p=amount(sum((p for p,_ in rows),ZERO)) if all(p is not None for p,_ in rows) else None)
    receipt_page = sorted(receipts,key=lambda r:(r['due'],r['date'],r['record_id']),reverse=True)
    gains = sum((raw(r) for r in selected.values() if raw(r) is not None and raw(r)>0),ZERO)
    worst = min((raw(r) for r in selected.values() if raw(r) is not None),default=ZERO)
    result = dict(offset=percent(-worst,gains) if worst<0 and gains and not missing else None,start=start,end=end,today=today,first=first,unit='元' if cash else '份',reveal=reveal,
                  total=combine(selected.values()), year=combine(year.values()), full=combine(all_rows.values()),
                  repo=amount(D(period['repo_net_income'])), opening=period['opening_date'],
                  unassigned=combine(unassigned)['p'], unassignedCount=len(unassigned), missing=missing,
                  securities=marks,cycles=dict(spans),batches=batches,events=observations(events),
                  durations={k:dict(n=len(matching[k]),median=mid(matching[k])) for k in ('open','win','loss','flat')},
                  count=count,inferred=inferred)
    result['discipline'] = discipline({aliases[k]:raw(selected[k]) for k in order if k in selected},purchases,amount)
    if with_notes:
        result['journal']=dict(due=due,noted=noted,complete=complete,late=late,page=page,
                               items=receipt_page[(page-1)*12:page*12])
    return result
