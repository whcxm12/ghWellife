"""Explicit rule holds and instance actions. Pausing never changes prior occurrences."""
from datetime import date,datetime
from .task_audit import journal, automatic_context
from .rule_history import following
from .maintenance_schedule import generate,local,require_future,occurrences


class RuleCycle:
    @journal('rule_action')
    def rule_action(self,ident,action,now,day='',effect='none',resume_tasks=False,clock=''):
        rule=self.get_maintenance_rule(ident)
        when=local(now)
        today=when.date().isoformat()
        if bool(rule.get('deleted_at'))!=(action=='restore'):
            raise ValueError('Deleted rule')
        if rule.get('terminated') and action not in ('delete','restore'):
            raise ValueError('Terminated rule')
        if action=='pause':
            if rule.get('paused') or effect not in ('none','pause','trash'):
                raise ValueError('Invalid pause')
            if day and (date.fromisoformat(day).isoformat()!=day or day<=today):
                raise ValueError('Select future date')
            rule.update(paused=True,resume_day=day,held_tasks={})
            for task in self.list_maintenance_tasks(ident):
                if (task.get('deleted_at') or task['status']!='todo' or
                        task.get('due_at','')<=when.strftime('%Y-%m-%dT%H:%M')):
                    continue
                if effect=='trash':
                    self.delete_task(task['id'],when.isoformat())
                elif effect=='pause':
                    self.transition(task['id'],'paused',when)
                    rule['held_tasks'][str(task['id'])]=task['status_revision']
        elif action=='resume':
            if not rule.get('paused'):
                raise ValueError('Already enabled')
            if rule['frequency']=='completion_based':
                if day:
                    if date.fromisoformat(day).isoformat()!=day:raise ValueError()
                    rule['next_due_date']=day
                if clock:
                    if datetime.strptime(clock,'%H:%M').strftime('%H:%M')!=clock:raise ValueError()
                    rule['due_time']=clock
                require_future(rule,when)
            if resume_tasks:self.release_held(rule,when)
            rule.update(paused=False,resume_day='',resume_error='')
            generate(self,[rule],when,automatic=True)
        elif action=='release' and not rule.get('paused'):
            self.release_held(rule,when)
        elif action=='skip':
            if rule.get('paused'):raise ValueError('Paused')
            item=next((row for row in occurrences(self,rule,when,True) if not row['expired']),None)
            if not item:raise ValueError('No future occurrence')
            if rule['frequency']=='completion_based':
                rule.setdefault('skipped_cycles',{})[str(rule.get('cycle',0))]=[item['due_at'][:10]]
            following(rule,when,effect,day+'T'+clock)
            rule.setdefault('skipped',{})[item['due_at'][:10]]='本人跳过本次'
        elif action=='terminate':
            rule.update(paused=True,terminated=True,resume_day='')
        elif action=='delete':
            rule.update(paused=True,deleted_at=when.isoformat(),resume_day='')
        elif action=='restore':
            rule.update(paused=True,deleted_at='',resume_day='')
        else:
            raise ValueError('Unknown rule action')
        rule.setdefault('actions',[]).append(dict(action=action,at=when.isoformat(),day=day,effect=effect))
        return rule

    def release_held(self,rule,when):
        for key,revision in rule.get('held_tasks',{}).items():
            task=self.get_task(int(key))
            if not task.get('deleted_at') and task['status']=='paused' and task.get('status_revision')==revision:
                self.transition(task['id'],'todo',when)
        rule['held_tasks']={}

    def wake_rules(self,now):
        today=local(now).date().isoformat()
        for rule in self.list_maintenance_rules():
            if not (rule.get('paused') and rule.get('resume_day') and rule['resume_day']<=today):
                continue
            if rule['frequency']=='completion_based':
                try:require_future(rule,now)
                except ValueError:
                    rule.update(resume_day='',resume_error='请重新指定未来的到期时刻。')
                    continue
            with automatic_context('system'):
                self.rule_action(rule['id'],'resume',now)
