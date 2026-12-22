"""Signed-in overview and date-specific statistics. No model input here."""
from copy import copy
from datetime import datetime,timedelta
from .goal_periods import BEIJING,goal_view


def queues(tm,now):
    result={key:[] for key in ('focus','soon','late','pending','ideas','carry')}
    def add(key,item,detail=''):
        result[key].append(dict(id=item['id'],title=item.get('title') or item.get('text'),detail=detail))
    day=now.date().isoformat()
    end=(now.date()+timedelta(days=6)).isoformat()
    goals=tm.list_goals()
    linked=set()
    for g in goals:
        view=goal_view(g)
        if g.get('cancelled_at') or g.get('stopped') or g.get('carried_to'):continue
        if view['start']<=day<=view['end']:
            linked.update(g.get('project_ids',[]))
        snap=g.get('snapshot')
        if snap and not snap['result'].get('done') and any(
                t['status'] not in ('done','cancelled') and t['id'] in snap['result'].get('included',g['task_ids'])
                for t in snap['tasks']):
            add('carry',g,g['period'])
    for p in tm.list_projects():
        if p['status']=='pending':add('pending',p)
        if p['status'] in ('active','not_started','pending') and (p['id'] in linked or p['status']=='active'):
            pct=tm.project_progress(p['id'])['percent']
            add('focus',p,'不适用' if pct is None else f'{pct}%')
    for i in tm.list_ideas():
        if tm.idea_view(i)['state']=='pending':add('ideas',i)
    for t in sorted(tm.list_tasks(),key=lambda t:t.get('due_at','')):
        due=t.get('due_at','')
        if not due or due[:10]>end or t['status'] in ('done','cancelled'):continue
        add('late' if tm.is_task_overdue(t,now.replace(tzinfo=None)) else 'soon',t,due.replace('T',' '))
    return result


def progress_values(tm,day):
    result={}
    for p in tm.list_projects():
        pct=tm.project_progress(p['id'])['percent']
        result['项目 #'+str(p['id'])]=(p['title'],'不适用' if pct is None else f'{pct}%')
    for g in tm.list_goals():
        period=goal_view(g)
        if g['period_type'] in ('week','month') and period['start']<=day<=period['end']:
            label='周目标' if g['period_type']=='week' else '月目标'
            result[label+' #'+str(g['id'])]=(g['title'],tm.get_dashboard_goal_status(g,day))
    return result


def record_progress(tm,before,event):
    prior=copy(tm)
    prior.data=before
    day=datetime.fromisoformat(event['at']).astimezone(BEIJING).date().isoformat()
    old,current=progress_values(prior,day),progress_values(tm,day)
    for k in old.keys()|current.keys():
        if old.get(k)==current.get(k):continue
        rows=tm.data.setdefault('progress_by_date',{}).setdefault(day,{})
        rows[k]=dict(title=(current.get(k) or old[k])[0],
                     start=rows.get(k,{}).get('start',old.get(k,('','未建立'))[1]),
                     end=current.get(k,('','已删除'))[1])


def statistics(tm,day,today,now=None):
    plan=tm.data['daily_plans'].get(day,{})
    frozen=plan.get('task_snapshots',{})
    historical=day<today
    ids=set(plan.get('task_ids',[]))
    result=dict(planned=0,inside=0,outside=0,added=0,postponed=0,cancelled=0,late=0,
                incomplete=historical and not plan.get('totals_frozen'),goals=[],
                changes=tm.data.get('progress_by_date',{}).get(day,{}))
    cutoff=now.strftime('%Y-%m-%dT%H:%M') if now and day==today else day+'T23:59'
    for t in tm.data['tasks']:
        saved=frozen.get(str(t['id']))
        if not tm._task_created_on_or_before(t,day) or (t.get('deleted_at') or '9999')[:10]<=day:continue
        if historical and not saved and not t.get('status_history'):
            result['incomplete']=True
            continue
        status,completed=tm._task_state_on_date(t,day)
        if saved:
            status=saved['status']
            completed=saved.get('completed_at',completed)
        due=(saved or t).get('due_at','')
        planned=t['id'] in ids and status!='cancelled'
        result['planned']+=int(planned)
        if status=='done' and (completed or '')[:10]==day:
            result['inside' if planned else 'outside']+=1
        result['added']+=int(t.get('created_at','')[:10]==day)
        result['postponed']+=int(day in t.get('postponed_days',[]))
        result['cancelled']+=int(any(e['at'][:10]==day and e['status']=='cancelled' for e in t.get('status_history',[])))
        if due and due<cutoff and status not in ('done','cancelled'):result['late']+=1
    for g in tm.list_goals():
        if g['period_type']=='day' and g['period']==day:
            result['goals'].append(g['title']+' · '+tm.get_dashboard_goal_status(g,day))
    return result
