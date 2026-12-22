import tempfile
import unittest
from pathlib import Path
from mywellife.task_management import TaskManagement
from mywellife.audit import audit_context

class GoalAuditTests(unittest.TestCase):
    def test_progress_and_summary_undo_survive_restart_and_reject_dependencies(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'state.json'
            tm = TaskManagement(path)
            goal = tm.create_goal('month', '2026-12', 'Sample', 'Ship', 'qualitative')
            with audit_context(platform='feishu'):
                tm.save_goal_progress(goal['id'], achieved=True)
            event = tm.list_audit_events()[-1]
            self.assertEqual(event['platform'], 'feishu')
            self.assertNotIn('Sample', str(event))
            tm = TaskManagement(path)
            tm.undo_goal_edit(event['id'])
            self.assertFalse(tm.get_goal(goal['id'])['achieved'])
            tm.save_summary('2026-12-12', 'First')
            tm.save_summary('2026-12-12', 'Second')
            event = tm.list_audit_events()[-1]
            tm.undo_goal_edit(event['id'])
            self.assertEqual(tm.get_summary('2026-12-12'), 'First')
            tm.save_goal_progress(goal['id'], achieved=True)
            event = tm.list_audit_events()[-1]
            tm.save_summary('2026-12-12', 'Dependent')
            with self.assertRaises(ValueError):
                tm.undo_goal_edit(event['id'])

class GoalCommandTests(unittest.TestCase):
    def test_explicit_actions_require_confirmation_and_share_state(self):
        from mywellife.feishu_goals import GoalCommands
        from datetime import datetime
        with tempfile.TemporaryDirectory() as folder:
            tm = TaskManagement(Path(folder) / 'state.json')
            service = GoalCommands(tm)
            now = datetime.fromisoformat('2026-12-12T10:00:00+08:00')
            data = dict(period_type='month', period='2026-12', title='Sample', completion_criterion='Ship', kind='qualitative', target_value='', monthly_goal_id='')
            service.validate('goals.create', data)
            self.assertTrue(service.needs_confirmation('goals.create', data, now))
            self.assertEqual(service.preview('goals.create', data, now)['fields']['title'], 'Sample')
            self.assertEqual(len(tm.list_goals()), 0)
            with audit_context(platform='feishu'):
                goal_id = service.dispatch('goals.create', data, now)['goal_id']
                service.dispatch('goals.progress', {'id': goal_id, 'actual_value':'', 'achieved':True}, now)
            self.assertEqual(service.query('goals.query', {}, now)['goals'][0]['progress'], '已达成')
            service.dispatch('summary.save', {'date':'2026-12-12','content':'Sample summary'}, now)
            self.assertEqual(service.query('summary.query', {'date':'2026-12-12'}, now)['content'], 'Sample summary')
            with self.assertRaises(ValueError):
                service.validate('summary.save', {'date':'2026-12-12','content':'text','api_key':'hidden'})

class GoalModelTests(unittest.TestCase):
    def test_selected_http_model_drafts_confirmation_cancellation_and_timer_logs(self):
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from datetime import datetime
        from mywellife.feishu_goals import GoalCommands
        from mywellife.ai import generate_daily_summary
        calls = []
        class Model(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                calls.append(request)
                purpose = json.loads(request['messages'][1]['content'])['purpose']
                content = json.dumps(dict(title='Proposed',completion_criterion='Done',kind='qualitative',target_value='',proposed_tasks=[dict(title='Proposed task',planned_date='',due_at='')],task_changes=[])) if purpose == 'draft_goal' else 'Daily model summary'
                body = json.dumps({'choices':[{'message':{'content':content}}]}).encode()
                self.send_response(200);self.end_headers();self.wfile.write(body)
        server = ThreadingHTTPServer(('127.0.0.1', 0), Model)
        thread = threading.Thread(target=server.serve_forever, daemon=True);thread.start()
        try:
            with tempfile.TemporaryDirectory() as folder:
                tm = TaskManagement(Path(folder) / 'state.json')
                tm.save_ai_model('Selected', f'http://127.0.0.1:{server.server_port}/model', 'fictional-model-credential', 'selected-model', True)
                service = GoalCommands(tm)
                now = datetime.fromisoformat('2026-12-12T23:00:00+08:00')
                args = dict(period_type='week',period='2026-W50',guidance='Help',include_notes=False,notes='Excluded',include_attachments=False,attachment_text='Excluded',model_id='1')
                with audit_context(platform='feishu'):
                    draft = service.dispatch('goals.draft', args, now)['draft']
                    service.dispatch('goals.cancel', {'version': draft['version']}, now)
                    with self.assertRaises(ValueError):
                        service.dispatch('goals.confirm', {'version': draft['version']}, now)
                    draft = service.dispatch('goals.draft', args, now)['draft']
                    service.dispatch('goals.confirm', {'version': draft['version']}, now)
                    summary = service.dispatch('summary.draft', {'date':'2026-12-12','model_id':'1'}, now)
                self.assertEqual(summary['content'], 'Daily model summary')
                self.assertFalse(tm.has_summary('2026-12-12'))
                self.assertEqual(len(tm.list_goal_tasks(1)), 1)
                self.assertEqual(calls[0]['model'], 'selected-model')
                self.assertNotIn('Excluded', str(calls))
                generate_daily_summary(tm, '2026-12-12', now)
                self.assertEqual(tm.get_summary_state('2026-12-12')['source'], 'ai')
                events = tm.list_audit_events()
                self.assertTrue(any(e['operation']=='generate' and e['platform']=='system' for e in events))
                self.assertTrue(any(e['operation']=='cancel' for e in events))
                self.assertNotIn('Daily model summary', str(events))
        finally:
            server.shutdown();server.server_close();thread.join()

class GoalAtomicTests(unittest.TestCase):
    def test_invalid_draft_confirmation_never_persists_partial_goal_or_task(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'state.json'
            tm = TaskManagement(path)
            tm.save_goal_draft(dict(period_type='week',period='2026-W50',title='Draft',completion_criterion='Done',kind='qualitative',target_value='',status='draft',proposed_tasks=[dict(title='Task',planned_date='',due_at='')],task_changes=[dict(task_id=999,status='done')]))
            with self.assertRaises(KeyError):
                tm.confirm_goal_draft()
            self.assertEqual(len(tm.list_goals()), 0)
            self.assertEqual(len(tm.list_tasks()), 0)
            tm.save_summary('2026-12-12', 'After failure')
            restored = TaskManagement(path)
            self.assertEqual(len(restored.list_goals()), 0)
            self.assertEqual(len(restored.list_tasks()), 0)
            self.assertEqual(restored.get_goal_draft()['status'], 'draft')

class GoalWebTests(unittest.TestCase):
    def test_web_logs_undo_and_monthly_links_share_public_projection(self):
        import json
        import threading
        import urllib.request
        import urllib.error
        import http.cookiejar
        from mywellife.app import Account, create_server
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'state.json'
            from datetime import datetime
            # Exercise edits and undo while the selected week is still active.
            current = datetime.fromisoformat('2026-12-12T10:00:00+08:00')
            server = create_server(port=0, base_path='/fixture/', account=Account('demo', 'fictional-test-password'), data_file=path, now=current)
            thread = threading.Thread(target=server.serve_forever, daemon=True);thread.start()
            client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def request(route, data=None):
                req=urllib.request.Request(f'http://127.0.0.1:{server.server_port}/fixture/api/'+route, data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
                try: response=client.open(req)
                except urllib.error.HTTPError as error: response=error
                with response:return response.status,json.loads(response.read())
            try:
                self.assertEqual(request('goals')[0],401)
                csrf=request('session')[1]['csrf_token']
                self.assertEqual(request('login',dict(username='demo',password='fictional-test-password',csrf_token=csrf))[0],200)
                csrf=request('session')[1]['csrf_token']
                def post(route, **fields):return request(route,dict(fields,csrf_token=csrf))
                goal=dict(period_type='month',period='2026-12',title='Month',completion_criterion='Done',kind='qualitative',target_value='',monthly_goal_id='')
                self.assertEqual(post('goals/create',**goal)[0],200)
                goal.update(period_type='week',period='2026-W50',title='Week')
                self.assertEqual(post('goals/create',**goal)[0],200)
                self.assertEqual(post('goals/monthly-link',id=2,monthly_goal_id='1')[0],200)
                self.assertEqual(post('goals/progress',id=2,actual_value='',achieved=True)[0],200)
                data=request('goals')[1]
                self.assertEqual(data['goals'][1]['monthly_goal_id'],1)
                event=data['audit_events'][-1]
                self.assertEqual(event['platform'],'web')
                self.assertEqual(request('goals/undo',dict(event_id=event['id']))[0],403)
                self.assertEqual(post('goals/undo',event_id=event['id'])[0],200)
                self.assertFalse(request('goals')[1]['goals'][1]['achieved'])
                self.assertEqual(post('summary/save',date='2026-12-12',content='First')[0],200)
                self.assertEqual(post('summary/save',date='2026-12-12',content='Second')[0],409)
                version=request('summary?date=2026-12-12')[1]['version']
                self.assertEqual(post('summary/save',date='2026-12-12',content='Second',summary_version=version)[0],200)
                summary=request('summary?date=2026-12-12')[1]
                self.assertEqual(summary['state']['source'],'manual')
                self.assertEqual(post('goals/undo',event_id=summary['audit_events'][-1]['id'])[0],200)
                self.assertEqual(request('summary?date=2026-12-12')[1]['content'],'First')
                self.assertEqual(post('summary/cancel',date='2026-12-12')[0],200)
                public=json.dumps(request('goals')[1])+json.dumps(request('summary?date=2026-12-12')[1])
                self.assertNotIn('goal_edit_recovery',public)
                self.assertNotIn('task_edit_recovery',public)
                self.assertNotIn('api_key',public)
            finally:
                server.shutdown();server.server_close();thread.join()
