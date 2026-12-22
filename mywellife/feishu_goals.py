"""Explicit goal/summary command service for the authenticated bridge dispatcher.

The caller owns authentication, durable previews, confirmation and idempotency.
No service method accepts arbitrary storage or model configuration fields.
"""
from copy import deepcopy
from datetime import date, datetime
from .ai import generate_goal_draft, generate_summary_draft
from .goal_pages import GOAL_FIELDS, draft_view

SCHEMAS = {
    'goals.query': (), 'summary.query': ('date',),
    'goals.create': ('period_type','period','title','completion_criterion','kind','target_value','monthly_goal_id'),
    'goals.progress': ('id','actual_value','achieved'), 'goals.link': ('id','task_id'),
    'goals.monthly-link': ('id','monthly_goal_id'),
    'goals.draft': ('period_type','period','guidance','include_notes','notes','include_attachments','attachment_text','model_id'),
    'goals.confirm': ('version',), 'goals.cancel': ('version',),
    'summary.save': ('date','content'), 'summary.draft': ('date','model_id'),
    'summary.cancel': ('date',), 'summary.settings': ('generation_time',), 'goals.undo': ('event_id',),
}

class GoalCommands:
    def __init__(self, task_management):
        self.tasks = task_management

    def validate(self, action, payload):
        if action not in SCHEMAS or not isinstance(payload, dict) or set(payload) != set(SCHEMAS[action]):
            raise ValueError('目标或总结动作及字段无效。')
        for key, value in payload.items():
            if key in ('id','task_id'):
                if type(value) is not int or value < 1: raise ValueError('标识无效。')
            elif key == 'monthly_goal_id' and action == 'goals.monthly-link':
                if value is not None and (type(value) is not int or value < 1): raise ValueError('月目标无效。')
            elif key in ('achieved','include_notes','include_attachments'):
                if type(value) is not bool: raise ValueError('选项无效。')
            elif not isinstance(value, str) or len(value) > 10000:
                raise ValueError('字段格式或长度无效。')
        if 'date' in payload and date.fromisoformat(payload['date']).isoformat() != payload['date']:
            raise ValueError('日期无效。')
        if action == 'summary.save' and len(payload['content']) > 2000:
            raise ValueError('总结最多 2000 字，请精简后保存。')

    def needs_confirmation(self, action, payload, now):
        self.validate(action, payload)
        if action in ('goals.create', 'goals.confirm', 'goals.draft', 'summary.draft'):
            return True
        if action == 'summary.save':
            return not self.tasks.has_summary(payload['date'])
        # A later summary can depend on goal progress, links and generation settings.
        if action in ('goals.progress', 'goals.link', 'goals.monthly-link', 'summary.settings'):
            return bool(self.tasks.list_summary_dates())
        return False

    def preview(self, action, payload, now):
        self.validate(action, payload)
        with self.tasks.lock:
            result = {'action': action, 'fields': deepcopy(payload)}
            if action in ('goals.confirm', 'goals.cancel'):
                result['draft'] = self._draft(payload['version'])
            if action in ('goals.progress','goals.link','goals.monthly-link','summary.settings'):
                result['affected_summaries'] = list(self.tasks.list_summary_dates())
                if result['affected_summaries']:
                    result['message'] = '已有总结可能引用原进度或安排；确认后保留原总结，可另行更正。'
            if action == 'goals.draft':
                result['replaces_draft'] = self.tasks.get_goal_draft() is not None
            return result

    def query(self, action, payload, now):
        self.validate(action, payload)
        tm = self.tasks
        with tm.lock:
            if action == 'goals.query':
                return {'goals': [{**{k: deepcopy(g.get(k)) for k in GOAL_FIELDS},
                                   'progress': tm.get_dashboard_goal_status(g)} for g in tm.list_goals()],
                        'tasks': [{k: t.get(k) for k in ('id','title','status')} for t in tm.list_tasks()],
                        'draft': draft_view(tm.get_goal_draft()),
                        'periods': tm.get_goal_period_context(now),
                        'audit_events': [e for e in tm.list_audit_events() if e['module'] == 'goals']}
            if action == 'summary.query':
                selected = payload['date']
                state = tm.get_summary_state(selected)
                return {'date': selected, 'content': tm.get_summary(selected),
                        'state': {k: state[k] for k in ('status','source','model_name') if k in state},
                        'generation_time': tm.get_daily_summary_generation_time(),
                        'before_generation': tm.is_before_daily_summary_generation(selected, now),
                        'audit_events': [e for e in tm.list_audit_events() if e['module'] == 'summaries']}
        raise ValueError('请使用查询动作。')

    def _draft(self, version):
        draft = draft_view(self.tasks.get_goal_draft())
        if not draft or draft['status'] != 'draft' or draft['version'] != version:
            raise ValueError('草稿已变更或已处理，请重新预览。')
        return draft

    def dispatch(self, action, payload, now):
        self.validate(action, payload)
        tm = self.tasks
        with tm.lock:
            if action in ('goals.query', 'summary.query'):
                return self.query(action, payload, now)
            if action == 'goals.create':
                return {'goal_id': tm.create_goal(**payload)['id']}
            if action == 'goals.progress':
                tm.save_goal_progress(payload['id'],payload['actual_value'],payload['achieved'],now.isoformat())
            elif action == 'goals.link':
                tm.add_task_to_goal(payload['id'], payload['task_id'])
            elif action == 'goals.monthly-link':
                tm.link_monthly_goal(payload['id'], payload['monthly_goal_id'])
            elif action == 'goals.draft':
                generate_goal_draft(tm, **payload)
                return {'draft': draft_view(tm.get_goal_draft())}
            elif action == 'goals.confirm':
                self._draft(payload['version'])
                return {'goal_id': tm.confirm_goal_draft(now.isoformat(),'feishu')['id']}
            elif action == 'goals.cancel':
                self._draft(payload['version'])
                tm.save_goal_draft(None)
                return {'cancelled': True}
            elif action == 'summary.save':
                tm.save_summary(payload['date'], payload['content'])
            elif action == 'summary.draft':
                content, model = generate_summary_draft(tm,payload['date'],payload['model_id'])
                tm.record_summary_draft(payload['date'])
                return {'content': content, 'model_name': model, 'status': 'draft',
                        'message': '草稿尚未保存；请预览并确认 summary.save。'}
            elif action == 'summary.cancel':
                tm.record_summary_draft(payload['date'], 'cancel_draft')
                return {'cancelled': True}
            elif action == 'summary.settings':
                tm.save_daily_summary_generation_time(payload['generation_time'])
            elif action == 'goals.undo':
                tm.undo_goal_edit(payload['event_id'])
            else:
                raise ValueError('动作无效。')
            return {'saved': True}
