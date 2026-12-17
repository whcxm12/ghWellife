import tempfile
import unittest
from pathlib import Path
from mywellife.stock import StockLedger


class RepoTest(unittest.TestCase):
    def test_principal_fee_and_linked_return_survive_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'stock.sqlite3'
            ledger = StockLedger(path)
            ledger.add_funding('deposit', '20000', '2026-12-01T09:00:00', actor='demo')
            deal = ledger.add_repo(code='204001', term_days=1, principal='10000', fee='1',
                                   occurred_at='2026-12-01T10:00:00', reason='虚构演示',
                                   confirmation_id='synthetic-deal', actor='demo')
            state = ledger.snapshot()
            self.assertEqual((state['cash'], state['repo_occupied'], state['total_assets']),
                             ('9999.00', '10000.00', '19999.00'))
            ledger.settle_repo(repo_id=deal['id'], amount='10002', interest='2',
                               occurred_at='2026-12-02T10:00:00',
                               confirmation_id='synthetic-return', actor='demo')
            state = StockLedger(path).snapshot()
            self.assertEqual((state['cash'], state['repo_occupied'], state['repo_net_income']),
                             ('20001.00', '0.00', '1.00'))
            self.assertEqual([(r['cash_change'], r['cash_balance']) for r in state['records']],
                             [('20000.00','20000.00'),('-10001.00','9999.00'),('10002.00','20001.00')])
            self.assertEqual(state['stocks'], [])
            self.assertEqual(state['repos'][0]['return_id'], 3)
            self.assertEqual(state['records'][1]['fee_cash_delta'], '-1.00')

    def test_duplicate_confirmation_and_return_reference_original_without_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = StockLedger(Path(directory) / 'stock.sqlite3')
            ledger.add_funding('deposit', '30000', '2026-12-01T09:00:00', actor='demo')
            fields = dict(code='204001', term_days=1, principal='10000', fee='1',
                          occurred_at='2026-12-01T10:00:00', reason='虚构演示',
                          confirmation_id='synthetic-deal', actor='demo', broker_id='synthetic-broker')
            ledger.add_repo(**fields)
            before = ledger.snapshot()
            for change, error in (({}, '重复确认.*#2'), ({'principal':'10000.00'}, '重复确认.*#2'), ({'principal':'9000'}, '内容冲突.*#2'),
                                  ({'confirmation_id':'second'}, '券商流水.*#2')):
                with self.assertRaisesRegex(ValueError, error):
                    ledger.add_repo(**(fields | change))
                self.assertEqual(ledger.snapshot(), before)
            returned = dict(repo_id=2, amount='10002', interest='2', occurred_at='2026-12-02T10:00:00',
                            confirmation_id='synthetic-return', actor='demo')
            ledger.settle_repo(**returned)
            before = ledger.snapshot()
            with self.assertRaisesRegex(ValueError, '原成交 #2.*原回款记录 #3'):
                ledger.settle_repo(**(returned | {'confirmation_id':'another'}))
            self.assertEqual(ledger.snapshot(), before)

    def test_historical_overdraft_and_invalid_return_leave_no_partial_event(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = StockLedger(Path(directory) / 'stock.sqlite3')
            ledger.add_funding('deposit', '20000', '2026-12-01T09:00:00', actor='demo')
            fields = dict(code='204001', term_days=1, principal='10000', fee='1',
                          occurred_at='2026-12-01T10:00:00', reason='虚构演示',
                          confirmation_id='synthetic-deal', actor='demo')
            ledger.add_repo(**fields)
            ledger.add_funding('withdrawal', '9000', '2026-12-01T11:00:00', actor='demo')
            before = ledger.snapshot()
            with self.assertRaisesRegex(ValueError, '资金不足'):
                ledger.add_repo(**(fields | {'principal':'2000', 'confirmation_id':'second',
                                             'occurred_at':'2026-12-01T10:30:00'}))
            for change in ({'amount':'10003'}, {'repo_id':999}, {'occurred_at':'2026-11-30T10:00:00'}):
                with self.assertRaises(ValueError):
                    ledger.settle_repo(**(dict(repo_id=2, amount='10002', interest='2',
                        occurred_at='2026-12-02T10:00:00', confirmation_id='return', actor='demo') | change))
                self.assertEqual(ledger.snapshot(), before)
            ledger.settle_repo(repo_id=2, amount='10002', interest='2', occurred_at='2026-12-02T10:00:00',
                               confirmation_id='return', actor='demo')
            historical = ledger.snapshot('2026-12-01')
            self.assertEqual((historical['cash'], historical['repo_occupied'], historical['total_assets']),
                             ('999.00', '10000.00', '10999.00'))
