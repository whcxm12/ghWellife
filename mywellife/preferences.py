"""Eight independently resettable areas, preserving all previous saved values."""
from copy import deepcopy
from hashlib import sha256
import json
import re
from .audit import make_event

COLUMNS='tags owner goal status priority plan due late description linked weight entry created completed next'.split()
DEFAULTS=dict(plan=dict(limit=6,rocks=3,time='06:00',capacity=None),priority=dict(hours=48),
              task=dict(due='',estimate=None,weight=1),tags=dict(order=[]),rule=dict(lead=0,time='18:00'),
              goal=dict(kind='day',remind=False),summary=dict(time='22:00'),
              list=dict(size=20,view='list',columns=COLUMNS[:8],preset=None))


def settings(tm):
    values=deepcopy(DEFAULTS)
    values.update(deepcopy(tm.data.get('preferences',{})))
    p=tm.get_daily_plan_settings()
    values['plan']=dict(limit=p['daily_plan_limit'],rocks=p['big_rock_limit'],time=p['generation_time'],capacity=p.get('capacity'))
    values['priority']['hours']=tm.get_urgency_threshold()
    values['summary']['time']=tm.get_daily_summary_generation_time()
    values['list']['preset']=tm.data['default_filter']
    order=[t['id'] for t in tm.list_tags() if t['active']]
    values['tags']['order']=order
    defaults=deepcopy(DEFAULTS)
    defaults['tags']['order']=sorted(order)
    saved=tm.data.get('preference_edits',{})
    state=[values,saved,tm.data['task_filters'],tm.data['task_tags']]
    return dict(areas=values,defaults=defaults,edits=saved,version=sha256(json.dumps(state,sort_keys=True).encode()).hexdigest())


def apply(tm,area,values,version,reset):
    state=settings(tm)
    if state['version']!=version or area not in DEFAULTS or type(reset)is not bool:raise ValueError()
    v=deepcopy(state['defaults'][area] if reset else values)
    if type(v)is not dict or set(v)!=set(DEFAULTS[area]):raise ValueError()
    for k in ('limit','rocks','hours','lead','size','capacity','estimate','preset'):
        if k not in v or k in ('capacity','estimate','preset') and v[k] is None:continue
        if type(v[k])is not int or not 0<=v[k]<=9007199254740991:raise ValueError()
    for k in ('time','due'):
        if k in v and not (k=='due' and v[k]=='') and not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',v[k]):raise ValueError()
    if area=='plan':tm.save_daily_plan_settings(v['limit'],v['rocks'],v['time'],v['capacity'])
    elif area=='priority':tm.set_urgency_threshold(v['hours'])
    elif area=='summary':tm.save_daily_summary_generation_time(v['time'])
    elif area=='tags':
        order=v['order']
        if sorted(order)!=state['defaults']['tags']['order'] or any(type(i)is not int for i in order):raise ValueError()
        for n,i in enumerate(order):
            tag=tm._active_tag(i)
            tm.save_tag(tag['name'],tag['color'],n,i)
    else:
        if area=='task':tm._task_fields('默认','',None,'','',estimate_minutes=v['estimate'],weight=v['weight'])
        if area=='goal' and (v['kind'] not in ('day','week','month','quarter','year') or type(v['remind'])is not bool):
            raise ValueError()
        if area=='list':
            if v['size'] not in (10,20,50,100) or v['view'] not in ('list','quadrants'):raise ValueError()
            cols=v['columns']
            if not isinstance(cols,list) or set(cols)-set(COLUMNS) or len(set(cols))!=len(cols):raise ValueError()
            if v['preset'] is not None and v['preset'] not in {f['id'] for f in tm.data['task_filters']}:raise ValueError()
            tm.data['default_filter']=v['preset']
        tm.data.setdefault('preferences',{})[area]=v
    edits=tm.data.setdefault('preference_edits',{})
    edits[area]=edits.get(area,0)+1
    tm.data['audit_events'].append(make_event('tasks','preferences',area,'reset' if reset else 'edit',list(v)))
