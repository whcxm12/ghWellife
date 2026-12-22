import json
import secrets
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from mywellife.task_management import TaskManagement
from mywellife.feishu import FeishuConfig, FeishuQuery
from mywellife.audit import audit_context


class FeishuTasksTests(unittest.TestCase):
    def test_statistics_include_registered_business_modules(self):
        from mywellife.stock import StockModule
        from mywellife.acceptance import AcceptanceModule
        from mywellife.dashboard_pages import sections_view
        stock=StockModule(self.tm.data_file)
        acceptance=AcceptanceModule(self.tm.data_file)
        modules=(self.tm,stock,acceptance)
        self.bridge=FeishuQuery(self.tm,self.bridge.config,modules)
        status,result=self.command('statistics.query')
        self.assertEqual(status,200)
        actual=result['result']['sections']
        now=datetime.now(timezone(timedelta(hours=8)))
        expected=[]
        for module in modules:
            expected.extend(sections_view(module.get_dashboard_sections(now),module is self.tm or callable(getattr(module,'get_frontend_page',None))))
        self.assertEqual(actual,expected)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.tm = TaskManagement(Path(self.temp.name) / 'tasks.json')
        self.bridge = FeishuQuery(self.tm, FeishuConfig(secrets.token_urlsafe(32), 'fictional-owner', 'fictional-chat'))
        self.sequence = 0

    def tearDown(self):
        self.temp.cleanup()

    def command(self, action=None, payload=None, confirm=None, request_id=None):
        self.sequence += 1
        data = dict(request_id=request_id or f'fictional-{self.sequence}', sender_id='fictional-owner',
                    chat_id='fictional-chat', chat_type='p2p')
        data.update({'confirm': confirm} if confirm else {'action': action, 'payload': payload or {}})
        return self.bridge.command(data)

    def test_new_idea_requires_preview_and_confirmation_is_durable_and_idempotent(self):
        status, preview = self.command('idea', {'text': '虚构事项'})
        self.assertEqual(status, 200)
        self.assertEqual(self.tm.list_ideas(), ())
        token = preview['preview_id']
        status, saved = self.command(confirm=token)
        self.assertEqual(status, 200)
        self.assertEqual(len(self.tm.list_ideas()), 1)

        self.assertEqual(self.command(confirm=token)[1]['result'], saved['result'])
        self.tm = TaskManagement(self.tm.data_file)
        self.bridge = FeishuQuery(self.tm, self.bridge.config)
        self.assertEqual(self.command(confirm=token)[0], 200)
        self.assertEqual(len(self.tm.list_ideas()), 1)

    def test_system_generation_and_query_refresh_have_value_free_audit_and_trigger(self):
        now = datetime.now(timezone(timedelta(hours=8))).replace(hour=12)
        with audit_context(platform='web'):
            idea = self.tm.create_idea('虚构待办')
            task = self.tm.create_task_from_idea(idea['id'])
            self.tm.generate_daily_plan(now)
        events = self.tm.list_audit_events()
        self.assertTrue(any(e['object_type'] == 'idea' and e['platform'] == 'web' for e in events))
        self.assertTrue(any(e['object_type'] == 'daily_plan' and e['platform'] == 'system' and e['trigger_platform'] == 'web' for e in events))
        self.assertNotIn('虚构待办', json.dumps(events, ensure_ascii=False))
        self.assertTrue(any(e['object_id'] == task['id'] for e in self.tm.list_audit_events(task['id'])))
        self.tm.create_task_from_idea(self.tm.create_idea('虚构后续候选')['id'])
        with audit_context(platform='web'):
            self.tm.generate_daily_plan(now)
        latest = self.tm.list_audit_events()[-1]
        self.assertEqual(latest['platform'], 'system')
        self.assertEqual(latest['trigger_platform'], 'web')

    def saved(self, action, payload):
        status, result = self.command(action, payload)
        self.assertEqual(status, 200, result)
        if result['outcome'] == 'confirmation_required':
            status, result = self.command(confirm=result['preview_id'])
            self.assertEqual(status, 200, result)
        return result['result']

    def version(self, task_id):
        return dict(id=task_id, version=self.tm.daily_plan_task_version(task_id))

    def test_original_workspace_actions_and_plan_fields_share_domain_results(self):
        idea = self.saved('idea', {'text': '虚构任务'})['id']
        task = self.saved('idea-task', {'id': idea})['id']
        project = self.saved('idea-project', dict(id=idea, title='虚构项目', purpose='虚构目的', expected_outcome='虚构成果'))['id']
        project_task = self.saved('project-task', dict(id=project, title='虚构子任务'))['id']
        with self.assertRaises(ValueError):
            self.tm.complete_project(project, True)
        self.saved('status',dict(self.version(project_task),status='done',confirmed=False))
        self.saved('project-complete', dict(id=project, confirmed=True))
        self.assertEqual(self.tm.get_project(project)['status'], 'completed')
        self.saved('project-reopen', dict(id=project))
        self.saved('status',dict(self.version(project_task),status='todo',confirmed=False))
        self.saved('status', dict(self.version(task), status='in_progress', confirmed=False))
        self.saved('priority-inputs', dict(self.version(task), value_basis='核心目标', immediate_response=True))
        self.saved('priority-override', dict(self.version(task), priority_override='important_urgent'))
        self.saved('next-action', dict(self.version(task), next_action='虚构下一步'))
        now = datetime.now(timezone(timedelta(hours=8))).replace(hour=12)
        today = now.date().isoformat()
        self.saved('edit', dict(self.version(task), title='虚构改名', description='虚构说明',
            project_id=project, planned_date=today, due_at=today + 'T18:00'))
        self.assertEqual(self.tm.get_task(task)['project_id'], project)
        self.saved('urgency', {'hours': '24'})
        self.saved('settings', dict(daily_plan_limit='8', big_rock_limit='2', generation_time='00:00'))
        self.tm.generate_daily_plan(now)
        # Explicit add, remove, complete and undo use the same versioned domain service.
        self.saved('plan', dict(self.version(task), plan_date=today, action='remove', confirmed=False))
        self.saved('plan', dict(self.version(task), plan_date=today, action='add', confirmed=False))
        self.saved('plan', dict(self.version(task), plan_date=today, action='complete', confirmed=False))
        self.assertEqual(self.tm.get_task(task)['status'], 'done')
        self.saved('plan', dict(self.version(task), plan_date=today, action='undo', confirmed=False))
        self.assertEqual(self.tm.get_task(task)['status'], 'in_progress')
        self.saved('delete', self.version(task))
        query = self.saved('workspace.query', {})
        self.assertIn(task, [t['id'] for t in query['deleted']])
        self.saved('restore', self.version(task))
        self.assertIn(task, [t['id'] for t in self.tm.list_tasks()])
        self.assertEqual(self.saved('plan.query', {'date': today})['settings']['daily_plan_limit'], 8)
        self.assertIsNone(self.saved('plan.query', {'date': '2020-01-01'})['plan'])
        self.assertIn('sections', self.saved('statistics.query', {}))
        self.assertTrue(self.saved('audit.query', {'id': task})['events'])
        self.assertEqual(self.tm.get_project_task_counts(project)[1], 2)
        self.assertEqual(self.tm.get_task(project_task)['status'], 'todo')
        public = json.dumps(self.saved('workspace.query', {}))
        self.assertNotIn('task_edit_recovery', public)
        self.assertNotIn('feishu_commands', public)
        self.assertNotIn('api_key', public)

    def test_maintenance_confirmation_lists_affected_and_rejects_stale_preview(self):
        now = datetime.now(timezone(timedelta(hours=8))).replace(hour=12)
        today = now.date().isoformat()
        monthly = self.saved('monthly-rule', dict(title='虚构月维护', day_of_month=str(now.day), lead_days='1'))['id']
        rule = self.saved('completion-rule', dict(title='虚构维护', first_due_date=today, interval_days='7', lead_days='0'))['id']
        self.tm.generate_maintenance_tasks(now)
        task = self.tm.list_maintenance_tasks(rule)[0]
        payload = dict(self.version(task['id']), status='done', confirmed=False)
        _, preview = self.command('status', payload)
        self.assertEqual(self.tm.get_task(task['id'])['status'], 'todo')
        self.assertEqual(preview['preview']['completion_date'], today)
        self.assertEqual(preview['preview']['affected'][0]['id'], task['id'])
        self.assertEqual(self.command(confirm=preview['preview_id'])[0], 200)
        self.assertEqual(self.tm.get_maintenance_rule(rule)['next_due_date'], (now.date() + timedelta(days=7)).isoformat())
        self.saved('rule-edit', dict(id=rule, title='虚构改维护', day_of_month='', lead_days='0', first_due_date=today, interval_days='8'))
        self.saved('rule-pause', {'id': rule})
        self.assertTrue(self.tm.get_maintenance_rule(rule)['paused'])
        self.saved('rule-next', dict(id=rule, next_due_date=(now.date()+timedelta(days=1)).isoformat()))
        self.assertFalse(self.tm.get_maintenance_rule(rule)['paused'])
        self.saved('rule-edit', dict(id=monthly, title='虚构月维护改', day_of_month='15', lead_days='2', first_due_date='', interval_days=''))
        self.saved('edit', dict(self.version(task['id']), title='虚构维护说明改', description='虚构说明',
            project_id=None, planned_date='', due_at=today + 'T18:00'))
        event = next(e for e in self.tm.list_audit_events(task['id']) if e['operation'] == 'edit')
        _, undo_preview = self.command('undo', {'event_id': event['id']})
        self.assertEqual(undo_preview['preview']['affected'][0]['id'], task['id'])
        self.assertEqual(self.command(confirm=undo_preview['preview_id'])[0], 200)
        _, preview = self.command('rule-pause', {'id': rule})
        self.tm.set_urgency_threshold('12')
        self.assertEqual(self.command(confirm=preview['preview_id'])[0], 409)

    def test_query_refresh_records_system_event_with_feishu_trigger(self):
        now = datetime.now(timezone(timedelta(hours=8))).replace(hour=12)
        self.tm.generate_daily_plan(now)
        task = self.saved('idea-task', {'id': self.saved('idea', {'text': '虚构新候选'})['id']})['id']
        before = len(self.tm.list_audit_events())
        result = self.saved('plan.query', {'date': now.date().isoformat()})
        self.assertIn(task, result['plan']['candidate_task_ids'])
        events = self.tm.list_audit_events()[before:]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['platform'], 'system')
        self.assertEqual(events[0]['trigger_platform'], 'feishu')
        status, result = self.command('audit.query', {})
        self.assertEqual(status, 200, result)
        self.assertTrue(any(e['object_type'] == 'daily_plan' for e in result['result']['events']))

    def test_failed_atomic_write_rolls_back_then_same_confirmation_retries_once(self):
        _, preview = self.command('idea', {'text': '虚构原子写入'})
        blocker = self.tm.data_file.with_suffix('.json.tmp')
        blocker.mkdir()
        try:
            self.assertEqual(self.command(confirm=preview['preview_id'])[0], 503)
            self.assertEqual(self.tm.list_ideas(), ())
            self.assertEqual(TaskManagement(self.tm.data_file).list_ideas(), ())
        finally:
            blocker.rmdir()
        self.assertEqual(self.command(confirm=preview['preview_id'])[0], 200)
        self.assertEqual(len(self.tm.list_ideas()), 1)

    def test_edit_undo_request_conflict_and_exact_schemas(self):
        task = self.saved('idea-task', {'id': self.saved('idea', {'text': '虚构原名'})['id']})['id']
        p = dict(self.version(task), title='虚构新名', description='', project_id=None, planned_date='', due_at='')
        self.saved('edit', p)
        event = next(e for e in self.tm.list_audit_events(task) if e['operation'] == 'edit')
        self.assertEqual(event['platform'], 'feishu')
        self.saved('undo', {'event_id': event['id']})
        self.assertEqual(self.tm.get_task(task)['title'], '虚构原名')
        self.assertEqual(self.saved('workspace.query', {})['tasks'][0]['title'], '虚构原名')
        _, preview = self.command('idea', {'text': '虚构重复请求'}, request_id='fictional-fixed')
        self.assertEqual(self.command('idea', {'text': '虚构重复请求'}, request_id='fictional-fixed')[1]['preview_id'], preview['preview_id'])
        self.assertEqual(self.command('idea', {'text': '不同内容'}, request_id='fictional-fixed')[0], 409)
        self.assertEqual(self.command('idea', {'text': '虚构', 'api_key': 'fictional-value'})[0], 400)
        self.assertEqual(self.command('save', {})[0], 400)
        self.assertEqual(self.command('status', dict(self.version(task), status='done', confirmed='yes'))[0], 400)

    def test_duplicate_query_reads_latest_without_repeating_business_changes(self):
        self.assertEqual(self.command('workspace.query', {}, request_id='fictional-read')[1]['result']['ideas'], [])
        self.saved('idea', {'text': '虚构最新值'})
        status, result = self.command('workspace.query', {}, request_id='fictional-read')
        self.assertEqual(status, 200)
        self.assertTrue(result['duplicate'])
        self.assertEqual(result['result']['ideas'][0]['text'], '虚构最新值')

    def test_preview_expires_and_rebinding_cannot_confirm_old_preview(self):
        from unittest.mock import patch
        now = datetime.now(timezone(timedelta(hours=8)))
        _, preview = self.command('idea', {'text': '虚构限时预览'})
        with patch('mywellife.feishu.datetime') as clock:
            clock.now.return_value = now + timedelta(minutes=11)
            self.assertEqual(self.command(confirm=preview['preview_id'])[0], 409)
        rebound = FeishuQuery(self.tm, FeishuConfig(self.bridge.config.bridge_token, 'fictional-new-owner', 'fictional-new-chat'))
        status, _ = rebound.command(dict(request_id='fictional-rebound', sender_id='fictional-new-owner',
            chat_id='fictional-new-chat', chat_type='p2p', confirm=preview['preview_id']))
        self.assertEqual(status, 404)
        self.assertEqual(self.tm.list_ideas(), ())


