"""Unified bridge plus actual HTTP model, using fictional state only."""
import json
import secrets
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from mywellife.app import Account, create_server
from mywellife.acceptance import AcceptanceModule
from mywellife.feishu import FeishuConfig


class ModelHTTPTests(unittest.TestCase):
    def test_bridge_public_edit_and_acceptance_retry_after_receipt_failure(self):
        calls = []
        class Model(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_POST(self):
                calls.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                content = self.headers['Authorization'].removeprefix('Bearer ') if self.path == '/echo' else 'Controlled success'
                self.send_response(200);self.end_headers()
                self.wfile.write(json.dumps({'choices':[{'message':{'content':content}}]}).encode())
        model = ThreadingHTTPServer(('127.0.0.1',0),Model)
        worker = threading.Thread(target=model.serve_forever,daemon=True);worker.start()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'state.json'
            config = FeishuConfig(secrets.token_urlsafe(32),'fictional-owner','fictional-dm')
            acceptance = AcceptanceModule(path)
            server = create_server(port=0,account=Account('fixture','synthetic-browser-only'),data_file=path,
                                   feishu_config=config,business_modules=(acceptance,))
            thread = threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            def command(request_id, action=None, payload=None, confirm=None):
                data = dict(request_id=request_id,sender_id='fictional-owner',chat_id='fictional-dm',chat_type='p2p')
                data.update({'confirm':confirm} if confirm else {'action':action,'payload':payload})
                req = urllib.request.Request(f'http://127.0.0.1:{server.server_port}/mywellife/api/feishu/command',
                     json.dumps(data).encode(),{'Content-Type':'application/json','Authorization':'Bearer '+config.bridge_token})
                try: response=urllib.request.urlopen(req)
                except urllib.error.HTTPError as error: response=error
                with response:return response.status,json.loads(response.read())
            try:
                tm = server.RequestHandlerClass.task_management
                tm.save_ai_model('Selected',f'http://127.0.0.1:{model.server_port}/model','fictional-model-credential','selected-model')
                data=dict(id=1,name='Edited',base_url=f'http://127.0.0.1:{model.server_port}/model',model='selected-model',sort_order=1,auto_summary_allowed=True)
                self.assertEqual(command('edit','models.edit',data)[0],200)
                result=command('read','models.query',{})[1]['result']
                self.assertTrue(result['models'][0]['auto_summary_allowed'])
                self.assertEqual(result['audit_events'][-1]['platform'],'feishu')
                self.assertEqual(result['audit_events'][-1]['source_reference'],'edit')
                self.assertNotIn('fictional-model-credential',str(result))
                self.assertEqual(command('key','models.credentials',{})[1]['result']['web_path'],'settings/ai/')
                self.assertEqual(command('reject','models.edit',dict(data,api_key='rejected'))[0],400)
                preview=command('run','acceptance.run',{'model_id':1})[1]
                self.assertEqual(preview['outcome'],'confirmation_required')
                blocked=path.with_suffix('.json.tmp');blocked.mkdir()
                self.assertEqual(command('confirm',confirm=preview['preview_id'])[0],503)
                blocked.rmdir()
                self.assertEqual(len(calls),1)
                self.assertEqual(len(AcceptanceModule(path).list_successful_checks()),1)
                status,saved=command('confirm',confirm=preview['preview_id'])
                self.assertEqual(status,200)
                self.assertEqual(saved['result']['check']['response'],'Controlled success')
                self.assertEqual(len(calls),1)
                self.assertTrue(command('confirm',confirm=preview['preview_id'])[1]['duplicate'])
                checks=command('records','acceptance.query',{})[1]['result']
                self.assertEqual(checks['audit_events'][0]['platform'],'feishu')
                self.assertEqual(checks['audit_events'][0]['source_reference'],'confirm')
                tm.update_ai_model_public(1,'Selected',f'http://127.0.0.1:{model.server_port}/echo','selected-model',False,1)
                preview=command('echo','acceptance.run',{'model_id':1})[1]
                status,rejected=command('echo-confirm',confirm=preview['preview_id'])
                self.assertEqual(status,503)
                self.assertNotIn('fictional-model-credential',str(rejected))
                self.assertEqual(len(acceptance.list_successful_checks()),1)
                self.assertEqual(acceptance.list_audit_events()[-1]['operation'],'failed')
                self.assertNotIn('fictional-model-credential',str(acceptance.list_audit_events()))
            finally:
                server.shutdown();server.server_close();thread.join()
        model.shutdown();model.server_close();worker.join()


if __name__=='__main__':unittest.main()
