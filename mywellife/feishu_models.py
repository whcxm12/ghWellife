"""Allowlisted ordinary model and minimal acceptance commands."""
from functools import partial
from .ai import invoke_module_model

SCHEMAS = {'models.query': (), 'models.credentials': (), 'models.undo': ('event_id',),
           'models.edit': ('id','name','base_url','model','sort_order','auto_summary_allowed'),
           'acceptance.query': (), 'acceptance.run': ('model_id',)}


class ModelCommands:
    def __init__(self, task_management, acceptance):
        self.tasks = task_management
        self.acceptance = acceptance

    def validate(self, action, payload):
        if action not in SCHEMAS or not isinstance(payload, dict) or set(payload) != set(SCHEMAS[action]):
            raise ValueError('模型动作及字段无效；密钥请在网页填写。')
        for key, value in payload.items():
            if key in ('id','model_id','sort_order'):
                if type(value) is not int or value < 1: raise ValueError('标识或顺序无效。')
            elif key == 'auto_summary_allowed':
                if type(value) is not bool: raise ValueError('许可无效。')
            elif not isinstance(value, str) or not value.strip() or len(value) > 4096:
                raise ValueError('字段格式无效。')

    def needs_confirmation(self, action, payload, now):
        self.validate(action, payload)
        return action == 'acceptance.run'

    def preview(self, action, payload, now):
        self.validate(action, payload)
        if action == 'acceptance.run':
            selected = next((m for m in self.tasks.list_public_ai_models() if m['id'] == payload['model_id']), None)
            if selected is None: raise KeyError(payload['model_id'])
            return {'action':action, 'model':selected, 'data_scope':{'purpose':'module_integration_check', 'check':'login_navigation_dashboard_ai'}}
        return {'action':action, 'fields':dict(payload)}

    def query(self, action, payload, now):
        self.validate(action, payload)
        if action == 'models.query':
            return {'models':self.tasks.list_public_ai_models(), 'web_path':'settings/ai/',
                    'audit_events':[e for e in self.tasks.list_audit_events() if e['module'] == 'models']}
        if action == 'acceptance.query':
            return {'checks':list(self.acceptance.list_successful_checks()), 'audit_events':self.acceptance.list_audit_events()}
        if action == 'models.credentials':
            return {'web_path':'settings/ai/', 'message':'新增、填写及更换 API 密钥请在 MyWellife 网页模型设置完成。'}
        raise ValueError('请使用查询动作。')

    def dispatch(self, action, payload, now, operation_id=None):
        self.validate(action, payload)
        if action in ('models.query','models.credentials','acceptance.query'):
            return self.query(action, payload, now)
        if action == 'models.edit':
            tm = self.tasks
            return {'model':tm.update_ai_model_public(payload['id'], payload['name'], payload['base_url'],
                        payload['model'], payload['auto_summary_allowed'], payload['sort_order'])}
        if action == 'models.undo':
            self.tasks.undo_ai_model_edit(payload['event_id'])
            return {'saved':True}
        if action == 'acceptance.run':
            return {'check':self.acceptance.run_ai_check(partial(invoke_module_model, self.tasks),
                    payload['model_id'], now.isoformat(), operation_id=operation_id)}
        raise ValueError('动作无效。')
