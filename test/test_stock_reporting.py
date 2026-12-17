import tempfile
import unittest
from pathlib import Path
from decimal import Decimal
from mywellife.stock import StockLedger
from mywellife.xlsx import workbook


class StockReportingTest(unittest.TestCase):
    def test_cross_period_bonus_cash_and_repo_are_attributed_without_double_counting(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger=StockLedger(Path(folder)/'ledger.sqlite3')
            ledger.add_funding('deposit','20000','2026-01-01T09:00:00',actor='demo')
            common=dict(exchange='SH',code='600000',actor='demo')
            ledger.add_buy(**common,quantity=100,price='10',fee='0',reason='虚构',occurred_at='2026-01-02T09:30:00')
            ledger.add_sell(**common,quantity=100,price='11',fee='0',reason='虚构',occurred_at='2026-01-20T09:30:00')
            ledger.add_bonus_shares(**common,quantity=10,record_date='2026-01-10',occurred_at='2026-02-02T09:00:00')
            ledger.add_dividend(**common,amount='20',record_date='2026-01-10',occurred_at='2026-02-03T09:00:00')
            ledger.add_dividend_tax(**common,amount='2',record_date='2026-01-10',occurred_at='2026-02-04T09:00:00')
            repo=ledger.add_repo(code='204001',term_days=1,principal='10000',fee='1',reason='虚构',confirmation_id='report-repo',occurred_at='2026-02-05T09:00:00',actor='demo')
            ledger.settle_repo(repo_id=repo['id'],amount='10002',interest='2',confirmation_id='report-return',occurred_at='2026-02-06T09:00:00',actor='demo')
            preview=ledger.preview_daily_bars(workbook({'日K':[ledger.daily_bar_headers(),['SH','600000','虚构','2026-02-28','11','11','11','11','100']]}))
            ledger.confirm_daily_bars(preview['token'],[2],actor='demo')
            report=ledger.period_profit('month','2026-02-12')
            self.assertEqual(report['total']['profit'],'128.00')
            self.assertEqual(report['total']['net_dividend'],'18.00')
            self.assertEqual(report['repo_net_income'],'1.00')
            self.assertEqual(sorted(r['profit'] for r in report['cycles']),['110.00','18.00'])
            self.assertEqual(sum(Decimal(r['profit']) for r in report['trades']),Decimal('128'))

    def test_hand_calculated_440_50_and_additive_dimensions_and_missing_quote(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger = StockLedger(Path(folder) / 'ledger.sqlite3')
            ledger.add_funding('deposit', '5000', '2026-01-01T09:00:00', actor='demo')
            common = dict(exchange='SH', code='600000', reason='虚构', actor='demo')
            ledger.add_buy(**common, quantity=100, price='10', fee='2', occurred_at='2026-01-02T09:30:00')
            ledger.add_buy(**common, quantity=100, price='12', fee='3', occurred_at='2026-02-02T09:30:00')
            ledger.add_sell(**common, quantity=150, price='13', fee='4.50', occurred_at='2026-03-02T09:30:00')
            self.assertIsNone(ledger.period_profit('year', '2026-05-01')['total']['profit'])
            preview=ledger.preview_daily_bars(workbook({'日K':[ledger.daily_bar_headers(),
                ['SH','600000','虚构','2026-03-31','14','14','14','14','100']]}))
            ledger.confirm_daily_bars(preview['token'],[2],actor='demo')
            for period in ('year', 'quarter'):
                report=ledger.period_profit(period,'2026-03-10')
                self.assertEqual(report['total']['profit'],'440.50')
                self.assertEqual(report['total']['realized'],'342.00')
                for dimension in ('stocks','cycles','trades'):
                    self.assertEqual(sum(Decimal(r['profit']) for r in report[dimension]),Decimal('440.50'))
            self.assertEqual(ledger.snapshot('2026-03-31')['records'][2]['unrealized'],'98.50')

    def test_unchanged_price_sale_does_not_count_opening_profit_again(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger = StockLedger(Path(folder) / 'ledger.sqlite3')
            ledger.add_funding('deposit', '5000', '2026-01-01T09:00:00', actor='demo')
            trade = dict(exchange='SH', code='600000', quantity=100, fee='0', reason='虚构', actor='demo')
            ledger.add_buy(**trade, price='10', occurred_at='2026-01-02T09:30:00')
            preview = ledger.preview_daily_bars(workbook({'日K': [ledger.daily_bar_headers(),
                ['SH','600000','虚构','2026-01-31','11','11','11','11','100']]}))
            ledger.confirm_daily_bars(preview['token'], [2], actor='demo')
            ledger.add_sell(**trade, price='11', occurred_at='2026-02-02T09:30:00')
            report = ledger.period_profit('month', '2026-02-12')
            self.assertEqual(report['total']['profit'], '0.00')
            self.assertEqual(report['total']['opening_unrealized'], '100.00')
            self.assertEqual(report['total']['realized'], '100.00')
            self.assertEqual(report['stocks'][0]['opening_prices'][0]['price_date'], '2026-01-31')
            self.assertEqual(report['cycles'][0]['profit'], '0.00')
            self.assertEqual(sum(float(row['profit']) for row in report['trades']), 0)

    def test_effective_history_and_quote_corrections_recalculate_period_profit_atomically(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger = StockLedger(Path(folder) / 'ledger.sqlite3')
            ledger.add_funding('deposit', '5000', '2026-01-01T09:00:00', actor='demo')
            trade = dict(exchange='SH', code='600000', quantity=100, fee='0', reason='虚构', actor='demo')
            ledger.add_buy(**trade, price='10', occurred_at='2026-01-02T09:30:00')
            ledger.add_sell(**trade, price='12', occurred_at='2026-02-02T09:30:00')
            preview = ledger.preview_daily_bars(workbook({'日K': [ledger.daily_bar_headers(),
                ['SH','600000','虚构','2026-01-31','11','11','11','11','100'],
                ['SH','600000','虚构','2026-02-28','14','14','14','14','100']]}))
            ledger.confirm_daily_bars(preview['token'], [2,3], actor='demo')
            profit = lambda: ledger.period_profit('month', '2026-02-12')
            self.assertEqual(profit()['total']['profit'], '100.00')
            ledger.correct_record(3, {'quantity':50}, reason='核对成交', actor='demo')
            self.assertEqual(ledger.snapshot('2026-02-28')['holdings'][0]['quantity'], 50)
            self.assertEqual(profit()['total']['profit'], '200.00')
            ledger.correct_daily_bar('SH','600000','2026-02-28', {'close':'15','high':'15'}, reason='核对价格', actor='demo')
            self.assertEqual(profit()['total']['profit'], '250.00')
            self.assertEqual(ledger.snapshot('2026-02-28')['market_value'], '750.00')
            before = profit()
            with self.assertRaises(ValueError):
                ledger.correct_record(2, {'quantity':40}, reason='冲突更正', actor='demo')
            self.assertEqual(profit(), before)
            ledger.void_daily_bar('SH','600000','2026-02-28', reason='作废价格', actor='demo')
            self.assertEqual(profit()['total']['profit'], '50.00')
            ledger.restore_daily_bar('SH','600000','2026-02-28', reason='恢复价格', actor='demo')
            self.assertEqual(profit()['total']['profit'], '250.00')
            ledger.void_record(3, reason='作废成交', actor='demo')
            self.assertEqual(profit()['total']['profit'], '400.00')
            ledger.restore_record(3, reason='恢复成交', actor='demo')
            self.assertEqual(StockLedger(ledger.path).period_profit('month','2026-02-12')['total']['profit'], '250.00')
