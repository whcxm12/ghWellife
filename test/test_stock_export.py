import tempfile
import unittest
from pathlib import Path
from mywellife.stock import StockLedger
from mywellife.xlsx import read_workbook

class StockExportTest(unittest.TestCase):
    def test_workbook_wraps_long_explanations_and_preserves_literal_dates_codes(self):
        from io import BytesIO
        from zipfile import ZipFile
        from xml.etree import ElementTree as ET
        from mywellife.xlsx import workbook, NS
        rows=[['实际发生时间（北京时间）','股票代码','说明'],['2026-01-02T09:30:07','000001','长说明'*100]]
        body=workbook({'样例':rows})
        self.assertEqual([row for _,row in read_workbook(body)['样例']],rows)
        with ZipFile(BytesIO(body)) as archive:
            styles=ET.fromstring(archive.read('xl/styles.xml'))
            self.assertTrue(any(a.get('wrapText')=='1' for a in styles.iter(NS+'alignment')))
            sheet=ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
            self.assertTrue(all(c.get('t')=='inlineStr' for c in sheet.iter(NS+'c')))

    def test_workbook_only_warns_for_applicable_missing_valuation(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger=StockLedger(Path(folder)/'stock.sqlite3')
            ledger.add_funding('deposit','5000','2026-01-01T09:00:00',actor='demo')
            common=dict(exchange='SH',code='600000',reason='样例',actor='demo',fee='0')
            ledger.add_buy(**common,quantity=200,price='10',occurred_at='2026-01-02T09:30:00')
            ledger.add_sell(**common,quantity=100,price='12',occurred_at='2026-01-03T09:30:00')
            sheets=read_workbook(ledger.export_workbook({'end':'2026-01-31'},actor='demo'))
            rows=[r for _,r in sheets['业务记录']]
            column=rows[0].index('剩余浮动盈亏')
            self.assertEqual([r[column] for r in rows[1:]],['','估值不完整',''])
            self.assertEqual(rows[2][rows[0].index('估值价格日期')],'')

    def test_current_filtered_workbook_matches_public_cost_and_range(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger=StockLedger(Path(folder)/'stock.sqlite3')
            ledger.add_funding('deposit','5000','2026-01-01T09:00:00',actor='demo')
            common=dict(exchange='SH',code='600000',quantity=100,reason='虚构',actor='demo')
            ledger.add_buy(**common,price='10',fee='2',occurred_at='2026-01-02T09:30:00')
            ledger.add_sell(**common,price='12',fee='2',occurred_at='2026-02-02T09:30:00')
            filters=dict(stock='SH600000',cycle_id=2,start='2026-02-01',end='2026-02-28',kind='sell')
            view=ledger.export_view(filters)
            self.assertEqual([r['id'] for r in view['records']],[3])
            self.assertEqual(view['records'][0]['cost'],'1002.00')
            self.assertEqual(view['profit']['profit'],'196.00')
            sheets=read_workbook(ledger.export_workbook(filters,actor='demo'))
            self.assertEqual(len(sheets['业务记录']),2)
            self.assertIn('1002.00',sheets['业务记录'][1][1])
            self.assertEqual(ledger.snapshot()['audit'][-1]['after']['record_ids'],[3])


    def test_http_export_requires_login_csrf_and_returns_same_filtered_rows(self):
        import http.cookiejar, json, threading, urllib.request, urllib.error
        from mywellife.app import Account, create_server
        with tempfile.TemporaryDirectory() as folder:
            server=create_server(port=0,base_path='/nested/life/',account=Account('demo','fictional-test-password'),data_file=Path(folder)/'tasks.json')
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def request(path,data=None):
                req=urllib.request.Request(f'http://127.0.0.1:{server.server_port}/nested/life/api/'+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
                try: response=client.open(req)
                except urllib.error.HTTPError as error: response=error
                with response: return response.status,response.read(),response.headers
            try:
                self.assertEqual(request('stock/export-view')[0],401)
                self.assertEqual(request('stock/export',{})[0],401)
                token=json.loads(request('session')[1])['csrf_token']
                request('login',dict(username='demo',password='fictional-test-password',csrf_token=token))
                token=json.loads(request('session')[1])['csrf_token']
                self.assertEqual(request('stock/export',dict(filters={}))[0],403)
                code,body,headers=request('stock/export',dict(filters=dict(start='2026-01-01',end='2026-02-01',kind='trade'),csrf_token=token))
                self.assertEqual(code,200)
                self.assertIn('attachment',headers['Content-Disposition'])
                sheets=read_workbook(body)
                self.assertEqual(len(sheets['业务记录']),1)
                self.assertEqual(request('stock/export-view?start=2026-02-01&end=2026-01-01')[0],400)
                self.assertEqual(request('stock/export',dict(filters=dict(kind='audit'),csrf_token=token))[0],400)
            finally:
                server.shutdown();server.server_close();thread.join()


    def test_bonus_rights_and_holding_cycles_each_include_cash_without_duplicate_rows(self):
        from mywellife.xlsx import workbook
        with tempfile.TemporaryDirectory() as folder:
            ledger=StockLedger(Path(folder)/'stock.sqlite3')
            ledger.add_funding('deposit','5000','2026-01-01T09:00:00',actor='demo')
            common=dict(exchange='SH',code='600000',actor='demo')
            ledger.add_buy(**common,quantity=100,price='10',fee='0',reason='虚构',occurred_at='2026-01-02T09:30:00')
            ledger.add_sell(**common,quantity=100,price='11',fee='0',reason='虚构',occurred_at='2026-01-20T09:30:00')
            ledger.add_bonus_shares(**common,quantity=10,record_date='2026-01-10',occurred_at='2026-02-02T09:00:00')
            ledger.add_dividend(**common,amount='20',record_date='2026-01-10',occurred_at='2026-02-03T09:00:00')
            filters=dict(stock='SH600000',start='2026-02-01',end='2026-02-28')
            self.assertIsNone(ledger.export_view(filters)['profit']['profit'])
            preview=ledger.preview_daily_bars(workbook({'日K':[ledger.daily_bar_headers(),['SH','600000','虚构','2026-02-28','11','11','11','11','100']]}))
            ledger.confirm_daily_bars(preview['token'],[2],actor='demo')
            detail=ledger.export_view(filters|{'kind':'position'})
            self.assertEqual([row['id'] for row in detail['records']],[4,5])
            self.assertEqual(detail['profit']['profit'],'130.00')
            self.assertEqual(detail['daily_bars'],[])
            self.assertEqual(len(ledger.export_view(filters|{'kind':'daily_bar'})['daily_bars']),1)
            rights=ledger.export_view(filters|{'cycle_id':2})
            holding=ledger.export_view(filters|{'cycle_id':4})
            self.assertEqual([r['id'] for r in rights['records']],[4,5])
            self.assertEqual([r['id'] for r in holding['records']],[4])
            self.assertEqual(rights['profit']['profit'],'130.00')
            self.assertEqual(holding['profit']['profit'],'110.00')
            self.assertEqual(ledger.export_view(filters)['profit']['profit'],'130.00')
            self.assertEqual(ledger.export_view(filters|{'kind':'bonus'})['profit']['profit'],'110.00')
            self.assertIn('2026-02-28',holding['contributions'][0]['closing_prices_text'])

    def test_profit_total_keeps_full_precision_across_fractional_fifo_matches(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger=StockLedger(Path(folder)/'stock.sqlite3')
            ledger.add_funding('deposit','100','2026-01-01T09:00:00',actor='demo')
            common=dict(exchange='SH',code='600000',reason='虚构',actor='demo')
            ledger.add_buy(**common,quantity=3,price='10',fee='0.01',occurred_at='2026-01-02T09:30:00')
            ledger.add_sell(**common,quantity=1,price='10.01',fee='0',occurred_at='2026-02-02T09:30:00')
            ledger.add_sell(**common,quantity=1,price='10.01',fee='0',occurred_at='2026-02-03T09:30:00')
            result=ledger.export_view(dict(start='2026-02-01',end='2026-02-28',kind='sell'))
            self.assertEqual(result['profit']['profit'],'0.01')

    def test_imported_effective_history_corrections_void_restore_flow_to_export(self):
        from mywellife.xlsx import workbook
        with tempfile.TemporaryDirectory() as folder:
            ledger=StockLedger(Path(folder)/'stock.sqlite3')
            sheets={s:[headers] for s,headers in ledger.workbook_headers().items()}
            sheets['资金'].append(['deposit','5000','2026-01-01T09:00:00','','',''])
            sheets['股票成交'] += [['buy','SH','600000','虚构','2026-01-02T09:30:00','100','10','2','虚构理由','','',''],['sell','SH','600000','虚构','2026-01-03T09:30:00','100','12','2','虚构理由','','','']]
            preview=ledger.preview_workbook(workbook(sheets))
            ledger.confirm_workbook(preview['token'],[dict(sheet=r['sheet'],row=r['row']) for r in sorted(preview['rows'],key=lambda r:0 if r['sheet']=='资金' else 1)],actor='demo')
            filters=dict(stock='SH600000',start='2026-01-01',end='2026-01-31',kind='trade')
            self.assertEqual(ledger.export_view(filters)['profit']['profit'],'196.00')
            ledger.correct_record(2,{'price':'11'},reason='虚构核对',actor='demo')
            self.assertEqual(ledger.export_view(filters)['records'][1]['cost'],'1102.00')
            self.assertEqual(ledger.export_view(filters)['profit']['profit'],'96.00')
            ledger.void_record(3,reason='虚构作废',actor='demo')
            self.assertEqual([r['id'] for r in ledger.export_view(filters)['records']],[2])
            self.assertIsNone(ledger.export_view(filters)['profit']['profit'])
            ledger.restore_record(3,reason='虚构恢复',actor='demo')
            sheets=read_workbook(ledger.export_workbook(filters,actor='demo',platform='feishu'))
            self.assertEqual(len(sheets['业务记录']),3)
            self.assertIn('96.00',sheets['区间盈亏'][1][1])
            self.assertNotIn('import_source',str(sheets))
            self.assertNotIn('recovery',str(sheets))
            self.assertEqual(ledger.snapshot()['audit'][-1]['platform'],'feishu')

    def test_historical_record_dto_and_literal_cells_exclude_future_sale_and_internal_source(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger=StockLedger(Path(folder)/'stock.sqlite3')
            ledger.add_funding('deposit','5000','2026-01-01T09:00:00',actor='demo')
            common=dict(exchange='SZ',code='000001',quantity=100,actor='demo')
            ledger.add_buy(**common,price='10',fee='2',reason='=1+1',occurred_at='2026-01-02T09:30:00')
            ledger.add_sell(**common,price='12',fee='2',reason='虚构',occurred_at='2026-02-02T09:30:00')
            filters=dict(stock='SZ000001',start='2026-01-01',end='2026-01-31')
            row=ledger.export_view(filters)['records'][0]
            self.assertEqual(row['remaining_quantity'],100)
            self.assertEqual(row['remaining_cost'],'1002.00')
            self.assertEqual(row['matches'],[])
            sheets=read_workbook(ledger.export_workbook(filters,actor='demo'))
            self.assertIn('=1+1',sheets['业务记录'][1][1])
            self.assertIn('000001',sheets['业务记录'][1][1])
            for invalid in (dict(kind=[]),dict(stock='US123456'),dict(stock='SZ000001',cycle_id=True),dict(recovery=True)):
                with self.assertRaises(ValueError):ledger.export_view(invalid)
