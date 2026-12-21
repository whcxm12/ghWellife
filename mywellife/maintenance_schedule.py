"""One Beijing calendar for forecast, immediate creation and background retries."""
from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone
import re

ZONE = timezone(timedelta(hours=8))
EXPIRED = '已跳过，到期时间已过'


def local(now):
    return now.astimezone(ZONE) if now.tzinfo else now.replace(tzinfo=ZONE)


def candidate(tm, fields, rule_id=None):
    old = tm.get_maintenance_rule(rule_id) if rule_id else {}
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
    if kind == 'weekly':
        days = fields.get('weekdays')
        if not days or any(type(d) is not int or not 1 <= d <= 7 for d in days):
            raise ValueError('Select weekdays')
        result['weekdays'] = sorted(set(days))
    elif kind == 'monthly':
        result['day_of_month'] = int(fields['day_of_month'])
        if not 1 <= result['day_of_month'] <= 31:
            raise ValueError('Invalid day of month')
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
    if rule.get('paused'):
        return
    if rule['frequency'] == 'completion_based':
        yield date.fromisoformat(rule.get('next_due_date') or rule['first_due_date'])
        return
    day = min(today, date.fromisoformat(rule.get('checked_date',today.isoformat())))
    if rule['frequency'] == 'weekly':
        while True:
            if day.isoweekday() in rule['weekdays']:
                yield day
            day += timedelta(days=1)
    else:
        while True:
            last = monthrange(day.year,day.month)[1]
            yield day.replace(day=min(last,rule['day_of_month']))
            day = day.replace(day=last)+timedelta(days=1)


def occurrences(tm, rule, now, forecast=False):
    now = local(now)
    taken = {t.get('maintenance_due_date') for t in tm.data['tasks']
             if rule.get('id') and t.get('maintenance_rule_id') == rule['id']}
    taken.update(rule.get('skipped', {}))
    window = now.date()+timedelta(days=rule['lead_days'])
    future = 0
    for day in dates(rule, now.date()):
        if day > window and (not forecast or future >= 5):
            break
        key = day.isoformat()
        if key in taken:
            continue
        due = key+'T'+rule.get('due_time','18:00')
        expired = local(datetime.fromisoformat(due)) <= now
        if not expired:
            future += 1
        yield dict(generation=(day-timedelta(days=rule['lead_days'])).isoformat(),
                   planned_date=key, due_at=due, expired=expired, immediate=not expired and day<=window)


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
    return dict(rows=rows, immediate=immediate)


def generate(tm, rules, now):
    created = []
    for rule in rules:
        if rule.get('paused'):
            continue
        for item in occurrences(tm, rule, now):
            key = item['planned_date']
            if item['expired']:
                rule.setdefault('skipped',{})[key] = EXPIRED
                continue
            task = dict(id=tm.data['next_task_id'], title=rule['title'], status='todo',
                        source_idea_id=None, created_at=local(now).isoformat(),
                        maintenance_rule_id=rule['id'], maintenance_due_date=key,
                        planned_date=key, due_at=item['due_at'])
            tm.data['next_task_id'] += 1
            tm.data['tasks'].append(task)
            created.append(task)
        rule['checked_date'] = local(now).date().isoformat()
    return tuple(created)
