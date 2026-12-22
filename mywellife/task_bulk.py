"""Read-only batch plans and all-or-nothing application under the workspace lock."""
from datetime import date,datetime,timedelta
from uuid import uuid4
import hashlib
import json

from .task_audit import journal


class BatchChanged(ValueError):
    pass


def validate(tm,operation,value):
    if operation=='project':
        if value:tm.get_project(int(value))
    elif operation in ('goal','unlink'):
        tm.mutable_goal(int(value))
    elif operation=='planned_date':
        if value and date.fromisoformat(value).isoformat()!=value:raise ValueError()
    elif operation=='due_at':
        if value:datetime.strptime(value,'%Y-%m-%dT%H:%M')
    elif operation=='status':
        if value not in ('todo','in_progress','waiting','paused','done','cancelled'):raise ValueError()
    elif operation in ('important','urgent'):
        if value not in ('yes','no'):raise ValueError()
    elif operation not in ('today','delete'):
        raise ValueError()


def priority(tm,t,now,operation,value):
    quadrant=tm.get_task_priority(t,now)['quadrant']
    important=value=='yes' if operation=='important' else quadrant.startswith('important_')
    urgent=value=='yes' if operation=='urgent' else quadrant in ('important_urgent','not_important_urgent')
    return ('important_' if important else 'not_important_')+('urgent' if urgent else 'not_urgent')


def evaluate(tm,t,now,op,value):
    if t.get('deleted_at'):return '已在回收站','',False
    if op in ('planned_date','due_at'):
        if value==t.get(op,''):return '无需变更','',False
        conflict=tm.has_schedule_conflict(dict(t,**{op:value}))
        return '',(value or '清空日期')+(' · 排期冲突' if conflict else ''),False
    if op=='project':
        if t.get('project_id')==(int(value) if value else None):return '归属未改变','',False
        return '',tm.get_project(int(value))['title'] if value else '取消归属',True
    if op in ('goal','unlink'):
        g=tm.mutable_goal(int(value))
        if (t['id'] in g['task_ids'])==(op=='goal'):return '关联无需变更','',False
        return '',g['title'],False
    if op=='status':
        if t['status']==value:return '状态相同','',False
        if t['status']=='cancelled' and value!='todo':return '需要先恢复为待办','',False
        rule=tm.get_maintenance_rule(t['maintenance_rule_id']) if t.get('maintenance_rule_id') else None
        if rule and rule['frequency']=='completion_based':
            if t['status']=='done':return '完成后计周期不可直接撤销','',False
            if value=='done':
                days=rule['interval_days']
                return '',f'完成日 {now.date()}，间隔 {days} 天，下次到期 {now.date()+timedelta(days=days)}',True
        return '','更新执行状态',value=='cancelled' or t['status']=='cancelled'
    if op=='today':
        day=now.date().isoformat()
        plan=tm.data['daily_plans'].get(day)
        if not plan:return '今日计划尚未生成','',False
        if t['id'] in plan['task_ids']:return '已在今日计划','',False
        if t['status']=='done':return '已完成','',False
        info=[]
        if t['status'] in ('waiting','paused','cancelled'):info.append('是否恢复任务并加入计划？')
        if t.get('planned_date','')>day:info.append('提前执行，保留原日期' if value=='keep' else '计划日改为今天')
        if t['id'] in plan.get('manually_removed_task_ids',[]):info.append('今天已移出，重新加入')
        return '',' · '.join(info) or '加入今日计划',bool(info)
    if op in ('important','urgent'):
        return '','手动调整象限',False
    return '','移入回收站，退出有效进度',True


class TaskBulk:
    def batch_preview(self,now,ids,operation,value):
        if (not isinstance(ids,list) or not ids or any(type(i)is not int or i<1 for i in ids)
                or len(set(ids))!=len(ids) or not isinstance(value,str)):
            raise ValueError()
        with self.lock:
            validate(self,operation,value)
            valid,excluded,versions=[],[],[]
            confirm=False
            for i in ids:
                t=self.get_task(i)
                reason,impact,extra=evaluate(self,t,now,operation,value)
                (excluded if reason else valid).append(dict(id=i,title=t['title'],message=reason or impact))
                if not reason:
                    versions.append(self.daily_plan_task_version(i))
                    confirm|=extra
            day=now.date().isoformat()
            evidence=[ids,operation,value,valid,excluded,versions,day,self.project_tree_version(),
                      self.data['goals'],self.data.get('goal_edit_revision',0),
                      self.data['daily_plans'].get(day),self.get_urgency_threshold()]
            token=hashlib.sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest()
            return dict(valid=valid,excluded=excluded,confirm=confirm,token=token)

    @journal('task_bulk')
    def apply_batch(self,now,ids,operation,value,token,confirmed):
        view=self.batch_preview(now,ids,operation,value)
        if token!=view['token'] or not view['valid'] or (view['confirm'] and confirmed is not True):
            raise BatchChanged()
        batch=uuid4().hex
        for row in view['valid']:
            i=row['id']
            task=self.get_task(i)
            if operation=='today':
                self.include_today(task,now,value=='keep')
            elif operation=='delete':
                self.delete_task(i,now.isoformat())
                task['batch']=batch
            elif operation=='status':
                self.transition(i,value,now,confirmed=confirmed)
            elif operation in ('important','urgent'):
                self.save_task_priority_override(i,priority(self,task,now,operation,value))
            elif operation in ('goal','unlink'):
                self.update_goal_member(int(value),'task_ids',i,operation=='goal')
            else:
                fields={k:task.get(k,'') for k in ('title','description','planned_date','due_at')}
                fields['project_id']=task.get('project_id')
                if operation=='project':fields['project_id']=int(value) if value else None
                else:fields[operation]=value
                self.edit_task(i,self.daily_plan_task_version(i),**fields)
        return dict(id=view['valid'][0]['id'])

    @journal('include_today')
    def include_today(self,task,now,keep,manual=True):
        day=now.date().isoformat()
        if task['status']=='done' or task.get('deleted_at'):
            raise ValueError('Unavailable')
        plan=self.data['daily_plans'][day]
        if manual and task['id'] not in plan.setdefault('manual_ids',[]):plan['manual_ids'].append(task['id'])
        if task['status'] in ('waiting','paused','cancelled'):
            self.transition(task['id'],'todo',now,confirmed=True)
        if task.get('planned_date','')>day:
            if keep:task['early_day']=day
            else:task['planned_date']=day
        for key in ('manually_removed_task_ids','candidate_task_ids'):
            if task['id'] in plan.get(key,[]):
                plan[key].remove(task['id'])
        if task['id'] not in plan['task_ids']:
            plan['task_ids'].append(task['id'])
            task['plan_membership_revision']=task.get('plan_membership_revision',0)+1
            self._update_daily_plan_over_limit(plan)
        return task
