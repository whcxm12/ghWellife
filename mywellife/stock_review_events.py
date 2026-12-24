"""Event samples use only effective, unadjusted closes available by the cutoff."""
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal as D
from statistics import median

HORIZONS = (5, 20, 60)
ZERO = D(0)


def day(row):
    return row['occurred_at'][:10]


def age(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def symbol(row):
    return row['exchange'] + row['code']


def percent(value, base=1):
    return round(float(value / base) * 100, 2) if base else None


def mid(items):
    return float(median(items)) if items else None


def price_series(db, end, keys):
    """Scan each price once. Apply latest corrections, voids and restores in order."""
    import json
    # A pristine account has no revision table and no instruments to price.
    if not keys:
        return {}
    quotes = {k:{} for k in keys}
    for ex, code, d, raw in db.execute('SELECT exchange,code,day,payload FROM stock_bars WHERE day<=?',(end,)):
        if ex+code in quotes:
            quotes[ex+code][d] = D(json.loads(raw)['close'])
    for ref, raw, voided in db.execute(
            "SELECT object_id,payload,voided FROM stock_revisions WHERE object_type='daily_bar' ORDER BY id"):
        ex, code, d = ref.split(':')
        if ex+code not in quotes or d > end:
            continue
        if voided:
            quotes[ex+code].pop(d, None)
        else:
            quotes[ex+code][d] = D(json.loads(raw)['close'])
    return {k:dict(sorted(v.items())) for k,v in quotes.items()}


def contribution(row):
    kind = row['kind']
    if kind == 'buy':
        return -D(row['cost_exact']), row['quantity']
    if kind == 'sell':
        return D(row['price'])*row['quantity']-D(row['fee']), -row['quantity']
    if kind == 'bonus_shares':
        return ZERO, row['quantity']
    return D(row['amount']) * (1 if kind=='dividend' else -1), 0


def path(rows, values, end, amount):
    dates = list(values)
    start = day(rows[0])
    i = qty = below = count = 0
    cash = ZERO
    peak = last = None
    for d in dates[bisect_left(dates,start):]:
        if d > end:
            break
        while i < len(rows) and day(rows[i]) <= d:
            delta, shares = contribution(rows[i])
            cash += delta
            qty += shares
            i += 1
        last = cash + values[d]*qty
        peak = last if peak is None else max(last, peak)
        below += last < 0
        count += 1
    return dict(below=below, priced=count, peak=amount(peak),
                giveback=amount(peak-last) if count else None)


def buys_and_sales(rows):
    """Handle fills in business order, never combine across opposite sides."""
    groups = []
    qty, cost = 0, ZERO
    for r in rows:
        side = r['kind']
        if side == 'bonus_shares':
            qty += r['quantity']
            continue
        if side not in ('buy','sell'):
            continue
        if not groups or groups[-1]['side'] != side or groups[-1]['date'] != day(r):
            groups.append(dict(side=side, date=day(r), qty=0, value=ZERO, fills=[],
                               prior=cost/qty if qty and cost>0 else None, held=qty))
        item = groups[-1]
        item['value'] += D(r['price'])*r['quantity']
        item['qty'] += r['quantity']
        item['fills'].append(r)
        if side == 'buy':
            cost += D(r['cost_exact'])
            qty += r['quantity']
        else:
            cost -= sum(D(m['cost_exact']) for m in r['matches'])
            qty -= r['quantity']
        item['after'] = qty
    for g in groups:
        g['price'] = g['value']/g['qty']
        if g['side']=='sell':
            g['type'] = 'reduce' if g['after'] else 'exit'
        elif not g['held']:
            g['type'] = 'first'
        elif g['prior'] is None:
            g['type'] = 'unknown'
        else:
            g['type'] = 'down' if g['price'] < g['prior'] else 'up'
    return groups


def sample(group, quotes, dates, rights):
    d = group['date']
    i = bisect_left(dates,d)
    if i >= len(dates) or dates[i]!=d:
        return 'missing'
    if i+60 >= len(dates):
        return 'short'
    if any(age(d,r)>=-7 and age(r,dates[i+60])>=-7 for r in rights):
        return 'rights'
    for j in range(i+1,i+61):
        a,b = dates[j-1],dates[j]
        if age(a,b)>15 or abs(quotes[b]/quotes[a]-1)>D('0.25'):
            return 'jump'
    return [quotes[dates[i+h]]/group['price']-1 for h in HORIZONS]


def observations(events):
    result = {}
    for name, kinds in {'first':['first'], 'add':['down','up','unknown'], 'down':['down'],
                        'sell':['exit','reduce'], 'exit':['exit']}.items():
        selected = [e for e in events if e[1] in kinds]
        reasons = Counter(e[3] for e in selected if isinstance(e[3],str))
        valid = [e for e in selected if isinstance(e[3],list)]
        stats = []
        for i,h in enumerate(HORIZONS):
            if not valid:
                break
            by_key = defaultdict(list)
            for key,_,_,values in valid:
                by_key[key].append(values[i])
            stats.append(dict(days=h, up=sum(e[3][i]>0 for e in valid),
                              median=percent(median([e[3][i] for e in valid])),
                              balanced=percent(median([median(v) for v in by_key.values()])),
                              weighted=percent(sum(e[2]*e[3][i] for e in valid),sum(e[2] for e in valid))))
        result[name] = dict(count=len(selected), used=len(valid), securities=len({e[0] for e in valid}),
                            excluded=dict(reasons), stats=stats)
    return result


def batch_pnl(records, stocks):
    """One contribution per original buy, even for bonus shares in a new cycle."""
    totals = defaultdict(lambda: ZERO)
    unknown = set()
    for r in records:
        if r['kind']=='sell':
            for m in r['matches']:
                totals[m['source_buy_id']] += D(m['realized_exact'])
        elif r['kind'] in ('buy','bonus_shares') and r['remaining_quantity']:
            close = stocks[symbol(r)]['close']
            if r['kind']=='buy':
                if close is None:
                    unknown.add(r['id'])
                else:
                    totals[r['id']] += D(close)*r['remaining_quantity']-D(r['remaining_cost_exact'])
            else:
                # Only orphaned shares are separate lots. Do not invent a split
                # if the remaining source shares cannot be identified.
                sources = {a['source_buy_id'] for a in r['allocations']}
                if close is None or len(sources)!=1:
                    unknown.update(sources)
                else:
                    totals[next(iter(sources))] += D(close)*r['remaining_quantity']
    return totals, unknown
