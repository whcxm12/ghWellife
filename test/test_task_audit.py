import json
import tempfile
import unittest
from pathlib import Path
from mywellife.task_management import TaskManagement, StaleTaskError

class TaskAuditTests(unittest.TestCase):
    def test_project_changes_block_undo_of_transfer(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tasks.json"
            tm = TaskManagement(path)
            for title in ("A", "B"):
                tm.create_project_from_idea(tm.create_idea(title)["id"], title, "目的", "成果")
            tm.create_project_task(1, "事项")
            tm.edit_task(1, tm.daily_plan_task_version(1), "事项", "", 2, "", "")
            event = tm.list_audit_events(1)[-1]
            tm.complete_project(1, True)
            with self.assertRaises(StaleTaskError):
                TaskManagement(path).undo_task_edit(event["id"])
            tm.reopen_project(1)
            with self.assertRaises(StaleTaskError):
                TaskManagement(path).undo_task_edit(event["id"])
            self.assertEqual(TaskManagement(path).get_task(1)["project_id"], 2)

    def test_edit_and_undo_survive_restart_without_values_in_log(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'tasks.json'
            tm = TaskManagement(path)
            task = tm.create_task_from_idea(tm.create_idea('Original title')['id'])
            tm.edit_task(task['id'], tm.daily_plan_task_version(task['id']), 'New title', 'Private details', None, '', '')
            event = next(e for e in tm.list_audit_events(task['id']) if e['operation'] == 'edit')
            self.assertEqual(event['operation'], 'edit')
            self.assertEqual(event['changed_fields'], ['description', 'title'])
            self.assertNotIn('Private details', json.dumps(event))
            self.assertNotIn('Original title', json.dumps(event))
            tm = TaskManagement(path)
            tm.undo_task_edit(event['id'])
            self.assertEqual(tm.get_task(task['id'])['title'], 'Original title')
            self.assertEqual(tm.list_audit_events(task['id'])[-1]['undo_of'], event['id'])
            with self.assertRaises(StaleTaskError):
                tm.undo_task_edit(event['id'])

    def test_later_status_changes_and_aba_prevent_undo(self):
        with tempfile.TemporaryDirectory() as folder:
            tm = TaskManagement(Path(folder) / 'tasks.json')
            task = tm.create_task_from_idea(tm.create_idea('Original')['id'])
            tm.edit_task(task['id'], tm.daily_plan_task_version(task['id']), 'Changed', '', None, '', '')
            event = next(e for e in tm.list_audit_events(task['id']) if e['operation'] == 'edit')
            tm.set_task_status(task['id'], 'done')
            tm.set_task_status(task['id'], 'todo')
            with self.assertRaises(StaleTaskError):
                tm.undo_task_edit(event['id'])
            self.assertEqual(tm.get_task(task['id'])['title'], 'Changed')
            self.assertEqual(len([e for e in tm.list_audit_events(task['id']) if e['operation'] == 'edit']), 1)
            self.assertEqual(len([e for e in tm.list_audit_events(task['id']) if e['operation'] == 'set_task_status']), 2)

class TaskAuditHTTPTests(unittest.TestCase):
    def test_authenticated_web_edit_log_and_csrf_undo(self):
        import http.cookiejar
        import threading
        import urllib.request
        import urllib.error
        from mywellife.app import Account, create_server
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'tasks.json'
            tm = TaskManagement(path)
            tm.create_task_from_idea(tm.create_idea('Original title')['id'])
            server = create_server(port=0, base_path='/fixture/', account=Account('demo', 'fictional-test-password'), data_file=path)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def request(route, data=None):
                req = urllib.request.Request(f'http://127.0.0.1:{server.server_port}/fixture/api/' + route,
                    data=None if data is None else json.dumps(data).encode(), headers={'Content-Type': 'application/json'})
                try:
                    response = client.open(req)
                except urllib.error.HTTPError as error:
                    response = error
                with response:
                    return response.status, json.loads(response.read())
            try:
                self.assertEqual(request('tasks/audit?task_id=1')[0], 401)
                csrf = request('session')[1]['csrf_token']
                self.assertEqual(request('login', dict(username='demo', password='fictional-test-password', csrf_token=csrf))[0], 200)
                csrf = request('session')[1]['csrf_token']
                task = request('task-data?task_id=1')[1]['tasks'][0]
                edit = {key: task[key] for key in ('id', 'version', 'title', 'description', 'project_id', 'planned_date', 'due_at')}
                edit.update(title='Edited title', csrf_token=csrf)
                self.assertEqual(request('tasks/edit', edit)[0], 200)
                events = [e for e in request('tasks/audit?task_id=1')[1]['events'] if e['operation'] == 'edit']
                self.assertEqual(events[0]['platform'], 'web')
                self.assertEqual(events[0]['actor'], 'owner')
                self.assertNotIn('Edited title', json.dumps(events))
                details = 'tasks/audit?task_id=1&event_id=' + events[0]['id']
                self.assertEqual(request(details), (200, {'changes': {
                    'title': {'before': 'Original title', 'after': 'Edited title'}}}))
                self.assertEqual(request(details.replace('task_id=1', 'task_id=2'))[0], 404)
                edit.update(description='second window')
                self.assertEqual(request('tasks/edit', edit)[0], 409)
                current = request('tasks/current?task_id=1')[1]['task']
                self.assertEqual(current['title'], 'Edited title')
                self.assertEqual(current['description'], '')
                self.assertEqual(request('tasks/undo', dict(event_id=events[0]['id']))[0], 403)
                self.assertEqual(request('tasks/undo', dict(event_id=events[0]['id'], csrf_token=csrf))[0], 200)
                self.assertEqual(request('task-data?task_id=1')[1]['tasks'][0]['title'], 'Original title')
                self.assertEqual(request('tasks/undo', dict(event_id=events[0]['id'], csrf_token=csrf))[0], 409)
                self.assertEqual(request(details)[1]['changes']['title']['after'], 'Edited title')
                undo = request('tasks/audit?task_id=1')[1]['events'][-1]
                self.assertEqual(request('tasks/audit?task_id=1&event_id=' + undo['id'])[1],
                                 {'changes': {'title': {'before': 'Edited title', 'after': 'Original title'}}})
                self.assertNotIn('task_edit_recovery', json.dumps(request('task-data')[1]))
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

if __name__ == '__main__': unittest.main()
