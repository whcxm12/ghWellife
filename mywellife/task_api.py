"""Explicit browser projections: never serialize internal application configuration."""
from datetime import datetime, timedelta, timezone, date
from urllib.parse import parse_qs, urlsplit
from .task_management import StaleTaskError
from .audit import audit_context

BEIJING = timezone(timedelta(hours=8))

class TaskAPIHandlerMixin:
    def task_json(self, value, status=200, include_body=True):
        return self.send_json(value, status, include_body=include_body)

    def task_projection(self, task, now):
        tm = self.task_management
        result = {key: task.get(key, '') for key in (
            'id', 'title', 'status', 'source_idea_id', 'created_at', 'planned_date',
            'due_at', 'completed_at', 'value_basis', 'next_action', 'priority_override')}
        result['goal_ids'] = [goal['id'] for goal in tm.list_goals() if task['id'] in goal['task_ids']]
        result.update(description=task.get('description', ''), project_id=task.get('project_id'),
                      maintenance_rule_id=task.get('maintenance_rule_id'),
                      immediate_response=bool(task.get('immediate_response')),
                      version=tm.daily_plan_task_version(task['id']),
                      priority=tm.get_task_priority(task, now),
                      overdue=tm.is_task_overdue(task, now.replace(tzinfo=None)),
                      schedule_conflict=tm.has_schedule_conflict(task))
        undo = task.get('daily_plan_undo', {})
        result['can_undo'] = bool(not task.get('maintenance_rule_id') and task['status'] == 'done'
            and undo.get('date') == now.date().isoformat() and undo.get('version') == result['version'])
        if task.get('maintenance_rule_id'):
            rule = tm.get_maintenance_rule(task['maintenance_rule_id'])
            result['maintenance'] = {key: rule.get(key) for key in ('id','title','frequency','interval_days','next_due_date','paused')}
        return result

    def handle_task_api_get(self, path, include_body):
        audit = path == self.base_path + 'api/tasks/audit'
        if path != self.base_path + 'api/task-data' and not audit:
            return False
        if not self.is_signed_in():
            self.task_json({'error': 'unauthenticated'}, 401, include_body)
            return True
        tm = self.task_management
        now = (self.now or datetime.now(BEIJING)).astimezone(BEIJING)
        try:
            query = parse_qs(urlsplit(self.path).query, max_num_fields=4)
            with tm.lock, audit_context(platform='web'):
                if audit:
                    if set(query) != {'task_id'} or len(query['task_id']) != 1:
                        raise ValueError('Task identifier required')
                    task_id = int(query['task_id'][0])
                    tm.get_task(task_id)
                    self.task_json({'events': tm.list_audit_events(task_id)}, include_body=include_body)
                    return True
                tasks = tm.list_tasks()
                if 'task_id' in query:
                    task = tm.get_task(int(query['task_id'][0]))
                    if task.get('deleted_at'):
                        raise KeyError(task['id'])
                    tasks = [task]
                plan_date = query.get('date', [now.date().isoformat()])[0]
                if date.fromisoformat(plan_date).isoformat() != plan_date:
                    raise ValueError('Invalid date')
                plan = tm.get_daily_plan(plan_date, now=now)
                if plan_date != now.date().isoformat() and plan is not None:
                    # Historical membership also retains deleted task instances.
                    tasks = [tm.get_task(task_id) for task_id in plan['task_ids']]
                projections = [self.task_projection(task, now) for task in tasks]
                for task, projection in zip(tasks, projections):
                    projection['can_add'] = bool(plan and plan_date == now.date().isoformat()
                        and task['id'] in plan['candidate_task_ids'] and not task.get('deleted_at')
                        and tm.is_task_eligible_for_daily_plan(task, plan_date))
                selected = [tm.get_task(task_id) for task_id in plan['task_ids']] if plan else []
                completed_count = sum(task['status'] == 'done' for task in selected)
                progress = completed_count / len(selected) if selected else 0
                result = {
                    'date': now.date().isoformat(),
                    'plan_date': plan_date,
                    'settings': tm.get_daily_plan_settings(),
                    'tasks': projections,
                    'summary': {'completed_count': completed_count, 'task_count': len(selected),
                        'big_rock_count': sum(task['id'] in plan['big_rock_task_ids'] for task in selected),
                        'progress': progress, 'progress_percent': int(progress * 100 + 0.5)},
                    'projects': [dict(id=p['id'], title=p['title'], status=p['status'],
                                      completed_count=tm.get_project_task_counts(p['id'])[0],
                                      task_count=tm.get_project_task_counts(p['id'])[1]) for p in tm.list_projects()],
                    'plan': None if plan is None else {key: plan.get(key) for key in (
                        'task_ids','big_rock_task_ids','required_task_ids','candidate_task_ids',
                        'manually_removed_task_ids','limit','over_limit')},
                }
        except KeyError:
            self.task_json({'error': 'not_found'}, 404, include_body)
        except ValueError:
            self.task_json({'error': 'invalid_fields'}, 400, include_body)
        else:
            self.task_json(result, include_body=include_body)
        return True

    def handle_task_api_post(self, path):
        undo = path == self.base_path + 'api/tasks/undo'
        plan_action = path == self.base_path + 'api/plan/action'
        plan_settings = path == self.base_path + 'api/plan/settings'
        if path != self.base_path + 'api/tasks/edit' and not plan_action and not plan_settings and not undo:
            return False
        if not self.is_signed_in():
            self.task_json({'error': 'unauthenticated'}, 401)
            return True
        try:
            data = self.read_json(size_status=413, size_error='request_size', content_error='content_type', invalid_error='invalid_fields')
            if data is None:
                return True
            csrf = data.get('csrf_token')
            if not isinstance(csrf, str) or not self.has_valid_csrf({'csrf_token': csrf}):
                self.task_json({'error': 'csrf'}, 403)
                return True
            if undo:
                if set(data) != {'event_id', 'csrf_token'} or not isinstance(data['event_id'], str):
                    raise ValueError('Invalid undo fields')
                with audit_context(platform='web'):
                    self.task_management.undo_task_edit(data['event_id'])
                self.task_json({'saved': True})
                return True
            if plan_action or plan_settings:
                tm = self.task_management
                with tm.lock, audit_context(platform='web'):
                    now = (self.now or datetime.now(BEIJING)).astimezone(BEIJING)
                    if plan_settings:
                        if set(data) != {'daily_plan_limit','big_rock_limit','generation_time','csrf_token'} or any(not isinstance(data[k], str) for k in ('daily_plan_limit','big_rock_limit','generation_time')):
                            raise ValueError('Invalid settings')
                        tm.save_daily_plan_settings(data['daily_plan_limit'],data['big_rock_limit'],data['generation_time'])
                        self.task_json({'settings':tm.get_daily_plan_settings()})
                        return True
                    if set(data) != {'id','version','plan_date','action','confirmed','csrf_token'} or type(data['id']) is not int or data['id'] <= 0 or type(data['confirmed']) is not bool or data['action'] not in ('add','remove','complete','undo') or not isinstance(data['version'], str):
                        raise ValueError('Invalid action')
                    task = tm.get_task(data['id'])
                    if data['plan_date'] != now.date().isoformat() or data['version'] != tm.daily_plan_task_version(task['id']):
                        raise StaleTaskError('Stale action')
                    rule = tm.get_maintenance_rule(task['maintenance_rule_id']) if task.get('maintenance_rule_id') else None
                    if data['action'] == 'complete' and rule and rule['frequency'] == 'completion_based' and not data['confirmed']:
                        self.task_json({'confirmation':{'title':task['title'],'interval_days':rule['interval_days'],'completion_date':now.date().isoformat(),'next_due_date':(now.date()+timedelta(days=rule['interval_days'])).isoformat()}})
                        return True
                    try:
                        tm.act_on_daily_plan_task(data['plan_date'], task['id'], data['action'],data['version'],now)
                    except ValueError as error:
                        raise StaleTaskError(str(error)) from error
                    self.task_json({'saved':True})
                    return True
            required = {'id','version','title','description','project_id','planned_date','due_at'}
            if set(data) != required | {'csrf_token'} or type(data['id']) is not int or data['id'] <= 0:
                raise ValueError('Invalid fields')
            tm = self.task_management
            with tm.lock, audit_context(platform='web'):
                task = tm.edit_task(**{('task_id' if key == 'id' else key): data[key] for key in required})
                result = self.task_projection(task, (self.now or datetime.now(BEIJING)).astimezone(BEIJING))
            self.task_json({'task': result})
        except StaleTaskError:
            self.task_json({'error': 'undo_conflict' if undo else 'stale_version', 'message': 'Task changed; refresh before editing.'}, 409)
        except KeyError:
            self.task_json({'error': 'not_found'}, 404)
        except (ValueError, TypeError, UnicodeError, OverflowError, RecursionError):
            self.task_json({'error': 'invalid_fields'}, 400)
        return True

