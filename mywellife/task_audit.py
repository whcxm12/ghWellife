"""Value-free task-domain journal around explicit public business boundaries."""
from copy import deepcopy
from functools import wraps
from contextlib import nullcontext
from contextvars import ContextVar
from .audit import audit_context, make_event

COLLECTIONS = {'task_filters': 'task_filter', 'task_tags': 'task_tag', 'ideas': 'idea', 'tasks': 'task', 'projects': 'project',
               'maintenance_rules': 'maintenance_rule', 'daily_plans': 'daily_plan'}
SETTINGS = ('daily_capacity','default_filter', 'urgency_threshold_hours', 'daily_plan_limit', 'big_rock_limit', 'daily_plan_generation_time')
_trigger = ContextVar('task_automatic_trigger', default=None)


class automatic_context:
    def __init__(self, trigger): self.trigger = trigger
    def __enter__(self):
        self.token = _trigger.set(self.trigger)
        self.context = audit_context(actor='scheduler', platform='system')
        return self.context.__enter__()
    def __exit__(self, *args):
        try: return self.context.__exit__(*args)
        finally: _trigger.reset(self.token)


def snapshot(tm):
    result = {}
    for collection, kind in COLLECTIONS.items():
        values = tm.data[collection]
        items = values.items() if isinstance(values, dict) else ((item['id'], item) for item in values)
        for ident, item in items:
            result[(kind, ident)] = {k: deepcopy(v) for k, v in item.items() if k not in ('revision', 'daily_plan_undo')}
    result[('settings', 'task-settings')] = {k: tm.data.get(k) for k in SETTINGS}
    return result


def journal(operation, automatic=False):
    def decorate(method):
        @wraps(method)
        def call(tm, *args, **kwargs):
            trigger = _trigger.get() or make_event('tasks', 'context', '', '', [])['platform']
            context = automatic_context(trigger) if automatic else nullcontext()
            with tm.business_transaction(), context:
                before = snapshot(tm)
                prior = len(tm.data['audit_events'])
                result = method(tm, *args, **kwargs)
                after = snapshot(tm)
                for kind, ident in before.keys()-after.keys():
                    if kind=='task_filter':
                        tm.data['audit_events'].append(make_event('tasks',kind,ident,operation,['deleted']))
                for (kind, ident), item in after.items():
                    old = before.get((kind, ident), {})
                    changed = [key for key in item.keys() | old.keys() if item.get(key) != old.get(key)]
                    if not changed: continue
                    existing = [e for e in tm.data['audit_events'][prior:]
                                if e['module'] == 'tasks' and e['object_type'] == kind and e['object_id'] == ident]
                    covered = {key for event in existing for key in event['changed_fields']}
                    remaining = set(changed) - covered
                    if not remaining: continue
                    event = make_event('tasks', kind, ident, operation, remaining)
                    if automatic: event['trigger_platform'] = trigger
                    tm.data['audit_events'].append(event)
                return result
        return call
    return decorate
