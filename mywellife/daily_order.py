"""Daily membership, priority and capacity. Reordering never changes task dates."""
from datetime import timedelta


def order(tm,plan,now):
    day=plan['date']
    targets=tm.day_targets(day)
    manual=set(plan.get('manual_ids',[]))
    by_id={t['id']:t for t in tm.list_tasks()}
    def rank(ident):
        t=by_id.get(ident,{})
        due=t.get('due_at','')
        planned=t.get('planned_date','')
        if ident in manual:level=0
        elif ident in targets:level=1
        elif t.get('immediate_response'):level=2
        elif due and due+':00'<now.strftime('%Y-%m-%dT%H:%M:%S'):level=3
        elif due[:10]==day:level=4
        elif planned==day:level=5
        elif t:
            quadrant=tm.get_task_priority(t,now)['quadrant']
            level={'important_urgent':6,'important_not_urgent':7}.get(quadrant,8)
        else:level=8
        return (level,due or '~',planned or '~',t.get('created_at') or '~',ident)
    return rank


def capacity(tm,plan):
    total=sum(t.get('estimate_minutes') or 0 for t in tm.list_tasks() if t['id'] in plan['task_ids'])
    plan['over_time']=bool(plan.get('capacity') and total>plan['capacity'])
    tm._update_daily_plan_over_limit(plan)


def arrange(tm,plan,now):
    rank=order(tm,plan,now)
    for key in ('task_ids','candidate_task_ids'):
        plan[key]=sorted(set(plan[key]),key=rank)
    capacity(tm,plan)


def build(tm,now):
    day=now.date().isoformat()
    settings=tm.get_daily_plan_settings()
    eligible=[t for t in tm.list_tasks() if tm.is_task_eligible_for_daily_plan(t,day)]
    plan=dict(date=day,track_history=True,manual_ids=[],held_ids=[],task_ids=[],required_task_ids=[],
        big_rock_task_ids=[],manually_removed_task_ids=[],candidate_task_ids=[],
        limit=settings['daily_plan_limit'],big_rock_limit=settings['big_rock_limit'],
        capacity=settings.get('capacity'))
    rank=order(tm,plan,now)
    keys={t['id']:rank(t['id']) for t in eligible}
    selected=plan['task_ids']
    minutes=0
    for t in sorted(eligible,key=lambda t:keys[t['id']]):
        i=t['id']
        projected=minutes+(t.get('estimate_minutes') or 0)
        if keys[i][0]<5:plan['required_task_ids'].append(i)
        elif len(selected)>=plan['limit'] or plan['capacity'] and projected>plan['capacity']:
            plan['candidate_task_ids'].append(i)
            continue
        selected.append(i)
        minutes=projected
    targets=tm.day_targets(day)
    preferred=[i for i in selected if i in targets]
    if len(preferred)<=plan['big_rock_limit']:
        preferred.extend(i for i in selected if i not in targets and keys[i][0]>=5
                         and tm.get_task_priority(tm.get_task(i),now)['quadrant'].startswith('important_'))
        plan['big_rock_task_ids']=preferred[:plan['big_rock_limit']]
    capacity(tm,plan)
    return plan


def yesterday_tasks(tm,now):
    day=(now.date()-timedelta(days=1)).isoformat()
    history=tm.read_plan_history(day)
    return [t['id'] for t in history['tasks'] if t['status'] in ('todo','in_progress')
            and t['current'] and not t['current']['deleted'] and t['current']['status']!='done']
