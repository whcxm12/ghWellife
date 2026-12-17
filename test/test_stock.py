import tempfile
import unittest
import http.cookiejar
import json
import threading
import urllib.request
import urllib.error
from pathlib import Path

from mywellife.stock import StockLedger
from mywellife.app import Account, create_server


class StockLedgerTest(unittest.TestCase):
    def test_equal_business_time_requires_explicit_order_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = StockLedger(Path(directory) / 'stock.sqlite3')
            ledger.add_funding('deposit', '5000', '2026-12-01T09:00:00', actor='demo')
            with self.assertRaisesRegex(ValueError, '顺序'):
                ledger.add_funding('withdrawal', '100', '2026-12-01T09:00:00', actor='demo')
            ledger.add_funding('withdrawal', '100', '2026-12-01T09:00:00', actor='demo', same_time_order_confirmed=True)
            self.assertEqual(ledger.snapshot()['cash'], '4900.00')

    def test_invalid_buy_and_backdated_overdraft_are_atomic(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = StockLedger(Path(directory) / 'stock.sqlite3')
            ledger.add_funding('deposit', '5000', '2026-12-01T09:00:00', actor='demo')
            valid = dict(exchange='SH', code='600000', quantity=100, price='10', fee='0',
                         occurred_at='2026-12-01T09:30:01', reason='虚构演示', actor='demo')
            for change in ({'occurred_at': '2026-12-01T09:30'}, {'reason': ''},
                           {'price': 'NaN'}, {'quantity': 1.5}, {'exchange': 'US'},
                           {'fee': ''}, {'occurred_at': '2026-11-30T09:30:01'},
                           {'price': '100'}, {'code': '123'}, {'quantity': True}):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    ledger.add_buy(**(valid | change))
                self.assertEqual(ledger.snapshot()['cash'], '5000.00')
                self.assertEqual(len(ledger.snapshot()['audit']), 1)

    def test_funding_first_buy_withdrawal_survive_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'stock.sqlite3'
            ledger = StockLedger(path)
            ledger.add_funding('deposit', '5000', '2026-12-01T09:00:00', actor='demo')
            ledger.add_buy(exchange='SH', code='600000', name='虚构股票', quantity=100,
                           price='10', fee='2', occurred_at='2026-12-01T09:30:01',
                           reason='虚构演示', actor='demo')
            ledger.add_funding('withdrawal', '100', '2026-12-01T10:00:00', actor='demo')
            state = StockLedger(path).snapshot()
            self.assertEqual(state['cash'], '3898.00')
            self.assertEqual(state['holdings'][0]['quantity'], 100)
            self.assertEqual(state['holdings'][0]['cost'], '1002.00')
            self.assertEqual(state['records'][1]['unit_cost'], '10.02')
            self.assertEqual(len(state['audit']), 3)
            self.assertEqual(state['audit'][1]['actor'], 'demo')


class StockHTTPTest(unittest.TestCase):
    def test_shared_identity_csrf_and_real_stock_navigation(self):
        with tempfile.TemporaryDirectory() as directory:
            server = create_server(port=0, base_path='/nested/life/', account=Account('demo', 'fictional-test-password'), data_file=Path(directory) / 'tasks.json')
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def request(path, data=None):
                req = urllib.request.Request(f'http://127.0.0.1:{server.server_port}/nested/life/api/' + path,
                                             data=None if data is None else json.dumps(data).encode(), headers={'Content-Type': 'application/json'})
                try:
                    response = client.open(req)
                except urllib.error.HTTPError as error:
                    response = error
                with response:
                    return response.status, json.load(response)
            try:
                self.assertEqual(request('stock')[0], 401)
                self.assertEqual(request('stock/profit')[0], 401)
                session = request('session')[1]
                self.assertEqual(request('login', dict(username='demo', password='fictional-test-password', csrf_token=session['csrf_token']))[0], 200)
                session = request('session')[1]
                self.assertIn('stock/', [item['path'] for item in session['navigation']])
                funding = dict(kind='deposit', amount='5000', occurred_at='2026-12-01T09:00:00')
                self.assertEqual(request('stock/record', funding)[0], 403)
                self.assertEqual(request('stock/record', funding | {'csrf_token': session['csrf_token']})[0], 200)
                self.assertEqual(request('stock')[1]['cash'], '5000.00')
                self.assertEqual(request('stock/profit?period=month&anchor=2026-12-12')[1]['total']['profit'], '0.00')
                self.assertEqual(request('stock/profit?period=bad')[0], 400)
                dashboard=request('dashboard')[1]
                stock_section=next(s for s in dashboard['sections'] if s['title']=='个人炒股系统')
                self.assertEqual(len(stock_section['items']),4)
                self.assertEqual({i['title']: i['detail_path'] for i in stock_section['items']}, {
            '持有股票': 'stock/positions/', '持股价值': 'stock/positions/',
            '可用资金': 'stock/funds/?tab=cash', '总资产': 'stock/',
        })
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


if __name__ == '__main__':
    unittest.main()
