import json
import tempfile
import unittest
from pathlib import Path
from mywellife.stock import StockLedger
from mywellife.xlsx import workbook, read_workbook

class WorkbookImportTest(unittest.TestCase):
    def test_legacy_import_identifiers_never_reappear_in_history_or_reports(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger = StockLedger(Path(folder) / 'stock.sqlite3')
            ledger.add_funding('deposit', '100', '2025-01-01T09:00:00', actor='demo')
            # Recreate the pre-upgrade layout without rewriting any live records.
            old = 'old-preview-fixture'
            source = dict(entry='import', sheet='资金', row=2, batch=old, receipt_id='public-receipt')
            with ledger.connect() as connection:
                row = connection.execute('SELECT payload FROM stock_records WHERE id=1').fetchone()
                original = dict(json.loads(row[0]), source=source)
                connection.execute('UPDATE stock_records SET payload=? WHERE id=1', (json.dumps(original),))
                for event in [
                    dict(operation='import_failed', object_id=old, object_type='workbook',
                         after=dict(batch=old, selected_rows=[{'row': 2}], failure_reason='未补齐')),
                    dict(operation='import', object_id=1, object_type='stock_record',
                         after=dict(original, import_source=source)),
                    dict(operation='correct', object_id=1, object_type='stock_record',
                         before=original, after=original)
                ]:
                    connection.execute('INSERT INTO stock_audit(payload) VALUES (?)', (json.dumps(event),))
            snapshot = ledger.snapshot()
            self.assertNotIn(old, json.dumps(snapshot))
            self.assertNotIn(old, json.dumps(ledger.history()))
            self.assertEqual(snapshot['records'][0]['source']['batch'], 'public-receipt')
            self.assertEqual(snapshot['audit'][-3]['after']['failure_reason'], '未补齐')
            self.assertEqual(snapshot['audit'][-3]['object_id'], ledger.snapshot()['audit'][-3]['object_id'])

    def test_confirmed_same_second_order_controls_fifo_and_corrections(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger=StockLedger(Path(folder)/'stock.sqlite3')
            ledger.add_funding('deposit','10000','2026-01-01T09:00:00',actor='demo')
            sheet='股票成交'
            rows=[ledger.workbook_headers()[sheet],
                ['buy','SH','600000','虚构','2026-01-02T10:00:00','100','10','0','样例','','','2'],
                ['buy','SH','600000','虚构','2026-01-02T10:00:00','100','20','0','样例','','','1']]
            preview=ledger.preview_workbook(workbook({sheet:rows}))
            ledger.confirm_workbook(preview['token'],[dict(sheet=sheet,row=n,order_confirmed=True) for n in (2,3)],actor='demo')
            sale=ledger.add_sell(exchange='SH',code='600000',quantity=100,price='30',fee='0',reason='样例',actor='demo',occurred_at='2026-01-03T10:00:00')
            def realized():
                return next(r for r in ledger.snapshot()['records'] if r['id']==sale['id'])['realized']
            self.assertEqual(realized(),'1000.00')
            ledger.correct_record(3,{'business_order':3},reason='更正券商顺序',actor='demo')
            self.assertEqual(realized(),'2000.00')
            ledger.correct_record(3,{'business_order':1},reason='恢复核实顺序',actor='demo')
            self.assertEqual(realized(),'1000.00')
            with self.assertRaisesRegex(ValueError,'同秒'):
                ledger.correct_record(3,{'business_order':2},reason='重复次序应拒绝',actor='demo')
            self.assertEqual(realized(),'1000.00')

    def test_cross_sheet_batch_repairs_and_atomic_confirmation(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger=StockLedger(Path(folder)/'stock.sqlite3')
            sheets={s:[headers] for s,headers in ledger.workbook_headers().items()}
            sheets['资金'].append(['deposit','5000','2026-12-01T09:00:00','','',''])
            sheets['股票成交'].append(['buy','SH','600000','虚构','2026-12-01T09:30','100','10','2','样例理由','','',''])
            raw=workbook(sheets)
            preview=ledger.preview_workbook(raw)
            selected=[{'sheet':'资金','row':2},{'sheet':'股票成交','row':2}]
            with self.assertRaisesRegex(ValueError,'股票成交.*2'):
                ledger.confirm_workbook(preview['token'],selected,actor='demo')
            self.assertEqual(ledger.snapshot()['records'],[])
            selected[1]['updates']={'occurred_at':'2026-12-01T09:30:00'}
            self.assertEqual(ledger.confirm_workbook(preview['token'],selected,actor='demo')['saved'],2)
            self.assertEqual(ledger.snapshot()['cash'],'3998.00')
            with self.assertRaisesRegex(ValueError,'已处理'):ledger.preview_workbook(raw)
            self.assertEqual(len(read_workbook(ledger.workbook_template())),6)

    def test_six_sheets_share_replay_and_provenance(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger=StockLedger(Path(folder)/'stock.sqlite3')
            sheets={s:[headers] for s,headers in ledger.workbook_headers().items()}
            sheets['股票成交'].append(['buy','SH','600000','虚构','2026-12-01T09:30:00','100','10','2','样例理由','fake-trade','',''])
            sheets['资金'].append(['deposit','5000','2026-12-01T09:00:00','fake-funding','',''])
            sheets['股息'].append(['dividend','SH','600000','虚构','2026-12-03T09:00:00','20','2026-12-01','','fake-dividend','',''])
            sheets['红股'].append(['SH','600000','虚构','2026-12-04T09:00:00','10','2026-12-01','','','fake-bonus','',''])
            sheets['逆回购'].append(['repo','204001','2026-12-05T09:00:00','1','1000','1','样例理由','','','','fake-repo','synthetic-confirmation','',''])
            sheets['日K'].append(['SH','600000','虚构','2026-12-05','10','12','9','11','1000'])
            preview=ledger.preview_workbook(workbook(sheets))
            self.assertTrue(all(not r['error'] for r in preview['rows']),preview)
            selected=[{'sheet':r['sheet'],'row':r['row']} for r in preview['rows']]
            ledger=StockLedger(Path(folder)/'stock.sqlite3')
            before=ledger.snapshot()
            failed=[dict(r,updates={'high':'8'}) if r['sheet']=='日K' else r for r in selected]
            with self.assertRaisesRegex(ValueError,'日K'):
                ledger.confirm_workbook(preview['token'],failed,actor='demo',platform='feishu')
            after_failure=ledger.snapshot()
            failed_event = after_failure['audit'][-1]
            self.assertEqual(failed_event['operation'], 'import_failed')
            self.assertRegex(failed_event['object_id'], r'^failed-\d+$')
            self.assertNotIn(preview['token'], json.dumps(after_failure))
            for key in ('cash','holdings','daily_bars','records','market_value','repo_occupied'):
                self.assertEqual(after_failure[key],before[key])
            self.assertEqual(ledger.period_profit('month','2026-12-10')['total']['profit'],'0.00')
            # Public preview remains usable: failure neither processes the file nor changes its input.
            again=ledger.preview_workbook(workbook(sheets))
            self.assertEqual(again['rows'],preview['rows'])
            selected=[dict(r,updates={'close':'12'}) if r['sheet']=='日K' else r for r in selected]
            ledger.confirm_workbook(preview['token'],selected,actor='demo',platform='feishu')
            state=ledger.snapshot()
            self.assertEqual((state['cash'],state['repo_occupied'],state['market_value'],state['total_assets']),('3017.00','1000.00','1320.00','5337.00'))
            self.assertEqual(state['holdings'][0]['quantity'],110)
            imported=[a for a in state['audit'] if a['operation']=='import']
            self.assertEqual(len(imported),6)
            self.assertEqual({a['after']['import_source']['sheet'] for a in imported},set(sheets))
            self.assertTrue(all(a['platform']=='feishu' and a['after']['import_source']['row']==2 for a in imported))
            self.assertTrue(all(a['before'] is None for a in imported))
            bar_source=next(a['after']['import_source'] for a in imported if a['after']['import_source']['sheet']=='日K')
            self.assertEqual((bar_source['input']['close'],bar_source['updates'],bar_source['processed_fields']['close']),('11',{'close':'12'},'12'))
            self.assertEqual(bar_source['batch'],bar_source['receipt_id'])
            self.assertNotIn(preview['token'], json.dumps(state))
            self.assertNotIn(preview['token'], json.dumps(ledger.history()))
            report=ledger.period_profit('month','2026-12-10')
            self.assertEqual((report['total']['profit'],report['total']['closing_unrealized'],report['total']['net_dividend']),('338.00','318.00','20.00'))
            self.assertEqual(report['repo_net_income'],'-1.00')
            for dimension in ('stocks','cycles','trades'):
                from decimal import Decimal
                self.assertEqual(sum(Decimal(r['profit']) for r in report[dimension]),Decimal('338.00'))
            self.assertEqual(StockLedger(ledger.path).period_profit('month','2026-12-10'),report)
            with self.assertRaisesRegex(ValueError,'已处理'):ledger.confirm_workbook(preview['token'],selected,actor='demo')

    def test_historical_reason_order_and_second_legitimate_fill(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger=StockLedger(Path(folder)/'stock.sqlite3')
            sheets={s:[headers] for s,headers in ledger.workbook_headers().items()}
            sheets['资金'].append(['deposit','5000','2026-12-01','','','1'])
            sheets['股票成交'] += [['buy','SH','600000','虚构','2026-12-01T09:30:00','100','10','0','','','','2'],['buy','SH','600000','虚构','2026-12-01T09:31:00','100','10','0','样例理由','','','3']]
            preview=ledger.preview_workbook(workbook(sheets))
            selected=[{'sheet':r['sheet'],'row':r['row'],'order_confirmed':True} for r in preview['rows']]
            with self.assertRaisesRegex(ValueError,'历史'):ledger.confirm_workbook(preview['token'],selected,actor='demo')
            selected[0]['historical_reason_confirmed']=True
            ledger.confirm_workbook(preview['token'],selected,actor='demo')
            state=ledger.snapshot()
            self.assertEqual(state['cash'],'3000.00')
            self.assertEqual(state['records'][0]['occurred_at'],'2026-12-01')
            self.assertEqual(state['holdings'][0]['quantity'],200)
            self.assertTrue(preview['rows'][1]['warnings'])

    def test_duplicate_identity_new_reason_and_invalid_bar_keep_batch(self):
        from datetime import datetime
        with tempfile.TemporaryDirectory() as folder:
            ledger=StockLedger(Path(folder)/'stock.sqlite3')
            ledger.add_funding('deposit','5000','2026-01-01T09:00:00',actor='demo')
            ledger.add_buy(exchange='SH',code='600000',quantity=100,price='10',fee='0',reason='样例理由',occurred_at='2026-01-01T09:30:00',broker_id='synthetic-broker-1',actor='demo')
            ledger.correct_record(2,{'broker_id':'synthetic-broker-2'},reason='虚构更正',actor='demo')
            headers=ledger.workbook_headers()
            row=['buy','SH','600000','虚构','2026-02-01T09:30:00','100','10','0','样例理由','synthetic-broker-1','','']
            preview=ledger.preview_workbook(workbook({'股票成交':[headers['股票成交'],row]}))
            with self.assertRaisesRegex(ValueError,'券商'):ledger.confirm_workbook(preview['token'],[dict(sheet='股票成交',row=2)],actor='demo')
            row[9]='';row[4]=datetime.now().date().isoformat()+'T09:30:00';row[8]=''
            preview=ledger.preview_workbook(workbook({'股票成交':[headers['股票成交'],row]}))
            with self.assertRaisesRegex(ValueError,'新成交'):ledger.confirm_workbook(preview['token'],[dict(sheet='股票成交',row=2,historical_reason_confirmed=True)],actor='demo')
            sheets={'资金':[headers['资金'],['deposit','100','2026-02-02T09:00:00','','','']], '日K':[headers['日K'],['SH','600000','虚构','2026-02-02','10','8','9','10','1']]}
            preview=ledger.preview_workbook(workbook(sheets))
            with self.assertRaisesRegex(ValueError,'日K.*2'):ledger.confirm_workbook(preview['token'],[dict(sheet='资金',row=2),dict(sheet='日K',row=2)],actor='demo')
            self.assertEqual(ledger.snapshot()['cash'],'4000.00')
            self.assertEqual(ledger.snapshot()['daily_bars'],[])
            ledger.confirm_workbook(preview['token'],[dict(sheet='资金',row=2),dict(sheet='日K',row=2,updates={'high':'12'})],actor='demo')
            self.assertEqual(ledger.snapshot()['cash'],'4100.00')

    def test_real_http_workbook_upload_authentication_and_confirmation(self):
        import http.cookiejar
        import json
        import threading
        import urllib.request
        import urllib.error
        from mywellife.app import Account, create_server
        with tempfile.TemporaryDirectory() as folder:
            server=create_server(port=0,base_path='/life/',account=Account('demo','synthetic-import-password'),data_file=Path(folder)/'tasks.json')
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def call(path,data=None,raw=False,csrf=''):
                req=urllib.request.Request(f'http://127.0.0.1:{server.server_port}/life/api/'+path,data=data if raw else None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/octet-stream' if raw else 'application/json','X-CSRF-Token':csrf})
                try: response=client.open(req)
                except urllib.error.HTTPError as error: response=error
                with response:return response.status,response.read()
            try:
                self.assertEqual(call('stock/template')[0],401)
                csrf=json.loads(call('session')[1])['csrf_token']
                call('login',dict(username='demo',password='synthetic-import-password',csrf_token=csrf))
                csrf=json.loads(call('session')[1])['csrf_token']
                status,template=call('stock/template');self.assertEqual(status,200)
                self.assertEqual(len(read_workbook(template)),6)
                headers=StockLedger.workbook_headers()
                raw=workbook({'资金':[headers['资金'],['deposit','2000','2026-01-01T09:00:00','','','']],
                    '股票成交':[headers['股票成交'],['buy','SH','600000','虚构','2026-01-02T09:30:00','100','10','2','虚构理由','','','']],
                    '日K':[headers['日K'],['SH','600000','虚构','2026-01-31','12','12','12','12','100']]})
                self.assertEqual(call('stock/workbook-preview',raw,True)[0],403)
                status,body=call('stock/workbook-preview',raw,True,csrf);self.assertEqual(status,200)
                token=json.loads(body)['token']
                data=dict(token=token,rows=[dict(sheet=s,row=2) for s in ('资金','股票成交','日K')],csrf_token=csrf)
                status, confirmation = call('stock/workbook-confirm',data)
                self.assertEqual(status,200)
                self.assertNotIn(token.encode(), confirmation)
                snapshot=json.loads(call('stock?date=2026-01-31')[1])
                report=json.loads(call('stock/profit?period=month&anchor=2026-01-15')[1])
                self.assertEqual((snapshot['cash'],snapshot['market_value'],snapshot['total_assets']),('998.00','1200.00','2198.00'))
                self.assertEqual((report['total']['profit'],report['total']['closing_unrealized']),('198.00','198.00'))
                self.assertEqual(call('stock/workbook-confirm',data)[0],400)
                self.assertNotIn(token.encode(), call('stock')[1])
            finally:server.shutdown();server.server_close();thread.join()

    def test_same_batch_repo_return_uses_explicit_sheet_row_reference(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger=StockLedger(Path(folder)/'stock.sqlite3')
            headers=ledger.workbook_headers()
            sheets={'资金':[headers['资金'],['转入','20000','2026-12-01T09:00:00','','','']], '逆回购':[headers['逆回购'],['成交','204001','2026-12-01T10:00:00','1','10000','1','虚构理由','','','','synthetic-repo','synthetic-open','',''],['回款','','2026-12-02T10:00:00','','','','','','10002','2','','synthetic-return','','']]}
            preview=ledger.preview_workbook(workbook(sheets))
            selected=[dict(sheet='资金',row=2),dict(sheet='逆回购',row=2),dict(sheet='逆回购',row=3,updates={'repo_reference':'本表行:2'})]
            ledger.confirm_workbook(preview['token'],selected,actor='demo')
            self.assertEqual(ledger.snapshot()['cash'],'20001.00')
            self.assertEqual(ledger.snapshot()['repo_occupied'],'0.00')
            self.assertEqual(ledger.snapshot()['repo_net_income'],'1.00')

    def test_repo_reference_is_explicit_selected_and_unambiguous(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger=StockLedger(Path(folder)/'stock.sqlite3')
            headers=ledger.workbook_headers()
            rows=[headers['逆回购'],['成交','204001','2026-12-01T10:00:00','1','10000','1','虚构理由','','','','synthetic-repo','synthetic-open','',''],['回款','','2026-12-02T10:00:00','','','','','','10002','2','','synthetic-return','','']]
            raw=workbook({'资金':[headers['资金'],['转入','20000','2026-12-01T09:00:00','','','']],'逆回购':rows})
            preview=ledger.preview_workbook(raw)
            for reference,selected_repo in [('本表行:99',True),('本表行:2',False),('券商流水:unknown',True),('10000',True)]:
                selected=[dict(sheet='资金',row=2),dict(sheet='逆回购',row=3,updates={'repo_reference':reference})]
                if selected_repo:selected.append(dict(sheet='逆回购',row=2))
                with self.subTest(reference=reference,selected_repo=selected_repo),self.assertRaisesRegex(ValueError,'逆回购 第3行'):ledger.confirm_workbook(preview['token'],selected,actor='demo')
                self.assertEqual(ledger.snapshot()['records'],[])
            selected=[dict(sheet='资金',row=2),dict(sheet='逆回购',row=3,updates={'repo_reference':'券商流水:synthetic-repo'}),dict(sheet='逆回购',row=2)]
            ledger.confirm_workbook(preview['token'],selected,actor='demo')
            self.assertEqual(ledger.snapshot()['cash'],'20001.00')

    def test_workbook_limits_apply_across_six_sheets(self):
        from io import BytesIO
        from zipfile import ZipFile,ZIP_DEFLATED
        from mywellife.xlsx import read_workbook
        headers=StockLedger.workbook_headers()
        with self.assertRaisesRegex(ValueError,'10000'):workbook({'资金':[headers['资金']]+[['转入','1','2026-01-01','','','']]*5001,'股票成交':[headers['股票成交']]+[['买入']]*5000})
        raw=workbook({s:[h] for s,h in headers.items()})
        output=BytesIO()
        with ZipFile(BytesIO(raw)) as source,ZipFile(output,'w',ZIP_DEFLATED) as target:
            for item in source.infolist():
                data=source.read(item.filename)
                if item.filename=='xl/worksheets/sheet1.xml':data=data.replace(b'</sheetData>',b'<row r="10002"><c r="A10002" t="inlineStr"><is><t>bad</t></is></c></row></sheetData>')
                target.writestr(item.filename,data)
        with self.assertRaises(ValueError):read_workbook(output.getvalue())
