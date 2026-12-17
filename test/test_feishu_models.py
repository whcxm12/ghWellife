import tempfile
import unittest
from pathlib import Path
from mywellife.task_management import TaskManagement
from mywellife.audit import audit_context


class ModelTests(unittest.TestCase):
    def test_selected_real_invoke_and_durable_acceptance_operation(self):
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from datetime import datetime
        from mywellife.feishu_models import ModelCommands
        from mywellife.acceptance import AcceptanceModule
        calls = []
        class Model(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_POST(self):
                calls.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                self.send_response(200); self.end_headers()
                self.wfile.write(json.dumps({'choices':[{'message':{'content':'Controlled success'}}]}).encode())
        server = ThreadingHTTPServer(('127.0.0.1',0),Model)
        thread = threading.Thread(target=server.serve_forever,daemon=True); thread.start()
        try:
            with tempfile.TemporaryDirectory() as folder:
                tm = TaskManagement(Path(folder)/'state.json')
                tm.save_ai_model('Selected',f'http://127.0.0.1:{server.server_port}/model','fictional-credential','selected-model',False)
                acceptance = AcceptanceModule(tm.data_file)
                service = ModelCommands(tm,acceptance)
                now = datetime.fromisoformat('2026-12-12T10:00:00+08:00')
                with audit_context(platform='feishu'):
                    first = service.dispatch('acceptance.run',{'model_id':1},now,operation_id='preview-sample')
                service = ModelCommands(tm,AcceptanceModule(tm.data_file))
                second = service.dispatch('acceptance.run',{'model_id':1},now,operation_id='preview-sample')
                self.assertEqual(first,second)
                self.assertEqual(len(calls),1)
                self.assertEqual(calls[0]['model'],'selected-model')
                self.assertEqual(json.loads(calls[0]['messages'][1]['content']),{'purpose':'module_integration_check','check':'login_navigation_dashboard_ai'})
                query = service.query('acceptance.query',{},now)
                self.assertEqual(query['audit_events'][0]['platform'],'feishu')
                self.assertNotIn('fictional-credential',str(query))
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_commands_allow_only_public_fields_and_preview_run(self):
        from datetime import datetime
        from mywellife.feishu_models import ModelCommands
        from mywellife.acceptance import AcceptanceModule
        with tempfile.TemporaryDirectory() as folder:
            tm = TaskManagement(Path(folder) / 'state.json')
            tm.save_ai_model('First', 'https://example.invalid/v1', 'fictional-credential', 'sample')
            service = ModelCommands(tm, AcceptanceModule(tm.data_file))
            now = datetime.fromisoformat('2026-12-12T10:00:00+08:00')
            self.assertTrue(service.needs_confirmation('acceptance.run', {'model_id':1}, now))
            self.assertNotIn('fictional-credential', str(service.query('models.query', {}, now)))
            data = dict(id=1,name='Edited',base_url='https://example.invalid/v1',model='sample',sort_order=1,auto_summary_allowed=True)
            service.dispatch('models.edit', data, now)
            self.assertEqual(service.query('models.query', {}, now)['models'][0]['name'], 'Edited')
            with self.assertRaises(ValueError):
                service.validate('models.edit', dict(data, api_key='rejected'))
            self.assertEqual(service.dispatch('models.credentials', {}, now)['web_path'], 'settings/ai/')

    def test_public_edit_audit_and_restart_undo_preserve_credential(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'state.json'
            tm = TaskManagement(path)
            tm.save_ai_model('First', 'https://example.invalid/v1', 'fictional-credential', 'sample')
            with audit_context(platform='feishu'):
                tm.update_ai_model_public(1, 'Edited', 'https://example.invalid/v1', 'sample', True, 1)
            event = tm.list_audit_events()[-1]
            self.assertEqual(event['platform'], 'feishu')
            self.assertNotIn('fictional-credential', str(tm.list_public_ai_models()))
            tm = TaskManagement(path)
            tm.undo_ai_model_edit(event['id'])
            self.assertEqual(tm.list_public_ai_models()[0]['name'], 'First')
            self.assertTrue(tm.list_public_ai_models()[0]['has_api_key'])
            with self.assertRaises(ValueError):
                tm.undo_ai_model_edit(event['id'])
            tm.update_ai_model_public(1, 'Again', 'https://example.invalid/v1', 'sample', True, 1)
            prior = tm.list_audit_events()[-1]
            tm.update_ai_model(1, 'Again', 'https://example.invalid/v1', 'fictional-replacement', 'sample', True, 1)
            with self.assertRaises(ValueError):
                tm.undo_ai_model_edit(prior['id'])
            tm.update_ai_model_public(1, 'Later', 'https://example.invalid/v1', 'sample', True, 1)
            tm.update_ai_model_public(1, 'Again', 'https://example.invalid/v1', 'sample', True, 1)
            with self.assertRaises(ValueError):
                tm.undo_ai_model_edit(prior['id'])


if __name__ == '__main__':
    unittest.main()
