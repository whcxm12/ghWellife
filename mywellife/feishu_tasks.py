"""Explicit task, project and plan commands over the original JSON domain."""
from datetime import date, timedelta
from .task_management import StaleTaskError


class FeishuTasks:
    schemas = {
        'task-create': ('title','description','project_id','planned_date','due_at','tag_ids'),
        'task-edit': ('id','version','title','description','project_id','planned_date','due_at','tag_ids'),
        'project-create': ('title','purpose','expected_outcome'),
        'project-edit': ('id','tree','title','purpose','expected_outcome'),
        'idea-edit': ('id','text','revision'),
        'postpone': ('id','version','choice','custom','move_due'),
        'rule-hold': ('id','day'), 'rule-resume': ('id','day'),
        'web.query': ('kind','id'),
        'idea': ('text',), 'idea-task': ('id',),
        'idea-project': ('id', 'title', 'purpose', 'expected_outcome'),
        'project-task': ('id', 'title'), 'project-complete': ('id', 'confirmed'),
        'project-reopen': ('id',), 'status': ('id', 'version', 'status', 'confirmed'),
        'priority-inputs': ('id', 'version', 'value_basis', 'immediate_response'),
        'priority-override': ('id', 'version', 'priority_override'),
        'next-action': ('id', 'version', 'next_action'), 'delete': ('id', 'version'),
        'restore': ('id', 'version'), 'urgency': ('hours',),
        'monthly-rule': ('title', 'day_of_month', 'lead_days'),
        'completion-rule': ('title', 'first_due_date', 'interval_days', 'lead_days'),
        'rule-edit': ('id', 'title', 'day_of_month', 'lead_days', 'first_due_date', 'interval_days'),
        'rule-pause': ('id',), 'rule-next': ('id', 'next_due_date'),
        'edit': ('id', 'version', 'title', 'description', 'project_id', 'planned_date', 'due_at'),
        'plan': ('id', 'version', 'plan_date', 'action', 'confirmed'),
        'settings': ('daily_plan_limit', 'big_rock_limit', 'generation_time'),
        'undo': ('event_id',),
        'workspace.query': (), 'statistics.query': (), 'plan.query': ('date',),
        'audit.query': ('id',),
    }
    creations = {'idea', 'idea-task', 'idea-project', 'project-task', 'monthly-rule', 'completion-rule'}

    def __init__(self, tm, business_modules=None):
        self.tm = tm
        self.business_modules = (tm,) if business_modules is None else business_modules

    def validate(self, action, payload):
        fields = self.schemas.get(action)
        if action == 'audit.query' and payload == {}:
            return
        if fields is None or not isinstance(payload, dict) or set(payload) != set(fields):
            raise ValueError('Invalid command fields')
        for key, value in payload.items():
            if key == 'id':
                if type(value) is not int or value <= 0: raise ValueError('Invalid identifier')
            elif key == 'project_id':
                if value is not None and (type(value) is not int or value <= 0): raise ValueError('Invalid project')
            elif key=='tag_ids':
                if type(value)is not list or any(type(i)is not int or i<1 for i in value):raise ValueError()
            elif key in ('confirmed', 'immediate_response','move_due'):
                if type(value) is not bool: raise ValueError('Invalid confirmation')
            elif not isinstance(value, str) or len(value) > 10000 or any(ord(c) < 32 and c not in '\n\t\r' for c in value):
                raise ValueError('Invalid text')

    def task(self, task, now):
        tm = self.tm
        fields = ('id', 'title', 'description', 'status', 'source_idea_id', 'project_id',
                  'planned_date', 'due_at', 'completed_at', 'created_at', 'maintenance_rule_id',
                  'value_basis', 'immediate_response', 'priority_override', 'next_action', 'deleted_at','tag_ids','resume_date','estimate_minutes')
        result = {key: task.get(key) for key in fields}
        result.update(version=tm.daily_plan_task_version(task['id']), priority=tm.get_task_priority(task, now),
                      overdue=tm.is_task_overdue(task, now.replace(tzinfo=None)), conflict=tm.has_schedule_conflict(task))
        return result

    def query(self, action, payload, now):
        self.validate(action, payload)
        tm = self.tm
        if action=='web.query':
            i=payload['id']
            if payload['kind']=='project':
                tm.get_project(i)
                path=f'/projects/{i}/'
            elif payload['kind'] in ('task','bulk-delete'):
                tm.get_task(i)
                path=f'/tasks/{i}/'
            else:raise ValueError()
            return dict(path=path,message='登录网页后核对范围并操作')
        if action == 'audit.query': return {'events': tm.list_audit_events(payload.get('id'))}
        if action == 'statistics.query':
            from .dashboard_pages import dashboard_sections
            return {'sections': dashboard_sections(self.business_modules,tm,now)}
        if action == 'plan.query':
            plan_date = payload['date']
            if date.fromisoformat(plan_date).isoformat() != plan_date: raise ValueError('Invalid date')
            plan = tm.get_daily_plan(plan_date, now=now)
            fields = ('date', 'task_ids', 'big_rock_task_ids', 'required_task_ids', 'candidate_task_ids',
                      'manually_removed_task_ids', 'limit', 'over_limit')
            return {'plan': None if plan is None else {k: plan.get(k) for k in fields},
                    'tasks': [] if plan is None else [self.task(tm.get_task(i), now) for i in plan['task_ids']],
                    'settings': tm.get_daily_plan_settings()}
        if action != 'workspace.query': raise ValueError('Query required')
        tm.get_daily_plan(now.date().isoformat(), now=now)
        project_fields = ('id', 'title', 'purpose', 'expected_outcome', 'source_idea_id', 'status', 'completed_at')
        rule_fields = ('id', 'title', 'frequency', 'day_of_month', 'lead_days', 'first_due_date', 'interval_days', 'next_due_date', 'paused','resume_day','terminated','due_time','weekdays','month_days')
        return {'tree':tm.project_tree_version(),'tags':tm.list_tags(),
                'ideas': [tm.idea_view(i) for i in tm.list_ideas()],
                'tasks': [self.task(t, now) for t in tm.list_tasks()],
                'deleted': [self.task(t, now) for t in tm.list_deleted_tasks()],
                'projects': [{k: p.get(k) for k in project_fields} for p in tm.list_projects()],
                'rules': [{k: r.get(k) for k in rule_fields} for r in tm.list_maintenance_rules()],
                'due_ids': [t['id'] for t in tm.list_due_tasks(now.replace(tzinfo=None))],
                'overdue_ids': [t['id'] for t in tm.list_due_tasks(now.replace(tzinfo=None), overdue_only=True)],
                'conflict_ids': [t['id'] for t in tm.list_schedule_conflicts()],
                'urgency_threshold_hours': tm.get_urgency_threshold(), 'settings': tm.get_daily_plan_settings()}

    def needs_confirmation(self, action, payload, now):
        return not action.endswith('.query')

    def preview(self, action, payload, now):
        result = {'action': action, 'fields': dict(payload)}
        rule_id = payload.get('id') if action.startswith('rule-') else None
        if action in ('status', 'delete', 'restore', 'edit', 'plan','task-edit','postpone'):
            rule_id = self.tm.get_task(payload['id']).get('maintenance_rule_id')
        if action == 'undo':
            event = next((e for e in self.tm.list_audit_events() if e['id'] == payload['event_id']
                          and e['module'] == 'tasks' and e['object_type'] == 'task' and e['operation'] == 'edit'), None)
            if event is None: raise KeyError(payload['event_id'])
            rule_id = self.tm.get_task(event['object_id']).get('maintenance_rule_id')
        if rule_id:
            rule = self.tm.get_maintenance_rule(rule_id)
            result['affected'] = [{'id': t['id'], 'title': t['title'], 'status': t['status'],
                                   'due_at': t.get('due_at'), 'completed_at': t.get('completed_at')}
                                  for t in self.tm.list_maintenance_tasks(rule_id)]
            result['rule'] = {k: rule.get(k) for k in ('id', 'title', 'frequency', 'next_due_date', 'interval_days', 'paused')}
            result['completion_date'] = now.date().isoformat()
            if rule.get('frequency') == 'completion_based':
                result['next_due_date'] = (now.date() + timedelta(days=rule['interval_days'])).isoformat()
        return result

    def dispatch(self, action, p, now):
        self.validate(action, p)
        tm = self.tm
        tm.settle_goals(now)
        if 'version' in p:
            task = tm.get_task(p['id'])
            if bool(task.get('deleted_at')) != (action == 'restore') or p['version'] != tm.daily_plan_task_version(p['id']):
                raise StaleTaskError('Stale task')
        result = None
        if action=='task-create':result=tm.create_task(**p,created_at=now.isoformat())
        elif action=='task-edit':result=tm.edit_task(p['id'],**{k:v for k,v in p.items() if k!='id'})
        elif action=='project-create':result=tm.create_project(**p)
        elif action=='project-edit':
            if tm.get_project(p['id']).get('deleted_at'):raise ValueError()
            result=tm.edit_project(p['id'],p['tree'],p['title'],purpose=p['purpose'],expected_outcome=p['expected_outcome'])
        elif action=='idea-edit':
            if tm.idea_view(tm.live_idea(p['id']))['revision']!=p['revision']:raise StaleTaskError()
            result=tm.change_idea(p['id'],'edit',now,text=p['text'])
        elif action=='postpone':result=tm.postpone(p['id'],now,p['choice'],p['custom'],p['move_due'])
        elif action in ('rule-hold','rule-resume'):
            result=tm.rule_action(p['id'],'pause' if action=='rule-hold' else 'resume',now,p['day'])
        elif action == 'idea': result = tm.create_idea(p['text'],now.isoformat())
        elif action == 'idea-task': result = tm.create_task_from_idea(p['id'], now.isoformat())
        elif action == 'idea-project': result = tm.create_project_from_idea(p['id'], p['title'], p['purpose'], p['expected_outcome'])
        elif action == 'project-task': result = tm.create_project_task(p['id'], p['title'], now.isoformat())
        elif action == 'project-complete': result = tm.complete_project(p['id'], p['confirmed'], now.isoformat())
        elif action == 'project-reopen': result = tm.reopen_project(p['id'])
        elif action == 'status': result = tm.transition(p['id'],p['status'],now,confirmed=True)
        elif action == 'priority-inputs': result = tm.save_task_priority_inputs(p['id'], p['value_basis'], p['immediate_response'])
        elif action == 'priority-override': result = tm.save_task_priority_override(p['id'], p['priority_override'])
        elif action == 'next-action': result = tm.save_task_next_action(p['id'], p['next_action'])
        elif action == 'delete': result = tm.delete_task(p['id'], now.isoformat())
        elif action == 'restore': result = tm.restore_task(p['id'])
        elif action == 'urgency': tm.set_urgency_threshold(p['hours'])
        elif action == 'monthly-rule': result = tm.create_maintenance_rule(p['title'], p['day_of_month'], p['lead_days'])
        elif action == 'completion-rule': result = tm.create_completion_maintenance_rule(p['title'], p['first_due_date'], p['interval_days'], p['lead_days'])
        elif action == 'rule-edit': result = tm.update_maintenance_rule(p['id'], **{k: p[k] for k in ('title', 'day_of_month', 'lead_days', 'first_due_date', 'interval_days')})
        elif action == 'rule-pause': result = tm.rule_action(p['id'],'pause',now)
        elif action == 'rule-next': result = tm.set_completion_maintenance_next_due_date(p['id'], p['next_due_date'],now)
        elif action == 'edit': result = tm.edit_task(p['id'], p['version'], p['title'], p['description'], p['project_id'], p['planned_date'], p['due_at'])
        elif action == 'plan':
            if p['plan_date'] != now.date().isoformat() or p['action'] not in ('add', 'remove', 'complete', 'undo'): raise ValueError('Invalid plan action')
            tm.act_on_daily_plan_task(p['plan_date'], p['id'], p['action'], p['version'], now)
        elif action == 'settings': tm.save_daily_plan_settings(p['daily_plan_limit'], p['big_rock_limit'], p['generation_time'])
        elif action == 'undo': tm.undo_task_edit(p['event_id'])
        else: raise ValueError('Unsupported task command')
        return {'saved': True, 'id': result.get('id') if isinstance(result, dict) else None}
