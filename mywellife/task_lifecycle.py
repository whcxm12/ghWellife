"""Task actions shared by the task list, detail and scheduled wake-up."""
from datetime import date, datetime, timedelta
from .task_audit import journal, automatic_context
from .maintenance_schedule import local


def completed_at(now, actual):
    if not actual:
        return local(now)
    when=local(datetime.strptime(actual,'%Y-%m-%dT%H:%M'))
    if when>local(now):
        raise ValueError('Completion in future')
    return when


class TaskLifecycle:
    @journal('task_transition')
    def transition(self, task_id, status, now, *, confirmed=False, resume_date='', actual='',
                   note='', following='', create_next=False, extra_minutes=None,rejoin=False):
        self.settle_goals(local(now))
        task=self.get_task(task_id)
        if task.get('deleted_at') or (task['status']=='cancelled' and not confirmed):
            raise ValueError('Confirm recovery')
        if task['status']=='cancelled' and status!='todo':
            raise ValueError('Restore to todo first')
        when=local(now)
        if status in ('waiting','paused') and resume_date:
            if date.fromisoformat(resume_date)<=when.date():
                raise ValueError('Resume date must be in future')
        elif resume_date:
            raise ValueError('Unexpected resume date')
        if status=='done':
            if task['status']=='done':
                raise ValueError('Already completed')
            when=completed_at(now,actual)
            if task.get('maintenance_rule_id'):
                rule=self.get_maintenance_rule(task['maintenance_rule_id'])
                if rule['frequency']=='completion_based' and not confirmed:
                    raise ValueError('Confirm next occurrence')
        elif actual or note or following or create_next or extra_minutes is not None:
            raise ValueError('Unexpected completion fields')
        self.set_task_status(task_id,status,when.isoformat(),persist=False)
        if status=='done' and when.date()<local(now).date():
            task['status_history'][-1]['backfilled']=True
        if rejoin:
            if status not in ('todo','in_progress'):raise ValueError()
            self.day_action(task_id,now,'join','keep')
        task['resume_date']=resume_date
        if status=='done':
            if extra_minutes is not None:
                self.log_effort(task_id,when.date().isoformat(),extra_minutes,note,now)
            task['completion_note']=note
            if following:
                task['next_action']=following
            record=dict(completed_at=when.isoformat(),note=note,following=following)
            if create_next:
                child=self.create_task(following,project_id=task.get('project_id'),created_at=local(now).isoformat())
                child['previous_task_id']=task_id
                record['next_task_id']=child['id']
            task.setdefault('completions',[]).append(record)
        return task

    @journal('postpone')
    def postpone(self, task_id, now, choice, custom='', move_due=False):
        task=self.get_task(task_id)
        if task.get('deleted_at') or task['status'] in ('cancelled','done'):
            raise ValueError('Only postpone active tasks')
        today=local(now).date()
        offsets={'tomorrow':1,'monday':7-today.weekday(),'week':7}
        if choice=='custom':
            day=date.fromisoformat(custom[:10])
            if len(custom)>10:
                datetime.strptime(custom,'%Y-%m-%dT%H:%M')
        elif choice in offsets:
            day=today+timedelta(days=offsets[choice])
        else:
            raise ValueError('Unknown date option')
        if day<=today:
            raise ValueError('Select a future date')
        old_due=task.get('due_at','')
        planned=day.isoformat()
        clock=custom[10:] if choice=='custom' and len(custom)>10 else old_due[10:] or 'T18:00'
        due=planned+clock if move_due else old_due
        task.setdefault('postponements',[]).append(dict(
            at=local(now).isoformat(),old_plan=task.get('planned_date',''),old_due=old_due,
            planned_date=planned,due_at=due))
        task.setdefault('postponed_days',[]).append(today.isoformat())
        task.update(planned_date=planned,due_at=due)
        return task

    def resume_scheduled(self,now):
        with self.lock, automatic_context('system'):
            for task in self.list_tasks():
                if (task['status'] in ('waiting','paused') and task.get('resume_date')
                        and task['resume_date']<=local(now).date().isoformat()):
                    self.transition(task['id'],'todo',now)
