"""Only explicit, confirmed corrections can amend a closed plan or goal."""
import hashlib
import json
from copy import deepcopy
from datetime import date

from .audit import make_event
from .goal_scope import Scope
from .plan_history import _recorded_status
from .task_audit import journal


class ClosedScope(Scope):
    """Recalculate with frozen ownership, references and weights."""
    def __init__(self,snapshot):
        self.data=snapshot

    def list_projects(self):
        return [p for p in self.data['projects'] if not p.get('deleted_at')]

    def get_task(self,ident):
        return next(t for t in self.data['tasks'] if t['id']==ident)


def settle_plans(tm,today):
    for day,plan in tm.data['daily_plans'].items():
        if day>=today or not plan.get('track_history') or 'task_snapshots' in plan:continue
        with tm.business_transaction():
            tags={g['id']:g['name'] for g in tm.list_tags()}
            rows={}
            plan['target_ids']=sorted({i for g in tm.day_goals(day) for i in tm.day_members(g)})
            plan['totals_frozen']=True
            other={t['id'] for t in tm.data['tasks'] if tm.effort_minutes(t['id'],day) is not None}
            for i in set(plan['task_ids']+plan['target_ids'])|other:
                task=tm.get_task(i)
                rows[str(i)]=dict(due_at=task.get('due_at',''),estimate_minutes=task.get('estimate_minutes'),title=task['title'],status=task['status'],weight=task.get('weight') or 1,
                    tags=[tags[k] for k in task.get('tag_ids',[]) if k in tags],
                    minutes=tm.effort_minutes(i,day))
            plan['task_snapshots']=rows
            tm.data['audit_events'].append(make_event('tasks','daily_plan',day,'settle',['task_snapshots']))


def correction_members(snapshot):
    selected=snapshot['result'].get('included')
    return {t['id'] for t in snapshot['tasks']} if selected is None else set(selected)


def revised(tm,g,task,day):
    snap=deepcopy(g['snapshot'])
    result=snap['result']
    t=next(t for t in snap['tasks'] if t['id']==task['id'])
    status=_recorded_status(task,result['end'])
    if status:
        t['status']=status
        if status=='done':t['completed_at']=task.get('completed_at','')
    t['effort']=[e for e in t.get('effort',[]) if e['day']!=day]+[
        deepcopy(e) for e in task.get('effort',[]) if e['day']==day]
    if 'execution' in result:
        result.update(ClosedScope(snap).scope_progress(g))
    return snap


def detail(snap,i,day):
    t=next(t for t in snap['tasks'] if t['id']==i)
    minutes=sum(e['minutes'] for e in t.get('effort',[]) if e['day']==day)
    return dict(status=t['status'],minutes=minutes or None,progress=snap['result']['progress'])


class HistoryAdjust:
    def backfill_scope(self,ident,day,completion):
        task=self.get_task(ident)
        stops=sorted(e['at'][:10] for e in task.get('status_history',[]) if not e.get('inferred') and e.get('at','')[:10]>day)
        until=stops[0] if stops else '9999-12-31'
        def affected(start,end):
            return start<=day<=end or completion and day<end<until
        labels=['计划 '+d for d,p in self.data['daily_plans'].items()
                if ident in p['task_ids'] and affected(d,d)]
        for g in self.list_goals():
            snap=g.get('snapshot')
            if (snap and affected(snap['result']['start'],snap['result']['end'])
                    and ident in correction_members(snap)):
                labels.append(g['period']+' · '+g['title'])
        return labels

    def history_impact(self,ident,day):
        if date.fromisoformat(day).isoformat()!=day:raise ValueError()
        task=self.get_task(ident)
        plan=self.data['daily_plans'].get(day,{})
        before=plan.get('task_snapshots',{}).get(str(ident))
        affected=[]
        for g in self.list_goals():
            snap=g.get('snapshot')
            if not snap or not snap['result']['start']<=day<=snap['result']['end']:continue
            if ident not in correction_members(snap):continue
            update=revised(self,g,task,day)
            affected.append(dict(id=g['id'],title=g['title'],period=g['period'],
                    before=detail(snap,ident,day),after=detail(update,ident,day)))
        revision=[ident,day,task,self.data['daily_plans'],self.data['goals'],self.data.get('corrections',[])]
        version=hashlib.sha256(json.dumps(revision,sort_keys=True).encode()).hexdigest()
        change=None
        if before:
            old={k:before.get(k) for k in ('status','minutes')}
            after=dict(status=_recorded_status(task,day) or old['status'],minutes=self.effort_minutes(ident,day) or old['minutes'])
            change=dict(before=old,after=after)
        return dict(version=version,day=day,plan=change,goals=affected)

    @journal('history_correction')
    def correct_history(self,ident,day,ids,plan,reason,version):
        impact=self.history_impact(ident,day)
        if not reason.strip() or version!=impact['version'] or not (plan or ids):
            raise ValueError('Check correction')
        rows=[r for r in impact['goals'] if r['id'] in ids]
        if len(rows)!=len(ids) or plan and not impact['plan']:
            raise ValueError('Invalid correction scope')
        changes=[r for r in rows if r['before']!=r['after']]
        if plan and impact['plan']['before']!=impact['plan']['after']:
            self.data['daily_plans'][day]['task_snapshots'][str(ident)].update(impact['plan']['after'])
        elif not changes:
            raise ValueError('No changes')
        for row in changes:
            goal=self.get_goal(row['id'])
            goal['snapshot']=revised(self,goal,self.get_task(ident),day)
        event=make_event('tasks','task',ident,'correct_history',['history'])
        self.data['audit_events'].append(event)
        self.data.setdefault('corrections',[]).append(dict(event_id=event['id'],at=event['at'],day=day,
            id=ident,reason=reason.strip(),goals=rows,plan=impact['plan'] if plan else None))
        return self.get_task(ident)
