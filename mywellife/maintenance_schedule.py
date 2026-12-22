"""One Beijing calendar for forecast, immediate creation and background retries."""
from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone
import re
from copy import deepcopy
from .rule_template import validate,instance,synchronization

ZONE = timezone(timedelta(hours=8))
EXPIRED = '已跳过，到期时间已过'


def local(now):
    return now.astimezone(ZONE) if now.tzinfo else now.replace(tzinfo=ZONE)


def backlog(tm,rule):
    if not rule.get('id'):
        return 0
    return sum(1 for task in tm.list_maintenance_tasks(rule['id'])
               if not task.get('deleted_at') and task['status'] not in ('done','cancelled'))


def candidate(tm, fields, rule_id=None):
    old = tm.get_maintenance_rule(rule_id) if rule_id else {}
    if old.get('deleted_at') or old.get('terminated'):raise ValueError('Closed rule')
    kind = fields.get('frequency')
    title = fields.get('title', '').strip()
    clock = fields.get('due_time', '18:00')
    lead = int(fields.get('lead_days', 0))
    if not title or (old and old['frequency'] != kind) or lead < 0:
        raise ValueError('Invalid schedule')
    if not re.fullmatch('[0-9]{2}:[0-9]{2}', clock):
        raise ValueError('Invalid time')
    time.fromisoformat(clock)
    result = dict(old, title=title, frequency=kind, lead_days=lead, due_time=clock)
    start=fields.get('start_date',old.get('start_date',''))
    end=fields.get('end_date',old.get('end_date',''))
    for value in (start,end):
        if value and date.fromisoformat(value).isoformat()!=value:
            raise ValueError('Invalid range')
    if end and end<start:
        raise ValueError('End before start')
    result.update(start_date=start,end_date=end)
    limit=fields.get('limit_backlog',old.get('limit_backlog',False))
    if type(limit) is not bool:
        raise ValueError('Invalid backlog setting')
    result['limit_backlog']=limit or kind=='completion_based'
    if 'template' in fields or 'template' in result:
        result['template']=validate(tm,fields.get('template',old.get('template')),result)
    if kind=='daily':
        return result
    if kind=='interval':
        origin=fields.get('origin','')
        interval=int(fields['interval_days'])
        if not origin or date.fromisoformat(origin).isoformat()!=origin or interval<1:
            raise ValueError('Invalid interval')
        result.update(origin=origin,interval_days=interval)
    elif kind=='yearly':
        annual=fields.get('annual','')
        if not annual or date.fromisoformat('2000-'+annual).isoformat()[5:]!=annual:
            raise ValueError('Invalid anniversary')
        result['annual']=annual
    elif kind == 'weekly':
        days = fields.get('weekdays')
        if not days or any(type(d) is not int or not 1 <= d <= 7 for d in days):
            raise ValueError('Select weekdays')
        result['weekdays'] = sorted(set(days))
    elif kind == 'monthly':
        days=fields.get('month_days')
        if days is None:
            days=[int(fields['day_of_month'])]
        if not isinstance(days,list) or not days or any(type(d)is not int or not 1<=d<=31 for d in days):
            raise ValueError('Invalid monthly dates')
        result['month_days']=sorted(set(days))
        result['day_of_month']=min(days)
    elif kind == 'completion_based':
        first = fields['first_due_date']
        interval = int(fields['interval_days'])
        if date.fromisoformat(first).isoformat() != first or interval < 1:
            raise ValueError('Invalid interval')
        result.update(first_due_date=first, interval_days=interval)
        if old.get('next_due_date') and interval != old['interval_days']:
            recalculate(tm, result)
    else:
        raise ValueError('Unknown frequency')
    return result


def recalculate(tm, rule):
    history = tm.list_maintenance_tasks(rule['id'])
    if any(t.get('maintenance_due_date') == rule['next_due_date'] for t in history):
        return
    last = max((t['completed_at'] for t in history if t['status']=='done' and t.get('completed_at')), default=None)
    if last:
        rule['next_due_date'] = (local(datetime.fromisoformat(last)).date()
                                 + timedelta(days=rule['interval_days'])).isoformat()


