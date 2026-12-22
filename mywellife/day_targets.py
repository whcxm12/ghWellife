"""The daily goal and plan are separate, including an explicit opt-out for today."""
from .goal_cycle import editable
from .goal_periods import goal_view
from .task_audit import journal


class DayConfirmation(ValueError):
    def __init__(self,items):
        self.items=items


class DayTargets:
    def priority_goals(self,ident,day):
        result=[]
        for g in self.list_goals():
            span=goal_view(g)
            if not editable(g) or not span['start']<=day<=span['end']:
                continue
            selected=g.get('scope',{}).get('mode')=='selected'
            if selected or (g['period_type'] in ('month','week') and g.get('project_ids')):
                included=self.scope_progress(g)['included']
            else:
                included=g['task_ids']
            if ident in included:
                result.append(g)
        return result

    def day_goals(self,day):
        return [g for g in self.list_goals() if editable(g) and g['period_type']=='day' and g['period']==day]

    def day_targets(self,day):
        return {i for g in self.day_goals(day) for i in self.day_members(g)}

    def day_members(self,g):
        if g.get('scope',{}).get('mode')=='selected':
            return set(self.scope_progress(g)['included'])
        return set(g['task_ids'])

    def sync_day_targets(self,before,now,choices=None):
        day=now.date().isoformat()
        plan=self.data['daily_plans'].get(day,{})
        pending=[]
        decisions={}
        if choices is not None and not isinstance(choices,dict):raise ValueError()
        for ident in sorted(self.day_targets(day)-before):
            task=self.get_task(ident)
            if ident in plan.get('task_ids',[]) or task['status']=='done':continue
            removed=ident in plan.get('manually_removed_task_ids',[])
            future=task.get('planned_date','')>day
            blocked=task['status'] in ('paused','waiting','cancelled')
            if removed or future or blocked:
                key='|'.join(map(str,(day,ident,task['status'],task.get('planned_date',''),removed)))
                decision=(choices or {}).get(key)
                if decision not in ('only','keep','join') or decision=='only' and not removed:
                    pending.append(dict(key=key,title=task['title'],removed=removed,future=future,blocked=blocked))
                decisions[ident]=decision
            else:
                decisions[ident]=''
        if pending:raise DayConfirmation(pending)
        for ident,choice in decisions.items():
            self.day_action(ident,now,'target',choice)

    @journal('day_action')
    def day_action(self,ident,now,action,choice=''):
        day=now.date().isoformat()
        task=self.get_task(ident)
        if task.get('deleted_at'):raise ValueError()
        plan=self.data['daily_plans'].get(day)
        linked=[g for g in self.day_goals(day) if ident in self.day_members(g)]
        if action=='remove':
            if not linked or choice not in ('keep','remove'):raise ValueError()
            for g in linked:
                if g.get('single_target') and len(g['task_ids'])==1 and not g.get('project_ids'):
                    self.goal_action(g['id'],'cancel',now)
                    continue
                if g.get('scope',{}).get('mode')=='selected':
                    self.set_goal_scope(g['id'],'selected',sorted(self.day_members(g)-{ident}),[])
                if ident in g['task_ids']:
                    self.update_goal_member(g['id'],'task_ids',ident,False)
            if choice=='remove' and plan and ident in plan['task_ids']:
                self.remove_task_from_daily_plan(day,ident)
            return task
        if action=='rock':
            if not plan or ident not in plan['task_ids'] or task['status']=='done':
                raise ValueError()
            rocks=plan['big_rock_task_ids']
            if ident in rocks:rocks.remove(ident)
            elif len(rocks)<plan['big_rock_limit']:rocks.append(ident)
            else:raise ValueError('Rock limit')
            return task
        if action not in ('target','join') or choice not in ('','join','only','keep'):
            raise ValueError()
        if task['status']=='done' and action=='join':raise ValueError()
        if action=='target' and not linked:
            goal=self.create_goal('day',day,task['title'],'完成所选任务','qualitative')
            goal['single_target']=True
            self.update_goal_member(goal['id'],'task_ids',ident,True)
        if choice=='only':
            if action!='target' or not plan or ident not in plan['manually_removed_task_ids']:
                raise ValueError()
            return task
        if task['status']=='done':return task
        if not choice and (task['status'] in ('waiting','paused','cancelled')
                or task.get('planned_date','')>day or plan and ident in plan['manually_removed_task_ids']):
            raise ValueError('Confirm plan change')
        if not plan:
            plan=self.generate_daily_plan(now.replace(hour=23,minute=59))
        self.include_today(task,now,choice=='keep',manual=action=='join')
        rocks=plan['big_rock_task_ids']
        if action=='target' and len(rocks)<plan['big_rock_limit'] and ident not in rocks:
            rocks.append(ident)
        return task
