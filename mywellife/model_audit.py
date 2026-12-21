"""Model ordinary-field history. Recovery never contains credentials."""
from copy import deepcopy
from functools import wraps
from inspect import signature
from .audit import make_event

MODEL_FIELDS = ('id', 'name', 'base_url', 'model', 'sort_order', 'auto_summary_allowed')


class ModelUndoConflict(ValueError):
    """A later configuration revision prevents restoring this snapshot."""


def ordinary_models(tm):
    return [{key: item[key] for key in MODEL_FIELDS} for item in tm.list_public_ai_models()]


def audited_model(create=False):
    def decorate(method):
        @wraps(method)
        def write(tm, *args, **kwargs):
            with tm.lock:
                before = deepcopy(tm.data)
                previous = ordinary_models(tm)
                supplied = signature(method).bind(tm, *args, **kwargs).arguments
                # Only the presence of a replacement is recorded, never its value.
                credential_event = bool(supplied.get('api_key', '').strip())
                tm._model_transaction_depth = 1
                try:
                    result = method(tm, *args, **kwargs)
                    current = ordinary_models(tm)
                    if create:
                        changed = list(MODEL_FIELDS)
                    else:
                        original = {item['id']: item for item in previous}
                        changed = sorted({key for item in current for key in MODEL_FIELDS
                                          if original[item['id']][key] != item[key]})
                    if credential_event: changed.append('credential_configured' if create else 'credential_replaced')
                    if changed:
                        tm.data['model_edit_revision'] = tm.data.get('model_edit_revision', 0) + 1
                        event = make_event('models', 'model', result['id'], 'create' if create else 'edit', changed)
                        tm.data['audit_events'].append(event)
                        if not create and previous != current:
                            tm.data.setdefault('model_edit_recovery', {})[event['id']] = {
                                'before': previous, 'after': current,
                                'revision': tm.data['model_edit_revision'], 'used': False}
                    tm._model_transaction_depth = 0
                    tm.save()
                    return result
                except BaseException:
                    tm.data = before
                    raise
                finally:
                    tm._model_transaction_depth = 0
        return write
    return decorate


def undo_model_edit(tm, event_id):
    with tm.lock:
        recovery = tm.data.get('model_edit_recovery', {}).get(event_id)
        event = next((e for e in tm.list_audit_events() if e['id'] == event_id and e['module'] == 'models'), None)
        if not recovery or not event: raise KeyError(event_id)
        if (recovery['used'] or recovery['revision'] != tm.data.get('model_edit_revision', 0)
                or recovery['after'] != ordinary_models(tm)):
            raise ModelUndoConflict('后续模型配置已变更，请刷新后检查。')
        before = deepcopy(tm.data)
        try:
            for previous in recovery['before']:
                configuration = tm.get_ai_model(previous['id'])
                for key in MODEL_FIELDS:
                    configuration[key] = previous[key]
            recovery['used'] = True
            tm.data['model_edit_revision'] += 1
            tm.data['audit_events'].append(make_event('models', 'model', event['object_id'], 'undo',
                                                      [k for k in event['changed_fields'] if k in MODEL_FIELDS], undo_of=event_id))
            tm.save()
        except BaseException:
            tm.data = before
            raise