def dates(rule, today):
    if rule.get('paused') or rule.get('terminated') or rule.get('deleted_at'):
        return
    if rule['frequency'] == 'completion_based':
        yield date.fromisoformat(rule.get('next_due_date') or rule['first_due_date'])
        return
    day = min(today, date.fromisoformat(rule.get('checked_date',today.isoformat())))
    if rule.get('failures'):
        day=min(day,date.fromisoformat(min(rule['failures'])))
    if rule.get('start_date'):
        day=max(day,date.fromisoformat(rule['start_date']))
    kind=rule['frequency']
    if kind=='interval':
        origin=date.fromisoformat(rule['origin'])
        every=rule['interval_days']
        day=origin+timedelta(days=max(0,((day-origin).days+every-1)//every)*every)
    while True:
        if kind=='monthly':
            last=monthrange(day.year,day.month)[1]
            requested=rule.get('month_days') or [rule['day_of_month']]
            for d in sorted({min(n,last) for n in requested}):
                yield day.replace(day=d)
            day=day.replace(day=last)+timedelta(days=1)
        elif kind=='yearly':
            month,n=map(int,rule['annual'].split('-'))
            yield date(day.year,month,min(n,monthrange(day.year,month)[1]))
            day=date(day.year+1,1,1)
        else:
            if kind!='weekly' or day.isoweekday() in rule['weekdays']:
                yield day
            day+=timedelta(days=rule['interval_days'] if kind=='interval' else 1)


def occurrences(tm, rule, now, forecast=False):
    now = local(now)
    taken = {t.get('maintenance_due_date') for t in tm.data['tasks']
             if rule.get('id') and rule['id'] in (t.get('maintenance_rule_id'),t.get('original_rule_id'))
             and (rule['frequency']!='completion_based' or t.get('cycle',0)==rule.get('cycle',0))}
    if rule['frequency']!='completion_based':
        taken.update(rule.get('skipped', {}))
    else:
        taken.update(rule.get('skipped_cycles',{}).get(str(rule.get('cycle',0)),[]))
    start=date.fromisoformat(rule['start_date']) if rule.get('start_date') else date.min
    end=date.fromisoformat(rule['end_date']) if rule.get('end_date') else date.max
    if now.date()>end or (not forecast and now.date()<start):
        return
    window = now.date()+timedelta(days=rule['lead_days'])
    limited=rule.get('limit_backlog') or rule['frequency']=='completion_based'
    blocked=limited and backlog(tm,rule)>0
    future = 0
    for day in dates(rule, now.date()):
        if day<start:
            continue
        if day>end:
            break
        if day > window and (not forecast or future >= 5):
            break
        key = day.isoformat()
        if key in taken:
            continue
        due = key+'T'+rule.get('due_time','18:00')
        expired = local(datetime.fromisoformat(due)) <= now
        if not expired:
            if blocked:
                break
            future += 1
            blocked=limited
        yield dict(generation=max(start,day-timedelta(days=rule['lead_days'])).isoformat(),
                   planned_date=(day-timedelta(days=rule.get('template',{}).get('plan_lead',0))).isoformat(), due_at=due, expired=expired, immediate=not expired and start<=now.date() and day<=window)


def require_future(rule, now):
    if rule['frequency'] == 'completion_based':
        day = rule.get('next_due_date') or rule['first_due_date']
        if local(datetime.fromisoformat(day+'T'+rule.get('due_time','18:00'))) <= local(now):
            raise ValueError('Reselect future due date')


def preview(tm, now, fields, rule_id=None):
    rule = candidate(tm, fields, rule_id)
    if not rule_id or (not rule.get('next_due_date') and fields.get('first_due_date') != tm.get_maintenance_rule(rule_id).get('first_due_date')):
        require_future(rule, now)
    rows, immediate = [], 0
    for item in occurrences(tm,rule,now,forecast=True):
        if not item['expired'] and len(rows)<5:
            rows.append(item)
        immediate += item['immediate']
    details=synchronization(tm,rule) if rule_id and fields.get('sync') else {}
    return dict(rows=rows, immediate=immediate,backlog=backlog(tm,rule),**details)


def project_block(tm,rule):
    owner=rule.get('template',{}).get('project_id')
    if not owner:return ''
    projects={p['id']:p for p in tm.data['projects']}
    pending=[owner]
    seen=set()
    while pending:
        i=pending.pop()
        if i in seen:continue
        seen.add(i)
        p=projects.get(i)
        if not p or p.get('deleted_at'):return '模板所属项目已删除，请恢复项目或修改模板。'
        if p['status']=='completed':return '项目已结项，请重开项目或修改模板。'
        if p.get('parent_project_id'):pending.append(p['parent_project_id'])
        pending.extend(q['id'] for q in projects.values() if not q.get('deleted_at') and i in q.get('references',[]))
    return ''


def generate(tm, rules, now, automatic=False,only=None):
    created = []
    for rule in rules:
        if rule.get('paused') or rule.get('terminated') or rule.get('deleted_at'):
            continue
        if automatic and (message:=project_block(tm,rule)):
            rule['project_block']=message
            continue
        rule.pop('project_block',None)
        for item in occurrences(tm, rule, now):
            key = item['due_at'][:10]
            if only and key!=only:continue
            if item['expired']:
                rule.get('failures',{}).pop(key,None)
                rule.setdefault('skipped',{})[key] = EXPIRED
                if rule['frequency']=='completion_based':
                    rule.setdefault('skipped_cycles',{})[str(rule.get('cycle',0))]=[key]
                continue
            if key in rule.get('failures',{}) and not only:continue
            task = dict(id=tm.data['next_task_id'], title=rule['title'], status='todo',
                        source_idea_id=None, created_at=local(now).isoformat(),
                        maintenance_rule_id=rule['id'], maintenance_due_date=key,
                        planned_date=key, due_at=item['due_at'])
            if rule.get('template'):
                try:
                    fields=instance(rule,key)
                except (ValueError,TypeError,KeyError,OverflowError):
                    if not automatic:raise
                    rule.setdefault('failures',{})[key]='生成失败，请核对模板后重试'
                    continue
                task.update(fields,template_snapshot=deepcopy(fields))
            if rule['frequency']=='completion_based':
                task['cycle']=rule.get('cycle',0)
            tm.data['next_task_id'] += 1
            rule.get('failures',{}).pop(key,None)
            tm.data['tasks'].append(task)
            created.append(task)
        if not only:rule['checked_date'] = local(now).date().isoformat()
    return tuple(created)
