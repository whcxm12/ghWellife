"""Trusted HTTP workbook transport using fictional identities and six-sheet data."""
import json
import urllib.request
import urllib.error
import unittest
import test_feishu_stock as stock_fixture
from mywellife.xlsx import workbook

class ImportHTTPTests(unittest.TestCase):
    setUp = stock_fixture.StockHTTPTests.setUp
    tearDown = stock_fixture.StockHTTPTests.tearDown
    command = stock_fixture.StockHTTPTests.command
    def upload(self, body, message='fictional-upload', **identity):
        headers={'Authorization':'Bearer '+self.config.bridge_token,'Content-Type':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            'X-Feishu-Message-Id':message,'X-Feishu-Sender-Id':'fictional-owner','X-Feishu-Chat-Id':'fictional-dm','X-Feishu-Chat-Type':'p2p'}
        headers.update(identity)
        req=urllib.request.Request(f'http://127.0.0.1:{self.server.server_port}/mywellife/api/feishu/workbook',body,headers)
        try: response=urllib.request.urlopen(req)
        except urllib.error.HTTPError as error: response=error
        with response: return response.status,json.loads(response.read())

    def sample(self):
        sheets={s:[headers] for s,headers in self.ledger.workbook_headers().items()}
        sheets['资金'].append(['deposit','5000','2026-01-01T09:00:00','','',''])
        sheets['股票成交'].append(['buy','SH','600000','Fictional','2026-01-01T09:30','100','10','2','Fixture reason','','',''])
        return workbook(sheets)

    def test_upload_repair_frozen_confirmation_and_provenance(self):
        # Reserializing the workbook can change ZIP timestamps and thus file identity.
        original=self.sample()
        status, upload=self.upload(original)
        self.assertEqual(status,200,upload)
        self.assertEqual(len(upload['preview']['headers']),6)
        self.assertTrue(upload['preview']['rows'][0]['error'])
        rows=[{'sheet':r['sheet'],'row':r['row']} for r in upload['preview']['rows']]
        rows[0]['updates']={'occurred_at':'2026-01-01T09:30:07'}
        status, preview=self.command('import.workbook',{'upload_id':upload['upload_id'],'rows':rows})
        self.assertEqual(status,200,preview)
        self.assertEqual(self.ledger.snapshot()['cash'],'0.00')
        self.assertEqual(len(preview['preview']['normalized_rows']),2)
        status,saved=self.command(confirm=preview['preview_id'])
        self.assertEqual(status,200,saved)
        self.assertEqual(self.ledger.snapshot()['cash'],'3998.00')
        self.assertEqual(self.upload(original,message='fictional-repeat')[0],400)
        events=[e for e in self.ledger.snapshot()['audit'] if e['operation']=='import']
        self.assertEqual({e['source_reference'] for e in events},{'fictional-upload'})
        self.assertTrue(all(e['platform']=='feishu' and e['after']['import_source']['row']==2 for e in events))


    def restart(self, config=None):
        from mywellife.app import Account,create_server
        import threading
        self.server.shutdown(); self.server.server_close(); self.worker.join()
        self.config=config or self.config
        self.server=create_server(port=0,account=Account('fixture','synthetic-browser-only'),data_file=self.path,feishu_config=self.config)
        self.worker=threading.Thread(target=self.server.serve_forever,daemon=True); self.worker.start()
        self.ledger=self.server.RequestHandlerClass.stock_module.ledger
        self.tm=self.server.RequestHandlerClass.task_management

    def test_failed_batch_preserved_restart_stale_and_receipt_recovery(self):
        status,upload=self.upload(self.sample())
        rows=[{'sheet':r['sheet'],'row':r['row']} for r in upload['preview']['rows']]
        status,error=self.command('import.workbook',{'upload_id':upload['upload_id'],'rows':rows})
        self.assertEqual(status,400,error)
        self.assertIn('股票成交',error['message'])
        self.assertEqual(self.ledger.snapshot()['records'],[])
        self.restart()
        stored=self.command('import.workbook.query',{'upload_id':upload['upload_id']})[1]['result']
        self.assertEqual(stored['preview'],upload['preview'])
        rows[0]['updates']={'occurred_at':'2026-01-01T09:30:07'}
        status,preview=self.command('import.workbook',{'upload_id':upload['upload_id'],'rows':rows})
        self.assertEqual(status,200,preview)
        self.restart()
        self.assertEqual(self.command(confirm=preview['preview_id'])[0],200)
        self.assertEqual(self.ledger.snapshot()['cash'],'3998.00')

    def test_committed_sqlite_retry_after_json_failure_restart(self):
        upload=self.upload(self.sample())[1]
        rows=[dict(sheet=r['sheet'],row=r['row']) for r in upload['preview']['rows']]
        rows[0]['updates']={'occurred_at':'2026-01-01T09:30:07'}
        preview=self.command('import.workbook',{'upload_id':upload['upload_id'],'rows':rows})[1]
        blocker=self.path.with_suffix('.json.tmp'); blocker.mkdir()
        try: self.assertEqual(self.command(confirm=preview['preview_id'])[0],503)
        finally: blocker.rmdir()
        self.assertEqual(self.ledger.snapshot()['cash'],'3998.00')
        self.restart()
        status,result=self.command(confirm=preview['preview_id'])
        self.assertEqual(status,200,result)
        self.assertEqual(result['result']['saved'],2)
        self.assertEqual(self.ledger.snapshot()['cash'],'3998.00')
        self.assertEqual(len(self.ledger.snapshot()['records']),2)
        self.assertEqual(self.command(confirm=preview['preview_id'])[0],200)

    def test_identity_binding_and_rejected_attachment_before_decode(self):
        upload=self.upload(self.sample())[1]
        for headers in ({'X-Feishu-Chat-Type':'group'},{'X-Feishu-Sender-Id':'fictional-stranger'},{'X-Feishu-Chat-Id':'fictional-other'}):
            self.assertEqual(self.upload(b'not-an-xlsx',**headers)[0],403)
        self.assertEqual(self.upload(b'x',Authorization='Bearer fictional-invalid')[0],401)
        self.assertEqual(self.upload(b'x',**{'Content-Length':str(4*1024*1024+1)})[0],400)
        self.assertEqual(self.command('import.workbook.query',{'upload_id':upload['upload_id']},chat_type='group')[0],403)
        from mywellife.feishu import FeishuConfig
        changed=FeishuConfig(self.config.bridge_token,'fictional-rebound-owner',self.config.chat_id)
        self.restart(changed)
        self.assertEqual(self.command('import.workbook.query',{'upload_id':upload['upload_id']},sender_id=changed.sender_id)[0],404)
        self.assertEqual(self.ledger.snapshot()['records'],[])

    def raw_command(self, data):
        request=urllib.request.Request(f'http://127.0.0.1:{self.server.server_port}/mywellife/api/feishu/command',json.dumps(data).encode(),{'Content-Type':'application/json','Authorization':'Bearer '+self.config.bridge_token})
        try: response=urllib.request.urlopen(request)
        except urllib.error.HTTPError as error: response=error
        with response: return response.status,json.loads(response.read())

    def test_six_sheets_same_batch_repo_reference_and_web_parity(self):
        from mywellife.stock import StockLedger
        from pathlib import Path
        sheets={s:[h] for s,h in self.ledger.workbook_headers().items()}
        sheets['资金'].append(['deposit','5000','2026-01-01T09:00:00','','',''])
        sheets['股票成交'].append(['buy','SH','600000','Fictional','2026-01-01T09:30:00','100','10','2','','synthetic-trade','',''])
        sheets['股息'].append(['dividend','SH','600000','Fictional','2026-01-03T09:00:00','20','2026-01-01','','synthetic-dividend','',''])
        sheets['红股'].append(['SH','600000','Fictional','2026-01-04T09:00:00','10','2026-01-01','','','synthetic-bonus','',''])
        sheets['逆回购'].append(['repo','204001','2026-01-05T09:00:00','1','1000','1','Fixture reason','','','','synthetic-repo','synthetic-confirmation','','',''])
        sheets['逆回购'].append(['repo_return','','2026-01-06T09:00:00','','','','','','1002','2','','synthetic-return','','','本表行:2'])
        sheets['日K'].append(['SH','600000','Fictional','2026-01-06','10','12','9','11','1000'])
        body=workbook(sheets)
        upload=self.upload(body)[1]
        rows=[dict(sheet=r['sheet'],row=r['row']) for r in upload['preview']['rows']]
        # Historical empty reason must be confirmed for this individual trade.
        self.assertEqual(self.command('import.workbook',{'upload_id':upload['upload_id'],'rows':rows})[0],400)
        rows[0]['historical_reason_confirmed']=True
        status,preview=self.command('import.workbook',{'upload_id':upload['upload_id'],'rows':rows})
        self.assertEqual(status,200,preview)
        self.assertEqual(len(preview['preview']['normalized_rows']),7)
        repo_return=next(r['record'] for r in preview['preview']['normalized_rows'] if r['record'].get('kind')=='repo_return')
        self.assertGreater(repo_return['repo_id'],0)
        status,result=self.command(confirm=preview['preview_id'])
        self.assertEqual(status,200,result)
        self.assertEqual(result['result']['saved'],7)
        state=self.command('stock.query')[1]['result']['snapshot']
        self.assertEqual((state['cash'],state['repo_occupied'],state['total_assets']),('4019.00','0.00','5229.00'))
        web=StockLedger(Path(self.folder.name)/'web-parity.sqlite3')
        other=web.preview_workbook(body)
        web.confirm_workbook(other['token'],rows,actor='fixture',platform='web')
        for key in ('cash','repo_occupied','market_value','total_assets','profit'):
            self.assertEqual(state.get(key),web.snapshot().get(key))
        self.assertEqual(self.ledger.period_profit('month','2026-01-10'),web.period_profit('month','2026-01-10'))
        self.assertEqual({e['after']['import_source']['sheet'] for e in state['audit'] if e['operation']=='import'},set(sheets))
        self.assertEqual(self.upload(body,message='fictional-second-upload')[0],400)
        self.assertTrue(all(e['source_reference']=='fictional-upload' for e in state['audit'] if e['operation']=='import'))

    def test_confirmation_rejects_extra_payload_and_stale_web_changes(self):
        upload=self.upload(self.sample())[1]
        rows=[dict(sheet=r['sheet'],row=r['row']) for r in upload['preview']['rows']]
        rows[0]['updates']={'occurred_at':'2026-01-01T09:30:07'}
        p={'upload_id':upload['upload_id'],'rows':rows}
        preview=self.command('import.workbook',p)[1]
        forged=dict(request_id='fictional-extra-confirm',sender_id='fictional-owner',chat_id='fictional-dm',chat_type='p2p',confirm=preview['preview_id'],payload={'rows':[]})
        self.assertEqual(self.raw_command(forged)[0],400)
        self.ledger.add_funding('deposit','10','2025-12-31T09:00:00',actor='fixture')
        self.assertEqual(self.command(confirm=preview['preview_id'])[0],409)
        self.assertEqual(self.ledger.snapshot()['cash'],'10.00')
        again=self.command('import.workbook',p)[1]
        self.assertEqual(self.command(confirm=again['preview_id'])[0],200)
        self.assertEqual(self.ledger.snapshot()['cash'],'4008.00')

    def test_selection_only_imports_displayed_rows_and_new_reason_is_required(self):
        from datetime import datetime
        from mywellife.stock import BEIJING
        sheets={s:[h] for s,h in self.ledger.workbook_headers().items()}
        today=datetime.now(BEIJING).date().isoformat()
        sheets['资金'].append(['deposit','5000',today+'T09:00:00','','',''])
        sheets['股票成交'].append(['buy','SH','600000','Fictional',today+'T09:30:07','100','10','2','','','',''])
        body=workbook(sheets)
        upload=self.upload(body)[1]
        self.assertEqual(self.upload(body)[1]['upload_id'],upload['upload_id'])
        self.assertEqual(self.upload(self.sample())[0],409)
        rows=[dict(sheet=r['sheet'],row=r['row'],historical_reason_confirmed=True) for r in upload['preview']['rows']]
        self.assertEqual(self.command('import.workbook',{'upload_id':upload['upload_id'],'rows':rows})[0],400)
        rows=[dict(sheet='资金',row=2)]
        preview=self.command('import.workbook',{'upload_id':upload['upload_id'],'rows':rows})[1]
        self.assertEqual(len(preview['preview']['normalized_rows']),1)
        self.assertEqual(preview['preview']['normalized_rows'][0]['sheet'],'资金')
        self.assertEqual(self.command(confirm=preview['preview_id'])[0],200)
        self.assertEqual(len(self.ledger.snapshot()['records']),1)
        self.assertEqual(self.ledger.snapshot()['cash'],'5000.00')
        self.assertEqual(self.upload(body,message='fictional-remainder')[0],400)
