import json
import secrets
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from mywellife.app import Account, create_server
from mywellife.feishu import FeishuConfig


class FeishuHTTPTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.token = secrets.token_urlsafe(32)
        self.config = FeishuConfig(self.token, 'fictional-owner', 'fictional-dm')
        self.server = create_server(port=0, account=Account('demo', 'fictional-password'),
            data_file=Path(self.directory.name) / 'tasks.json', feishu_config=self.config)
        self.tm = self.server.RequestHandlerClass.task_management
        idea = self.tm.create_idea('虚构任务甲')
        self.task = self.tm.create_task_from_idea(idea['id'])
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.server.server_port}/mywellife/'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.directory.cleanup()

    def request(self, data, token=True, path='api/feishu/query'):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + self.token
        req = urllib.request.Request(self.base + path, json.dumps(data).encode(), headers)
        try:
            response = urllib.request.urlopen(req)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def message(self, **changes):
        return dict(request_id='fictional-message-1', sender_id='fictional-owner',
                    chat_id='fictional-dm', chat_type='p2p', text='查询任务 虚构任务甲', **changes)

    def command(self, request_id, action=None, payload=None, confirm=None):
        data = dict(request_id=request_id, sender_id='fictional-owner',
                    chat_id='fictional-dm', chat_type='p2p')
        data.update({'confirm': confirm} if confirm else {'action': action, 'payload': payload})
        return self.request(data, path='api/feishu/command')

    def goal_payload(self):
        return dict(period_type='month', period='2026-12', title='Bridge goal',
                    completion_criterion='Done', kind='qualitative', target_value='', monthly_goal_id='')

    def test_goal_bridge_preview_confirmation_duplicate_and_restart(self):
        status, preview = self.command('goal-preview', 'goals.create', self.goal_payload())
        self.assertEqual(status, 200)
        self.assertEqual(preview['outcome'], 'confirmation_required')
        self.assertEqual(self.command('goal-empty', 'goals.query', {})[1]['result']['goals'], [])
        status, saved = self.command('goal-confirm', confirm=preview['preview_id'])
        self.assertEqual(status, 200)
        self.assertEqual(saved['outcome'], 'saved')
        self.assertTrue(self.command('goal-confirm', confirm=preview['preview_id'])[1]['duplicate'])
        self.assertEqual(self.command('goal-other-confirm', confirm=preview['preview_id'])[1]['result'], saved['result'])
        result = self.command('goal-read', 'goals.query', {})[1]['result']
        self.assertEqual([g['title'] for g in result['goals']], ['Bridge goal'])
        self.assertEqual(result['audit_events'][-1]['platform'], 'feishu')
        from mywellife.task_management import TaskManagement
        restored = TaskManagement(self.tm.data_file)
        self.assertEqual(len(restored.list_goals()), 1)
        self.assertEqual(restored.list_audit_events()[-1]['platform'], 'feishu')

    def test_goal_bridge_failed_save_has_no_partial_goal_audit_or_receipt(self):
        _, preview = self.command('atomic-preview', 'goals.create', self.goal_payload())
        before = self.tm.data_file.read_bytes()
        blocker = self.tm.data_file.with_suffix(self.tm.data_file.suffix + '.tmp')
        blocker.mkdir()
        try:
            self.assertEqual(self.command('atomic-confirm', confirm=preview['preview_id'])[0], 503)
            self.assertEqual(self.tm.data_file.read_bytes(), before)
        finally:
            blocker.rmdir()
        self.assertEqual(self.command('atomic-read', 'goals.query', {})[1]['result']['goals'], [])
        status, saved = self.command('atomic-confirm', confirm=preview['preview_id'])
        self.assertEqual(status, 200)
        self.assertFalse(saved['duplicate'])
        result = self.command('atomic-final', 'goals.query', {})[1]['result']
        self.assertEqual(len(result['goals']), 1)
        self.assertEqual(len(result['audit_events']), 1)

    def test_goal_model_draft_is_callable_through_bound_bridge(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        calls = []
        class Model(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_POST(self):
                calls.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                draft = dict(title='Bridge draft', completion_criterion='Done', kind='qualitative',
                             target_value='', proposed_tasks=[], task_changes=[])
                body = json.dumps({'choices': [{'message': {'content': json.dumps(draft)}}]}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)
        model = ThreadingHTTPServer(('127.0.0.1', 0), Model)
        worker = threading.Thread(target=model.serve_forever, daemon=True)
        worker.start()
        try:
            self.tm.save_ai_model('Fixture', f'http://127.0.0.1:{model.server_port}/model',
                                  'fictional-model-credential', 'fixture-model', True)
            payload = dict(period_type='month', period='2026-12', guidance='Help', include_notes=False,
                           notes='', include_attachments=False, attachment_text='', model_id='1')
            status, preview = self.command('draft-preview', 'goals.draft', payload)
            self.assertEqual(status, 200)
            self.assertEqual(calls, [])
            status, result = self.command('draft-confirm', confirm=preview['preview_id'])
            self.assertEqual(status, 200)
            self.assertEqual(result['result']['draft']['title'], 'Bridge draft')
            self.assertEqual(calls[0]['model'], 'fixture-model')
            self.assertTrue(self.command('draft-confirm', confirm=preview['preview_id'])[1]['duplicate'])
            self.assertEqual(len(calls), 1)
            result = self.command('draft-read', 'goals.query', {})[1]['result']
            self.assertEqual(result['goals'], [])
            self.assertEqual(result['draft']['title'], 'Bridge draft')
            self.assertNotIn('api_key', json.dumps(result))
        finally:
            model.shutdown()
            model.server_close()
            worker.join()

    def test_bound_dm_queries_original_tasks_and_reads_web_edit(self):
        status, result = self.request(self.message())
        self.assertEqual(status, 200)
        self.assertEqual(result['tasks'], [{'id': self.task['id'], 'title': '虚构任务甲', 'status': 'todo'}])
        self.tm.edit_task(self.task['id'], self.tm.daily_plan_task_version(self.task['id']),
                          '虚构任务改名', '', None, '', '')
        query = self.message()
        query.update(request_id='fictional-message-2', text=f"查看任务 #{self.task['id']}")
        status, result = self.request(query)
        self.assertEqual(status, 200)
        self.assertEqual(result['tasks'][0]['title'], '虚构任务改名')

    def test_identity_chat_and_browser_session_are_independent(self):
        self.assertEqual(self.request(self.message(), token=False)[0], 401)
        for field, value in [('sender_id', 'fictional-stranger'), ('chat_type', 'group'),
                             ('chat_id', 'fictional-other-dm')]:
            message = self.message()
            message[field] = value
            status, result = self.request(message)
            self.assertEqual(status, 403)
            self.assertNotIn('虚构任务甲', json.dumps(result, ensure_ascii=False))
        # A trusted bridge credential never creates a browser session.
        self.assertEqual(self.request({}, path='api/tasks/edit')[0], 401)

    def test_ambiguous_missing_and_malformed_queries_offer_next_step(self):
        idea = self.tm.create_idea('虚构任务甲乙')
        self.tm.create_task_from_idea(idea['id'])
        status, result = self.request(self.message())
        self.assertEqual(status, 200)
        self.assertEqual(result['outcome'], 'ambiguous')
        self.assertIn('#', result['message'])
        message = self.message()
        message.update(request_id='fictional-missing', text='查询任务 不存在')
        self.assertEqual(self.request(message)[1]['outcome'], 'not_found')
        message.update(request_id='fictional-invalid', text='删除任务 甲')
        self.assertEqual(self.request(message)[0], 400)

    def test_duplicates_read_latest_and_conflicting_message_ids_are_rejected(self):
        message = self.message()
        message['text'] = f"查看任务 #{self.task['id']}"
        first = self.request(message)[1]
        self.tm.edit_task(self.task['id'], self.tm.daily_plan_task_version(self.task['id']),
                          '虚构新标题', '', None, '', '')
        second = self.request(message)[1]
        self.assertFalse(first['duplicate'])
        self.assertTrue(second['duplicate'])
        self.assertEqual(second['tasks'][0]['title'], '虚构新标题')
        self.assertEqual(second['request_id'], message['request_id'])
        message['text'] = '查询任务 其他'
        self.assertEqual(self.request(message)[0], 409)

    def test_invalid_request_ids_and_query_failure_are_traceable(self):
        message = self.message()
        message['request_id'] = []
        self.assertEqual(self.request(message)[0], 400)
        # A very long numeric selector must be rejected instead of crashing conversion.
        message.update(request_id='fictional-invalid-selector', text='查看任务 #' + '9' * 1000)
        status, result = self.request(message)
        self.assertEqual(status, 400)
        self.assertEqual(result['request_id'], 'fictional-invalid-selector')
        message.update(request_id='fictional-blank-query', text='查询任务    ')
        self.assertEqual(self.request(message)[0], 400)

    def test_receipt_failure_returns_no_task_and_recovers(self):
        receipt = Path(str(self.tm.data_file) + '.feishu.sqlite3')
        backup = receipt.with_suffix('.backup')
        receipt.rename(backup)
        receipt.mkdir()
        try:
            status, result = self.request(self.message())
            self.assertEqual(status, 503)
            self.assertEqual(result['error'], 'receipt_unavailable')
            self.assertNotIn('tasks', result)
        finally:
            receipt.rmdir()
            backup.rename(receipt)
        self.assertEqual(self.request(self.message())[0], 200)

    def test_restart_preserves_duplicate_reference(self):
        self.assertFalse(self.request(self.message())[1]['duplicate'])
        restarted = create_server(port=0, account=Account('demo', 'fictional-password'),
            data_file=self.tm.data_file, feishu_config=self.config)
        worker = threading.Thread(target=restarted.serve_forever, daemon=True)
        worker.start()
        original_base = self.base
        try:
            self.base = f'http://127.0.0.1:{restarted.server_port}/mywellife/'
            self.assertTrue(self.request(self.message())[1]['duplicate'])
        finally:
            self.base = original_base
            restarted.shutdown()
            restarted.server_close()
            worker.join()


if __name__ == '__main__':
    unittest.main()
