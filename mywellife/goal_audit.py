"""Atomic goal/summary writes and private, allowlisted ordinary-edit recovery."""
from copy import deepcopy
from functools import wraps
import hashlib
import json
from .audit import make_event
from .owner_changes import capture

GOAL_RECOVERY_FIELDS = ('id','period_type','period','title','completion_criterion','kind','target_value','actual_value','indicator','achieved','monthly_goal_id','parent_goal_id','task_ids','scope','project_ids','progress_updated_at')
STATE_RECOVERY_FIELDS = ('status','source','model_name')

def recovery_value(key, value):
    if key == 'goals':
        return [{k: deepcopy(g[k]) for k in GOAL_RECOVERY_FIELDS if k in g} for g in value]
    if key == 'summary_states':
        return {day: {k: state[k] for k in STATE_RECOVERY_FIELDS if k in state} for day, state in value.items()}
    return deepcopy(value)

FIELDS = ('goals', 'goal_draft', 'summaries', 'summary_states', 'daily_summary_generation_time')

def dependency_version(tm):
    fields = FIELDS + ('tasks', 'projects', 'maintenance_rules', 'daily_plans')
    return hashlib.sha256(json.dumps({k: tm.data.get(k) for k in fields}, sort_keys=True).encode()).hexdigest()

def audited(operation, object_type, recover=False):
    def decorate(method):
        @wraps(method)
        def write(tm, *args, **kwargs):
            with tm.lock:
                if getattr(tm, '_goal_transaction_depth', 0):
                    return method(tm, *args, **kwargs)
                before = deepcopy(tm.data)
                revisions = deepcopy(tm._revision_snapshots)
                tm._goal_transaction_depth = 1
                try:
                    result = method(tm, *args, **kwargs)
                    changed = [k for k in FIELDS if before.get(k) != tm.data.get(k)]
                    if changed:
                        tm.data['goal_edit_revision'] = tm.data.get('goal_edit_revision', 0) + 1
                        object_id = (result.get('id') if isinstance(result, dict) else None)
                        if object_id is None:
                            object_id = args[0] if args and object_type in ('goal', 'summary') else object_type
                        actual_operation = operation
                        can_recover = recover
                        if operation == 'edit' and object_type == 'summary' and args and args[0] not in before.get('summaries', {}):
                            actual_operation = 'create'
                            can_recover = False
                        if operation == 'draft':
                            actual_operation = 'cancel' if tm.data.get('goal_draft') is None else ('replace_draft' if before.get('goal_draft') else 'draft')
                        event = make_event('goals' if object_type in ('goal', 'goal_draft') else 'summaries',
                                           object_type, object_id, actual_operation, changed)
                        tm.data['audit_events'].append(event)
                        if can_recover:
                            tm.data.setdefault('goal_edit_recovery', {})[event['id']] = {
                                'before': {k: recovery_value(k, before.get(k)) for k in changed},
                                'version': dependency_version(tm),
                                'revision': tm.data['goal_edit_revision'], 'used': False}
                    tm._goal_transaction_depth = 0
                    if not tm._business_transaction_depth:capture(tm,before)
                    tm.save()
                    return result
                except BaseException:
                    tm.data = before
                    tm._revision_snapshots = revisions
                    raise
                finally:
                    tm._goal_transaction_depth = 0
        return write
    return decorate

def undo_goal_edit(tm, event_id):
    with tm.lock:
        event = next((e for e in tm.list_audit_events() if e['id'] == event_id), None)
        recovery = tm.data.get('goal_edit_recovery', {}).get(event_id)
        if not event or not recovery:
            raise KeyError(event_id)
        if (recovery['used'] or recovery['revision'] != tm.data.get('goal_edit_revision', 0)
                or recovery['version'] != dependency_version(tm)):
            raise ValueError('后续目标、任务、计划或总结已变更，请查看受影响记录并确认更正方式。')
        before = deepcopy(tm.data)
        try:
            for key, value in recovery['before'].items():
                if key == 'goals':
                    for previous in value:
                        goal = tm.get_goal(previous['id'])
                        for field in GOAL_RECOVERY_FIELDS:
                            goal.pop(field, None)
                        goal.update(deepcopy(previous))
                else:
                    tm.data[key] = deepcopy(value)
            recovery['used'] = True
            tm.data['goal_edit_revision'] += 1
            tm.data['audit_events'].append(make_event(event['module'], event['object_type'], event['object_id'],
                                                     'undo', event['changed_fields'], undo_of=event_id))
            tm.save()
        except BaseException:
            tm.data = before
            raise
