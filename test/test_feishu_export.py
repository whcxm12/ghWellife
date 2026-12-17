"""Authenticated cross-module export at the HTTP / workbook boundary."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone
from mywellife.app import Account, create_server
from mywellife.feishu import FeishuConfig
from mywellife.xlsx import read_workbook


class ExportHTTPTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.token = secrets.token_urlsafe(32)
        from mywellife.acceptance import AcceptanceModule
        self.acceptance=AcceptanceModule(Path(self.folder.name)/'state.json')
        self.server = create_server(port=0, account=Account('demo','fictional-password'),
            data_file=Path(self.folder.name)/'state.json',
            feishu_config=FeishuConfig(self.token,'fictional-owner','fictional-dm'),business_modules=(self.acceptance,))
        self.tm = self.server.RequestHandlerClass.task_management
        self.ledger = self.server.RequestHandlerClass.stock_module.ledger
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.number = 0

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()
        self.folder.cleanup()

    def request(self, body, path='command', token=True, server=None):
        headers = {'Content-Type':'application/json'}
        if token: headers['Authorization'] = 'Bearer '+self.token
        req = urllib.request.Request(f'http://127.0.0.1:{(server or self.server).server_port}/mywellife/api/feishu/'+path,
            json.dumps(body).encode(),headers)
        try: response = urllib.request.urlopen(req)
        except urllib.error.HTTPError as error: response = error
        with response:
            raw = response.read()
            return response.status, (json.loads(raw) if 'json' in response.headers.get('Content-Type','') else raw)

    def envelope(self, **fields):
        self.number += 1
        return dict(request_id='export-fixture-'+str(self.number),sender_id='fictional-owner',
                    chat_id='fictional-dm',chat_type='p2p',**fields)

    def command(self, action, payload):
        return self.request(self.envelope(action=action,payload=payload))

    def sample(self):
        now = datetime.now(timezone(timedelta(hours=8)))
        day = now.date().isoformat()
        task = self.tm.create_task_from_idea(self.tm.create_idea('Fictional completed task')['id'],created_at='2026-01-01T08:00:00')
        self.tm.set_task_status(task['id'],'done',changed_at=day+'T10:00:00')
        self.ledger.add_funding('deposit','5000','2026-01-01T09:00:00',actor='fixture')
        common = dict(exchange='SZ',code='000001',quantity=100,reason='Fictional',actor='fixture')
        self.ledger.add_buy(**common,price='10',fee='2',occurred_at='2026-01-02T09:30:00')
        self.ledger.add_sell(**common,price='12',fee='2',occurred_at=day+'T09:30:00')
        return {'queries':[
            {'object':'tasks','fields':['id','title','completed_at'],
             'date':{'field':'completed_at','relative':'this_week'},'filters':[{'field':'status','op':'eq','value':'done'}]},
            {'object':'stock.records','fields':['code','occurred_at','realized'],
             'date':{'field':'occurred_at','relative':'this_month'},'stock_filters':{'kind':'sell'},
             'sort':[{'field':'occurred_at','direction':'desc'}]}]}

    def test_cross_module_latest_query_and_literal_download(self):
        plan = self.sample()
        status, response = self.command('exports.query',plan)
        self.assertEqual(status,200,response)
        result = response['result']
        self.assertEqual(result['tables'][0]['rows'][0]['title'],'Fictional completed task')
        self.assertEqual(result['tables'][1]['rows'][0]['code'],'000001')
        self.assertEqual(result['tables'][1]['rows'][0]['realized'],'196.00')
        task = self.tm.list_tasks()[0]
        self.tm.edit_task(task['id'],self.tm.daily_plan_task_version(task['id']),'=1+1','',None,'','')
        status, response = self.command('exports.generate',plan)
        self.assertEqual(status,200,response)
        artifact = response['result']['artifact']
        status, body = self.request(self.envelope(artifact_id=artifact['id']),'artifact')
        self.assertEqual(status,200,body)
        self.assertEqual(hashlib.sha256(body).hexdigest(),artifact['sha256'])
        sheets = read_workbook(body)
        self.assertEqual(sheets['1-tasks'][1][1][1],'=1+1')
        self.assertEqual(sheets['2-stock.records'][0][1],['code','occurred_at','realized'])
        self.assertEqual(sheets['2-stock.records'][1][1][::2],['000001','196.00'])
        logs=self.command('exports.audit.query',{})[1]['result']['events']
        generated=next(e for e in logs if e['outcome']=='generated')
        self.assertEqual(generated['row_counts'],[1,1])
        self.assertEqual(generated['fingerprint'],artifact['sha256'])
        self.assertTrue(generated['source_reference'].startswith('export-fixture-'))
        if os.environ.get('FEISHU_EXPORT_EVIDENCE'):
            target = Path(os.environ['FEISHU_EXPORT_EVIDENCE'])
            target.mkdir(parents=True,exist_ok=True)
            (target/'feishu08-sample.xlsx').write_bytes(body)
            (target/'feishu08-manifest.json').write_text(json.dumps(artifact,indent=2),encoding='utf-8')

    def test_numeric_sort_grouping_and_full_precision_realized_summary(self):
        self.ledger.add_funding('deposit','100','2026-01-01T09:00:00',actor='fixture')
        common=dict(exchange='SH',code='600000',reason='Fictional',actor='fixture')
        self.ledger.add_buy(**common,quantity=3,price='10',fee='0.01',occurred_at='2026-01-02T09:30:00')
        self.ledger.add_sell(**common,quantity=1,price='10.01',fee='0',occurred_at='2026-02-02T09:30:00')
        self.ledger.add_sell(**common,quantity=1,price='10.01',fee='0',occurred_at='2026-02-03T09:30:00')
        q=dict(object='stock.records',fields=['code','occurred_at','realized'],
               date={'field':'occurred_at','start':'2026-02-01','end':'2026-02-28'},stock_filters={'kind':'sell'},
               group_by=['code'],aggregates=[{'op':'sum','field':'realized','as':'total'},{'op':'count','field':'*','as':'count'}])
        q['sort']=[{'field':'occurred_at','direction':'desc'}]
        status,response=self.command('exports.query',{'queries':[q]})
        self.assertEqual(status,200,response)
        self.assertEqual(response['result']['tables'][0]['summary'],[{'code':'600000','total':'0.01','count':2}])
        artifact=self.command('exports.generate',{'queries':[q]})[1]['result']['artifact']
        status,body=self.request(self.envelope(artifact_id=artifact['id']),'artifact')
        self.assertEqual(status,200)
        sheets=read_workbook(body)
        self.assertEqual(sheets['1-stock.records'][1][1][1],'2026-02-03T09:30:00')
        self.assertEqual(sheets['1-汇总'][1][1],['600000','0.01','2'])
        for i in range(12): self.tm.create_idea('Fictional '+str(i))
        status,response=self.command('exports.query',{'queries':[{'object':'ideas','fields':['id'],'sort':[{'field':'id','direction':'desc'}]}]})
        self.assertEqual([r['id'] for r in response['result']['tables'][0]['rows']],[12,11,10,9,8,7,6,5,4,3,2,1])

    def test_artifact_repeat_download_binding_restart_and_expiry(self):
        import socket
        plan=self.sample()
        message=self.envelope(action='exports.generate',payload=plan)
        status,response=self.request(message)
        artifact=response['result']['artifact']
        envelope=self.envelope(artifact_id=artifact['id'])
        for key,value in [('sender_id','fictional-stranger'),('chat_id','fictional-other'),('chat_type','group')]:
            self.assertEqual(self.request(dict(envelope,**{key:value}),'artifact')[0],403)
        self.assertEqual(self.request(envelope,'artifact',token=False)[0],401)
        # Read headers then drop the transport; same artifact remains retrievable.
        request=json.dumps(envelope).encode()
        sock=socket.create_connection(('127.0.0.1',self.server.server_port))
        sock.sendall((f'POST /mywellife/api/feishu/artifact HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer {self.token}\r\nContent-Type: application/json\r\nContent-Length: {len(request)}\r\n\r\n').encode()+request)
        sock.recv(1); sock.close()
        status,first=self.request(envelope,'artifact')
        self.assertEqual(status,200)
        self.assertEqual(self.request(envelope,'artifact')[1],first)
        self.assertEqual(self.request(message)[1]['result']['artifact'],artifact)
        self.assertEqual(self.request(dict(envelope,artifact_id='../../outside'),'artifact')[0],404)
        self.assertEqual(self.request(dict(envelope,url='https://example.invalid/'),'artifact')[0],400)
        # Process restart keeps the artifact, expiry is assessed by the service clock.
        restarted=create_server(port=0,account=Account('demo','fictional-password'),data_file=self.tm.data_file,
                                feishu_config=self.server.RequestHandlerClass.feishu_config)
        worker=threading.Thread(target=restarted.serve_forever,daemon=True);worker.start()
        from unittest.mock import patch
        from mywellife import feishu_export
        future=datetime.now(timezone(timedelta(hours=8)))+timedelta(minutes=11)
        try:
            self.assertEqual(self.request(envelope,'artifact',server=restarted),(200,first))
            restarted.RequestHandlerClass.feishu_config=FeishuConfig(self.token,'fictional-new-owner','fictional-new-dm')
            restarted.RequestHandlerClass.feishu_query.exports.config=restarted.RequestHandlerClass.feishu_config
            changed=dict(envelope,sender_id='fictional-new-owner',chat_id='fictional-new-dm')
            self.assertEqual(self.request(changed,'artifact',server=restarted)[0],404)
            class FutureClock:
                @staticmethod
                def now(tz): return future
            with patch.object(feishu_export,'datetime',FutureClock):
                self.assertEqual(self.request(envelope,'artifact')[0],410)
        finally: restarted.shutdown();restarted.server_close();worker.join()

    def test_invalid_ambiguous_empty_and_sensitive_projection(self):
        status,response=self.command('exports.query',{'text':'导出所有资料'})
        self.assertEqual(status,400)
        self.assertIn('queries',response['message'])
        for q in [dict(object='models',fields=['api_key']),dict(object='tasks',fields=['_private_audit']),
                  dict(object='acceptance',fields=['response']),dict(object='models',fields=['base_url'],sql='SELECT *'),
                  dict(object='tasks',fields=['title'],date={'field':'unknown','relative':'this_week'})]:
            status,response=self.command('exports.query',{'queries':[q]})
            self.assertEqual(status,400,response)
        status,response=self.command('exports.query',{'queries':[{'object':'tasks','fields':['id','title']}]})
        self.assertEqual(response['result']['tables'][0]['outcome'],'empty')
        self.tm.save_ai_model('Fictional','https://fictional-user:fictional-pass@example.invalid/v1?key=fictional-hidden#fragment',
                              'fictional-model-secret','fixture')
        status,response=self.command('exports.query',{'queries':[{'object':'models','fields':['name','base_url','has_api_key']}]})
        self.assertEqual(status,200,response)
        self.assertEqual(response['result']['tables'][0]['rows'],[{'name':'Fictional','base_url':'https://example.invalid/v1','has_api_key':True}])

    def test_remaining_public_sources_and_changed_stock_history_use_original_stores(self):
        plan=self.sample()
        idea=self.tm.create_idea('Fictional project idea')
        self.tm.create_project_from_idea(idea['id'],'Fictional project','Purpose','Outcome')
        self.tm.create_maintenance_rule('Fictional maintenance',15,2)
        self.tm.generate_daily_plan(datetime.now(timezone(timedelta(hours=8))))
        self.tm.create_goal('month','2026-12','Fictional goal','Done','qualitative')
        self.tm.save_summary('2026-12-12','Fictional summary')
        # An older module record can contain untrusted model response text.
        self.acceptance.run_ai_check(lambda *args:{'model_id':1,'model_name':'Fictional model','content':'fictional-legacy-secret'},1,'2026-12-12T11:00:00')
        queries=[{'object':'projects','fields':['title','status']},
                 {'object':'maintenance','fields':['title','next_due_date']},
                 {'object':'plans','fields':['date','task_ids'],'date':{'field':'date','relative':'today'}},
                 {'object':'goals','fields':['title','period']},
                 {'object':'summaries','fields':['date','content'],'date':{'field':'date','start':'2026-12-12','end':'2026-12-12'}},
                 {'object':'acceptance','fields':['id','model_name','recorded_at']},
                 {'object':'stock.cycles','fields':['key','cycle_id','realized','profit'],'date':{'field':'period','relative':'this_month'}}]
        status,response=self.command('exports.query',{'queries':queries})
        self.assertEqual(status,200,response)
        self.assertEqual([t['row_count'] for t in response['result']['tables']],[1,1,1,1,1,1,1])
        self.assertNotIn('fictional-legacy-secret',json.dumps(response))
        self.assertEqual(response['result']['tables'][-1]['rows'][0]['realized'],'196.00')
        # The existing correction API replays FIFO; exports read it immediately.
        self.ledger.correct_record(2,{'price':'11'},reason='Fictional correction',actor='fixture')
        status,response=self.command('exports.query',{'queries':[plan['queries'][1]]})
        self.assertEqual(status,200,response)
        self.assertEqual(response['result']['tables'][0]['rows'][0]['realized'],'96.00')

    def test_missing_valuation_stays_incomplete_in_profit_aggregate(self):
        self.ledger.add_funding('deposit','100','2026-01-01T09:00:00',actor='fixture')
        self.ledger.add_buy(exchange='SH',code='600000',quantity=3,price='10',fee='0',reason='Fictional',actor='fixture',occurred_at='2026-01-02T09:30:00')
        q={'object':'stock.profit','fields':['record_id','profit','explanation'],
           'date':{'field':'period','start':'2026-01-01','end':'2026-01-31'},
           'aggregates':[{'op':'sum','field':'profit','as':'total'}]}
        status,response=self.command('exports.query',{'queries':[q]})
        self.assertEqual(status,200,response)
        self.assertEqual(response['result']['tables'][0]['summary'],[{'total':None}])
        self.assertIsNone(response['result']['tables'][0]['rows'][0]['profit'])
