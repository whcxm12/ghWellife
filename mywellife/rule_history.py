"""Occurrence identity survives postponement, trash, retry and detachment."""
from datetime import datetime
from .maintenance_schedule import generate,local,occurrences,project_block
from .task_audit import journal


def owned(tm,rule):
    return [t for t in tm.data['tasks'] if rule['id'] in (t.get('maintenance_rule_id'),t.get('original_rule_id'))]


def following(rule,now,choice,due):
    if rule['frequency']!='completion_based':return
    if choice=='pause':
        rule.update(paused=True,resume_day='')
    elif choice=='next':
        when=datetime.strptime(due,'%Y-%m-%dT%H:%M')
        if when.strftime('%Y-%m-%dT%H:%M')!=due or local(when)<=local(now):
            raise ValueError('Reselect future due date')
        rule.update(next_due_date=due[:10],due_time=due[11:])
    else:
        raise ValueError('Must choose next occurrence')
    rule['cycle']=rule.get('cycle',0)+1


class RuleHistory:
    def rule_history(self,ident,now):
        rule=self.get_maintenance_rule(ident)
        rows=[dict(id=t['id'],day=t.get('maintenance_due_date'),created=t.get('created_at'),
                   title=t['title'],status=t['status'],deleted=bool(t.get('deleted_at')),
                   detached=bool(t.get('original_rule_id'))) for t in owned(self,rule)]
        forecast=[r for r in occurrences(self,rule,now,True) if not r['expired']][:5]
        return dict(rows=rows,forecast=forecast,failures=rule.get('failures',{}))

    @journal('detach_occurrence')
    def detach_occurrence(self,ident,now,choice='',due=''):
        task=self.get_task(ident)
        if task.get('deleted_at') or not task.get('maintenance_rule_id'):raise ValueError()
        rule=self.get_maintenance_rule(task['maintenance_rule_id'])
        if rule.get('deleted_at') or rule.get('terminated'):raise ValueError()
        if task['status']!='done':
            following(rule,now,choice,due)
        task['original_rule_id']=task.pop('maintenance_rule_id')
        task['original_rule_title']=rule['title']
        rule.setdefault('actions',[]).append(dict(action='detach',at=now.isoformat(),day=task['maintenance_due_date']))
        return task

    @journal('retry_occurrence')
    def retry_occurrence(self,ident,day,now):
        rule=self.get_maintenance_rule(ident)
        if any(t.get('maintenance_due_date')==day and
               (rule['frequency']!='completion_based' or t.get('cycle',0)==rule.get('cycle',0))
               for t in owned(self,rule)):
            return rule
        if day in rule.get('skipped',{}):return rule
        if (day not in rule.get('failures',{}) or rule.get('paused') or
                rule.get('deleted_at') or rule.get('terminated') or project_block(self,rule)):
            raise ValueError('Unavailable occurrence')
        generate(self,[rule],now,only=day)
        if day in rule.get('failures',{}):raise ValueError('Still blocked')
        return rule
