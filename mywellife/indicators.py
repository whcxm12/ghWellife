"""Measure individual indicators. Never average distinct units or invent a start."""
from datetime import date, timedelta
from decimal import Decimal, localcontext
from .goal_periods import bounds
import re


def number(value):
    if not isinstance(value,str) or not re.fullmatch(r'[+-]?(?:[0-9]{1,18}(?:\.[0-9]{1,8})?|\.[0-9]{1,8})',value.strip()):
        raise ValueError('Invalid indicator value')
    return Decimal(value.strip())


def recorded(tm, goal, unit):
    start = date.fromisoformat(bounds(goal['period_type'],goal['period'])[0])
    preceding = (start-timedelta(days=1)).isoformat()
    matches = [g for g in tm.list_goals() if g.get('indicator',{}).get('unit')==unit
               and g['period_type']==goal['period_type'] and g['title']==goal['title']
               and g['indicator']['direction']==goal['indicator']['direction']
               and g.get('progress_updated_at','')[:10]==preceding
               and bounds(g['period_type'],g['period'])[1]==preceding and g.get('actual_value')]
    return matches[0] if len(matches)==1 else None


def configure(tm, goal, fields, registered):
    keys={'direction','unit','baseline','increment','source','actual'}
    if goal['kind']!='quantitative' or not isinstance(fields,dict) or fields.keys()!=keys:
        raise ValueError('Invalid indicator')
    if not all(isinstance(v,str) and len(v)<=60 for v in fields.values()):
        raise ValueError('Invalid indicator fields')
    cfg={k:v.strip() for k,v in fields.items()}
    direction,unit=cfg['direction'],cfg['unit']
    if not unit or direction not in ('minimum','reduce','limit') or cfg['source'] not in ('manual','registration','record'):
        raise ValueError('Specify direction, unit and source')
    target=number(goal['target_value'])
    actual=cfg.pop('actual')
    if actual:
        number(actual)
        goal.update(actual_value=actual,progress_updated_at=registered)
    goal['indicator']=cfg
    if cfg['increment'] and (direction!='minimum' or number(cfg['increment'])<0):
        raise ValueError('Invalid increment')
    if direction=='reduce' or cfg['increment']:
        prior=recorded(tm,goal,unit)
        if cfg['source']=='record':
            if not prior:
                raise ValueError('No verified starting point')
            cfg.update(baseline=prior['actual_value'],from_goal=prior['id'])
        elif cfg['source']=='registration':
            start,end=bounds(goal['period_type'],goal['period'])
            if not start<=registered<=end:
                raise ValueError('Registration outside period')
            cfg.update(baseline=actual,registered=registered)
        initial=number(cfg['baseline'])
        if direction=='reduce' and initial<target:
            raise ValueError('Invalid reduction')
    else:
        cfg.update(baseline='',source='')


def display(value):
    return format(value.normalize(),'f')


def measure(goal, today):
    cfg=goal['indicator']
    direction=cfg['direction']
    target=number(goal['target_value'])
    unit=cfg['unit']
    if not goal['actual_value']:
        return dict(done=None,percent=None,progress=f'实际值未登记 · 目标 {target} {unit} · 不适用')
    actual=number(goal['actual_value'])
    numerator,denominator=actual,target
    done=actual>=target
    text=f'累计 {actual}/{target} {unit}'
    if cfg['increment']:
        numerator=actual-number(cfg['baseline'])
        denominator=number(cfg['increment'])
        done=numerator>=denominator
        text+=f' · 本期新增 {display(numerator)}/{denominator} {unit}'
    elif direction=='reduce':
        initial=number(cfg['baseline'])
        numerator,denominator=initial-actual,initial-target
        text=f'初始 {initial} · 当前 {actual} · 降低至 {target} {unit}'
        done=actual<=target
    elif direction=='limit':
        text=f'已用 {actual}/{target} {unit} · 不超过 {target}'
        done=actual<=target if today>bounds(goal['period_type'],goal['period'])[1] else None
    with localcontext() as ctx:
        ctx.prec=48
        ratio=round(numerator*100/denominator,2) if denominator else None
    pct='不适用' if ratio is None else display(ratio)+'%'
    verdict='期末判定' if done is None else ('已达成' if done else '未达成')
    label='使用率' if direction=='limit' else '完成度'
    return dict(done=done,percent=float(ratio) if ratio is not None else None,
                progress=f'{text} · {label} {pct} · {verdict}')
