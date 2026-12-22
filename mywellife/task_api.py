"""Explicit browser projections: never serialize internal application configuration."""
from .goal_cycle import editable
from .day_targets import DayConfirmation
from datetime import datetime, date, timedelta
from urllib.parse import parse_qs, urlsplit
from .task_management import StaleTaskError
from .audit import audit_context
from .project_state import ReopenRequired, approval

from .plan_history import BEIJING

class TaskAPIHandlerMixin:
    def task_json(self, value, status=200, include_body=True):
        return self.send_json(value, status, include_body=include_body)

    def task_projection(self, task, now):
        tm = self.task_management
        result = {key: task.get(key, '') for key in (
            'id', 'title', 'status', 'source_idea_id', 'created_at', 'planned_date',
            'converted_project','prior_completion','due_at', 'completed_at', 'value_basis', 'next_action', 'priority_override')}
        day=now.date().isoformat()
        plan=tm.data['daily_plans'].get(day,{})
        result.update(day_target=task['id'] in tm.day_targets(day),
                      removed_today=task['id'] in plan.get('manually_removed_task_ids',[]),
                      in_plan=task['id'] in plan.get('task_ids',[]),today=day)
        result['original_rule_id']=task.get('original_rule_id')
        result['original_rule_title']=task.get('original_rule_title')
        result['maintenance_due_date']=task.get('maintenance_due_date')
        result['goal_ids'] = tm.linked_goals('task_ids',task['id'])
        result['postponements']=[{k:entry.get(k,'') for k in ('at','old_plan','old_due','planned_date','due_at')}
                                 for entry in task.get('postponements',[])]
        result['completion_note']=task.get('completion_note','')
        result['resume_date']=task.get('resume_date','')
        result.update(estimate_minutes=task.get('estimate_minutes'),effort=task.get('effort',[]),
                      total_minutes=tm.effort_minutes(task['id']),
                      today_minutes=tm.effort_minutes(task['id'],now.date().isoformat()))
        result['tag_ids']=task.get('tag_ids',[])
        result['linked_projects']=[p['id'] for p in tm.list_projects()
                                   if any(l['task_id']==task['id'] for l in p.get('task_links',[]))]
        result.update(description=task.get('description', ''), project_id=task.get('project_id'),
                      entry=task.get('entry', ''), context_project_id=task.get('context_project_id'), weight=task.get('weight', 1),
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
        current = path == self.base_path + 'api/tasks/current'
        if path != self.base_path + 'api/task-data' and not audit and not current:
            return False
        if not self.is_signed_in():
            self.task_json({'error': 'unauthenticated'}, 401, include_body)
            return True
        tm = self.task_management
        now = (self.now or datetime.now(BEIJING)).astimezone(BEIJING)
        try:
            query = parse_qs(urlsplit(self.path).query, max_num_fields=4, keep_blank_values=True)
            with tm.lock, audit_context(platform='web'):
                if audit or current:
                    if (set(query) - {'task_id', 'event_id'} or len(query.get('task_id', [])) != 1
                            or ('event_id' in query and (current or len(query['event_id']) != 1))):
                        raise ValueError('Task identifier required')
                    task_id = int(query['task_id'][0])
                    task = tm.get_task(task_id)
                    if current:
                        if task.get('deleted_at'):
                            raise KeyError(task_id)
                        result = {'task': self.task_projection(task, now)}
                    elif 'event_id' in query:
                        result = {'changes': tm.task_edit_changes(task_id, query['event_id'][0])}
                    else:
                        result = {'events': tm.list_audit_events(task_id)}
                    self.task_json(result, include_body=include_body)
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
                if 'date' in query:
                    if len(query) != 1 or len(query['date']) != 1:
                        raise ValueError('Expected a single plan date')
                    self.task_json(tm.read_plan_history(plan_date), include_body=include_body)
                    return True
                plan = tm.get_daily_plan(plan_date, now=now)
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
                    'task_defaults':tm.data.get('preferences',{}).get('task'),
                    'advisors':[{k:m[k] for k in ('name','id')} for m in tm.list_ai_models()],
                    'workload':tm.workload(plan_date),'plan_date': plan_date, 'yesterday_ids':tm.yesterday_tasks(now),
                    'settings': tm.get_daily_plan_settings(),
                    'goal_names':{g['id']:g['title'] for g in tm.list_goals() if editable(g)},
                    'tasks': projections,'tags':tm.list_tags(),
                    'summary': {'completed_count': completed_count, 'task_count': len(selected),
                        'big_rock_count': sum(task['id'] in plan['big_rock_task_ids'] for task in selected),
                        'progress': progress, 'progress_percent': int(progress * 100 + 0.5)},
                    'projects': [dict(id=p['id'], title=p['title'], status=p['status'],
                                      completed_count=tm.get_project_task_counts(p['id'])[0],
                                      task_count=tm.get_project_task_counts(p['id'])[1]) for p in tm.list_projects()],
                    'plan': None if plan is None else {key: plan.get(key) for key in (
                        'task_ids','big_rock_task_ids','required_task_ids','candidate_task_ids',
                        'manually_removed_task_ids','limit','over_limit','capacity','over_time','held_ids')},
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
            reopen=data.pop('reopen_version','')
            choices=data.pop('day_decisions',None)
            csrf = data.get('csrf_token')
            if not isinstance(csrf, str) or not self.has_valid_csrf({'csrf_token': csrf}):
                self.task_json({'error': 'csrf'}, 403)
                return True
            self.task_management.settle_goals((self.now or datetime.now(BEIJING)).astimezone(BEIJING))
            if undo:
                if set(data) != {'event_id', 'csrf_token'} or not isinstance(data['event_id'], str):
                    raise ValueError('Invalid undo fields')
                with audit_context(platform='web'), approval(reopen,self.now or datetime.now(BEIJING)):
                    self.task_management.undo_task_edit(data['event_id'])
                self.task_json({'saved': True})
                return True
            if plan_action or plan_settings:
                tm = self.task_management
                with tm.lock, audit_context(platform='web'), approval(reopen,self.now or datetime.now(BEIJING)):
                    now = (self.now or datetime.now(BEIJING)).astimezone(BEIJING)
                    if plan_settings:
                        capacity=data.pop('capacity','unchanged')
                        if set(data) != {'daily_plan_limit','big_rock_limit','generation_time','csrf_token'} or any(not isinstance(data[k], str) for k in ('daily_plan_limit','big_rock_limit','generation_time')):
                            raise ValueError('Invalid settings')
                        tm.save_daily_plan_settings(data['daily_plan_limit'],data['big_rock_limit'],data['generation_time'],capacity)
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
            choice=data.pop('day_choice',None)
            operation=data.pop('day_operation',None)
            if choice is not None and (not isinstance(choice,str) or operation not in ('target','join')):
                raise ValueError()
            required = {'id','version','title','description','project_id','planned_date','due_at'}
            required.update(set(data) & {'weight','immediate_response','value_basis','next_action','tag_ids','estimate_minutes','goal_ids'})
            if set(data) != required | {'csrf_token'} or type(data['id']) is not int or data['id'] <= 0:
                raise ValueError('Invalid fields')
            tm = self.task_management
            now=(self.now or datetime.now(BEIJING)).astimezone(BEIJING)
            with tm.lock, audit_context(platform='web'), approval(reopen,now), tm.business_transaction():
                before=tm.day_targets(now.date().isoformat())
                task = tm.edit_task(**{('task_id' if key == 'id' else key): data[key] for key in required})
                if choice is not None:tm.day_action(task['id'],now,operation,choice)
                else:tm.sync_day_targets(before,now,choices)
                result = self.task_projection(task,now)
            self.task_json({'task': result})
        except DayConfirmation as exc:self.task_json({'error':'day_confirmation','items':exc.items},409)
        except ReopenRequired as exc:
            self.task_json(exc.response(),409)
        except StaleTaskError:
            self.task_json({'error': 'undo_conflict' if undo else 'stale_version', 'message': 'Task changed; refresh before editing.'}, 409)
        except KeyError:
            self.task_json({'error': 'not_found'}, 404)
        except (ValueError, TypeError, UnicodeError, OverflowError, RecursionError):
            self.task_json({'error': 'invalid_fields'}, 400)
        return True