class FeishuTaskHTTPTests(unittest.TestCase):
    def test_bridge_authentication_preview_confirmation_and_repeat(self):
        import threading
        import urllib.request
        import urllib.error
        from mywellife.app import Account, create_server
        with tempfile.TemporaryDirectory() as folder:
            token = secrets.token_urlsafe(32)
            server = create_server(port=0, data_file=Path(folder) / 'tasks.json',
                account=Account('demo', 'fictional-password'), feishu_config=FeishuConfig(token, 'fictional-owner', 'fictional-chat'))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f'http://127.0.0.1:{server.server_port}/mywellife/api/'
            def request(data, authorized=True, path='feishu/command'):
                headers = {'Content-Type': 'application/json'}
                if authorized: headers['Authorization'] = 'Bearer ' + token
                req = urllib.request.Request(base + path, json.dumps(data).encode(), headers)
                try: response = urllib.request.urlopen(req)
                except urllib.error.HTTPError as error: response = error
                with response: return response.status, json.loads(response.read())
            data = dict(request_id='fictional-http-1', sender_id='fictional-owner', chat_id='fictional-chat',
                        chat_type='p2p', action='idea', payload={'text': '虚构HTTP事项'})
            try:
                self.assertEqual(request(data, authorized=False)[0], 401)
                self.assertEqual(request(dict(data, chat_type='group'))[0], 403)
                self.assertEqual(request(dict(data, sender_id='fictional-stranger'))[0], 403)
                status, preview = request(data)
                self.assertEqual(status, 200)
                confirm = {k: data[k] for k in ('request_id', 'sender_id', 'chat_id', 'chat_type')}
                confirm.update(request_id='fictional-http-confirm', confirm=preview['preview_id'])
                self.assertEqual(request(dict(confirm, payload={'text': 'replacement'}))[0], 400)
                self.assertEqual(request(confirm)[1]['outcome'], 'saved')
                self.assertTrue(request(confirm)[1]['duplicate'])
                self.assertEqual(len(server.RequestHandlerClass.task_management.list_ideas()), 1)
                self.assertEqual(request({}, path='tasks/edit')[0], 401)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
