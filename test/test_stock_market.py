import tempfile
import unittest
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from pathlib import Path
from mywellife.stock import StockLedger


class StockMarketTest(unittest.TestCase):
    def test_workspace_prices_follow_revisions_without_sending_history(self):
        from datetime import date, timedelta
        from mywellife.xlsx import workbook
        with tempfile.TemporaryDirectory() as directory:
            ledger = StockLedger(Path(directory) / 'sample.sqlite3')
            ledger.add_funding('deposit', '2000', '2025-01-01T09:00:00', actor='fixture')
            ledger.add_buy(exchange='SH', code='600001', quantity=100, price='10', fee='0',
                           occurred_at='2025-01-02T10:00:00', reason='样例', actor='fixture')
            days = [(date(2025, 1, 2) + timedelta(days=i)).isoformat() for i in range(100)]
            rows = [['SH', code, '样例', day, '10', '12', '9', '11', '100']
                    for day in days for code in ('600001', '600002')]
            preview = ledger.preview_daily_bars(workbook({'日K': [ledger.daily_bar_headers(), *rows]}))
            ledger.confirm_daily_bars(preview['token'], list(range(2, len(rows)+2)), actor='fixture')
            ledger.correct_daily_bar('SH', '600001', days[-3], {'close': '12'}, reason='样例', actor='fixture')
            ledger.void_daily_bar('SH', '600001', days[-2], reason='样例', actor='fixture')
            compact = ledger.snapshot(days[-2], view='workspace')
            self.assertEqual((compact['daily_bars'], compact['audit']), ([], []))
            self.assertEqual(compact['market_value'], '1200.00')
            self.assertEqual(compact['holdings'][0]['price_date'], days[-3])
            chart = ledger.snapshot(days[-2], view='SH600001')['daily_bars']
            self.assertEqual([r['date'] for r in chart], days[-92:-2])
            self.assertEqual(chart[-1]['close'], '12')
            self.assertTrue(all(r['code'] == '600001' for r in chart))
            ledger.restore_daily_bar('SH', '600001', days[-2], reason='样例', actor='fixture')
            self.assertEqual(ledger.snapshot(days[-2], view='workspace')['market_value'], '1100.00')
            self.assertEqual(len(ledger.snapshot(days[-1])['daily_bars']), len(rows))
            self.assertEqual(len(ledger.snapshot(days[-1])['audit']), len(rows)+5)

    def test_workbook_rejects_ambiguous_or_active_content(self):
        from mywellife.xlsx import workbook, read_workbook
        raw=workbook({'日K':[['日期','价格'],['2026-12-01','10']]})
        def changed(path, transform):
            output=BytesIO()
            with ZipFile(BytesIO(raw)) as source, ZipFile(output,'w',ZIP_DEFLATED) as target:
                for item in source.infolist():
                    data=source.read(item.filename)
                    target.writestr(item.filename, transform(data) if item.filename==path else data)
            return output.getvalue()
        formula=changed('xl/worksheets/sheet1.xml',lambda data:data.replace(b'<is>',b'<f>1+1</f><is>',1))
        duplicate=changed('xl/worksheets/sheet1.xml',lambda data:data.replace(b'</sheetData>',b'<row r="2"><c r="A2" t="inlineStr"><is><t>duplicate</t></is></c></row></sheetData>'))
        external=changed('xl/_rels/workbook.xml.rels',lambda data:data.replace(b'Target="worksheets',b'TargetMode="External" Target="worksheets'))
        for invalid in (b'bad', formula, duplicate, external, b'x'*(4*1024*1024+1)):
            with self.subTest(size=len(invalid)),self.assertRaises(ValueError):read_workbook(invalid)

    def test_invalid_selection_is_atomic_and_watchlist_follows_trades(self):
        from mywellife.xlsx import workbook
        with tempfile.TemporaryDirectory() as directory:
            ledger = StockLedger(Path(directory) / 'stock.sqlite3')
            preview=ledger.preview_daily_bars(workbook({'日K':[ledger.daily_bar_headers(),
                ['SZ','000001','虚构','2026-12-02','10','11','9','10','0'],
                ['SZ','000002','虚构','2026-12-02','10','8','9','10','0']]}))
            with self.assertRaises(ValueError): ledger.confirm_daily_bars(preview['token'],[2,3],actor='demo')
            self.assertEqual(ledger.snapshot()['daily_bars'],[])
            ledger.confirm_daily_bars(preview['token'],[2],actor='demo')
            self.assertEqual(ledger.snapshot()['watchlist'],[])
            ledger.add_watchlist('SZ','000001',actor='demo')
            self.assertEqual(len(ledger.snapshot()['watchlist']),1)
            ledger.add_funding('deposit','5000','2026-12-01T09:00:00',actor='demo')
            trade=dict(exchange='SZ',code='000001',quantity=100,price='10',fee='0',reason='虚构',actor='demo')
            ledger.add_buy(**trade,occurred_at='2026-12-01T09:30:00')
            self.assertEqual(ledger.snapshot()['watchlist'],[])
            ledger.add_sell(**trade,occurred_at='2026-12-03T09:30:00')
            self.assertEqual(len(ledger.snapshot()['watchlist']),1)
            ledger.add_buy(**trade,occurred_at='2026-12-04T09:30:00')
            self.assertEqual(ledger.snapshot()['watchlist'],[])
            self.assertEqual(ledger.snapshot('2026-12-01')['unvalued_holdings'][0]['quantity'],100)
            conflict=ledger.preview_daily_bars(workbook({'日K':[ledger.daily_bar_headers(),['SZ','000001','虚构','2026-12-02','10','12','9','11','1']]}))
            self.assertIn('已有',conflict['rows'][0]['error'])

    def test_import_preview_selection_and_historical_valuation(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = StockLedger(Path(directory) / 'stock.sqlite3')
            ledger.add_funding('deposit', '5000', '2026-12-01T09:00:00', actor='demo')
            ledger.add_buy(exchange='SH', code='600000', quantity=100, price='10', fee='2',
                           occurred_at='2026-12-01T09:30:00', reason='虚构演示', actor='demo')
            from mywellife.xlsx import workbook
            content = workbook({'日K': [ledger.daily_bar_headers(),
                ['SH', '600000', '虚构股票', '2026-12-01', '10', '12', '9', '11', '1000'],
                ['SH', '600000', '虚构股票', '2026-12-05', '12', '15', '11', '14', '2000']]})
            preview = ledger.preview_daily_bars(content)
            self.assertEqual(ledger.snapshot()['holdings'][0].get('market_value'), None)
            ledger.confirm_daily_bars(preview['token'], [2, 3], actor='demo')
            early = ledger.snapshot('2026-12-03')
            self.assertEqual(early['holdings'][0]['price_date'], '2026-12-01')
            self.assertEqual(early['market_value'], '1100.00')
            self.assertEqual(early['total_assets'], '5098.00')
            self.assertEqual(ledger.snapshot('2026-12-06')['market_value'], '1400.00')
            self.assertEqual(ledger.snapshot('2026-11-30')['holdings'], [])
            self.assertEqual(ledger.snapshot()['daily_bars'][1]['volume'], 2000)
            with self.assertRaisesRegex(ValueError, '已处理'):
                ledger.confirm_daily_bars(preview['token'], [2, 3], actor='demo')
