"""Copy template fields per occurrence. Synchronization preserves individual edits."""
from copy import deepcopy
from datetime import date,timedelta
import hashlib
import json

from .effort import validate_minutes

DEFAULTS=dict(title='',description='',weight=1,estimate_minutes=None,value_basis='',
              priority_override='',project_id=None,tag_ids=[],plan_lead=0)


def validate(tm,raw,rule):
    if type(raw)is not dict or raw.keys()-DEFAULTS.keys():
        raise ValueError('Invalid template')
    fields={**DEFAULTS,**raw}
    days=fields['plan_lead']
    if type(days)is not int or not 0<=days<=rule['lead_days']:
        raise ValueError('Plan too early')
    if fields['estimate_minutes'] is not None:
        validate_minutes(fields['estimate_minutes'])
    if fields['priority_override'] not in ('','important_urgent','important_not_urgent','not_important_urgent','not_important_not_urgent'):
        raise ValueError('Invalid priority')
    if type(fields['title'])is not str:
        raise ValueError()
    fields['title']=fields['title'].strip()
    tm._task_fields(fields['title'] or rule['title'],fields['description'],fields['project_id'],'','',
                    weight=fields['weight'],value_basis=fields['value_basis'])
    fields['tag_ids']=tm.validate_tags(fields['tag_ids'])
    return fields


def instance(rule,day):
    fields=deepcopy(rule.get('template',DEFAULTS))
    fields['title']=fields['title'] or rule['title']
    fields['planned_date']=(date.fromisoformat(day)-timedelta(days=fields.pop('plan_lead'))).isoformat()
    fields['due_at']=day+'T'+rule.get('due_time','18:00')
    return fields


def synchronization(tm,rule,apply=False,version=''):
    changes=[]
    writes=[]
    versions=[]
    for task in tm.list_maintenance_tasks(rule['id']):
        day=task.get('maintenance_due_date')
        if not day or task.get('deleted_at') or task['status'] in ('cancelled','done'):
            continue
        intended=instance(rule,day)
        previous=task.get('template_snapshot',{})
        protected=[k for k in intended if k not in previous or task.get(k)!=previous[k]]
        update={k:v for k,v in intended.items() if k not in protected and task.get(k)!=v}
        versions.append(tm.daily_plan_task_version(task['id']))
        changes.append(dict(id=task['id'],title=task['title'],protected=protected,updated=list(update)))
        writes.append((task,update,intended,protected))
    digest=hashlib.sha256(json.dumps([rule,versions],sort_keys=True).encode()).hexdigest()
    if apply:
        if not version or version!=digest:
            raise ValueError('Stale schedule')
        for task,update,intended,protected in writes:
            task.update(update)
            task['template_snapshot']=deepcopy({k:v for k,v in intended.items() if k not in protected})
    return dict(sync_version=digest,changes=changes)
