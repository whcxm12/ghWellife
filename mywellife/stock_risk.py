"""Private, non-persistent checks at the proposed business time."""
from datetime import date, timedelta
from decimal import Decimal as D
from hashlib import sha256
import json
import re

from .stock import money
from .stock_decisions import revision, versions
from .stock_review_events import buys_and_sales, percent, symbol


def preview(ledger, data):
    with ledger.connect() as db:
        db.execute('BEGIN')
        try:
            return _assess(ledger, db, data, data.get('budget', ''), data.get('amounts') is True)
        finally:
            db.rollback()


def _plan(db, buys):
    notes = versions(db)
    choices = []
    for b in buys:
        rid = b['id']
        if rid in notes:
            rev = revision(db, rid)
            for note in reversed(notes[rid]):
                if note['budget'] and note['revision']==rev:
                    choices.append((note['recorded'],rid,note['version'],note['budget']))
                    break
    return max(choices, default=None)


def _exposure(ledger, db, state, key, item):
    day = date.fromisoformat(item['occurred_at'][:10])
    if day == date.min:
        return None
    ledger._value_market(db,state,(day-timedelta(days=1)).isoformat(),'workspace')
    own = D(item['price'])*item['quantity']
    others = D(0)
    for stock in state['holdings']:
        if symbol(stock)==key:
            own += D(item['price'])*stock['quantity']
        elif stock['close'] is None:
            return None
        else:
            others += D(stock['close'])*stock['quantity']
    return percent(own,own+others)


def _assess(ledger, db, data, budget, amounts):
    raw = {k:data.get(k) for k in ('exchange','code','quantity','price','fee','occurred_at')}
    item = ledger._normalize_record(dict(raw,kind='buy',reason='预检'))
    if not isinstance(budget,str) or (budget and (not re.fullmatch(r'[0-9]{1,14}(?:\.[0-9]{1,2})?',budget) or D(budget)<=0)):
        raise ValueError('请检查本次计划上限。')
    when = item['occurred_at']
    records = [t for t in ledger._records(db) if t['occurred_at']<=when]
    if any(t['occurred_at']==when[:10] for t in records):
        raise ValueError('当日有未指定时分秒的流水，请先核对业务顺序。')
    if any(t['occurred_at']==when for t in records) and data.get('same_time_order_confirmed') is not True:
        raise ValueError('请先核对同秒成交顺序。')
    state = ledger._state(records)
    key = symbol(item)
    holding = next((x for x in state['holdings'] if symbol(x)==key),None)
    cid = holding['current_cycle_id'] if holding else None
    rows = [t for t in state['records'] if cid and t.get('cycle_id')==cid]
    buys = [t for t in rows if t['kind']=='buy']
    prior = _plan(db,buys)
    original = prior[-1] if prior else ''
    before = sum((D(t['cost_exact']) for t in buys),D(0))
    cost = D(item['price'])*item['quantity']+D(item['fee'])
    after = before+cost
    groups = buys_and_sales([*rows,dict(item,cost_exact=str(cost))])
    number = sum(g['side']=='buy' and g['type']!='first' for g in groups)
    def status(value):
        if not value:
            return 'none'
        return 'over' if after>D(value) else 'at' if after==D(value) else 'within'
    current, proposed = status(original),status(budget)
    required = number>=3 or any(x in ('over','at') for x in (current,proposed))
    weight = _exposure(ledger,db,state,key,item)
    evidence = [item,cid,number,str(before),prior,budget,weight,groups[-1]['type']]
    tag = sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest()
    out = dict(number=number,required=required,plan=current,proposed=proposed,
               weight=weight,tag=tag,below=groups[-1]['type']=='down')
    if amounts:
        out.update(before=money(before),cost=money(cost),after=money(after),budget=original)
    return out


def record_trade(ledger, data, create):
    from .stock_decisions import save_decision

    def verify(db, budget):
        if data.get('kind') != 'buy':
            return None
        hint = _assess(ledger,db,data,budget,True)
        tag = hint.pop('tag')
        hint['confirmed'] = data.get('ack')==tag
        if hint['required'] and not hint['confirmed'] or data.get('ack') and not hint['confirmed']:
            raise ValueError('请刷新买入风险提示并核对后再记账。')
        return hint

    if 'decision' in data:
        return save_decision(ledger, data, create, verify=verify)
    with ledger.command_transaction() as db:
        verify(db,'')
        return create()['id']


def _outcomes(items, amount):
    valid = [(alias,p) for alias,p,_,_ in items if p is not None]
    wins = [p for _,p in valid if p>0]
    losses = [-p for _,p in valid if p<0]
    win = sum(wins)/len(wins) if wins else None
    loss = sum(losses)/len(losses) if losses else None
    worst = min(valid,key=lambda t:t[1],default=(None,None)) if losses else (None,None)
    if len(items)!=len(valid):
        win = loss = None
        worst = (None,None)
    return dict(n=len(items),missing=len(items)-len(valid),wins=len(wins),losses=len(losses),
                flat=len(valid)-len(wins)-len(losses),win=amount(win),loss=amount(loss),
                ratio=money(loss/win) if win and loss else None,larger=bool(win and loss and loss>win),
                worst=worst[0],drag=amount(worst[1]),open=sum(t[2] for t in items),
                total=amount(sum((p for _,p in valid),D(0))) if items and len(items)==len(valid) else None)


def discipline(rows, events, amount):
    """Two populations: period P&L by security and buys made in the period."""
    result = dict(first=_outcomes([t for t in events if t[3]=='first'],amount),
                  add=_outcomes([t for t in events if t[3]!='first'],amount),
                  worst=None,best=None,afterLoss=None,afterBoth=None,fragile=False)
    if any(v is None for v in rows.values()):
        return result
    losing = [k for k,v in rows.items() if v<0]
    winning = [k for k,v in rows.items() if v>0]
    if not losing:
        return result
    low = min(losing,key=rows.get)
    remaining = sum(rows.values())-rows[low]
    result.update(worst=low,afterLoss=amount(remaining))
    if winning:
        high = max(winning,key=rows.get)
        both = remaining-rows[high]
        result.update(best=high,afterBoth=amount(both),fragile=remaining>0 and both<=0)
    return result
