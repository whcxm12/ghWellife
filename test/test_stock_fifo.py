import tempfile
import unittest
from pathlib import Path
from mywellife.stock import StockLedger


class FIFOTest(unittest.TestCase):
    def test_partial_sales_close_and_reopen_cycles_and_reject_invalid_history(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'ledger.sqlite3'
            ledger = StockLedger(path)
            ledger.add_funding('deposit', '1000', '2026-12-01T09:00:00', actor='demo')
            common = dict(exchange='BJ', code='899999', reason='虚构演示', actor='demo')
            ledger.add_buy(**common, quantity=3, price='10', fee='1', occurred_at='2026-12-01T10:00:00')
            ledger.add_sell(**common, quantity=1, price='12', fee='0', occurred_at='2026-12-02T10:00:00')
            ledger.add_sell(**common, quantity=2, price='12', fee='0', occurred_at='2026-12-03T10:00:00')
            closed = StockLedger(path).snapshot()
            self.assertEqual(closed['stocks'][0]['cycles'][0]['quantity'], 0)
            self.assertEqual(closed['stocks'][0]['realized'], '5.00')
            self.assertEqual(closed['records'][1]['remaining_cost'], '0.00')
            ledger.add_buy(**common, quantity=2, price='11', fee='0', occurred_at='2026-12-04T10:00:00')
            state = ledger.snapshot()
            self.assertEqual(state['stocks'][0]['cycle_count'], 2)
            self.assertEqual(state['holdings'][0]['first_buy_at'], '2026-12-04T10:00:00')
            self.assertEqual(state['stocks'][0]['cycles'][0]['closed_at'], '2026-12-03T10:00:00')
            for quantity, time in [(3, '2026-12-05T10:00:00'), (1, '2026-11-30T10:00:00'),
                                   (1, '2026-12-01T11:00:00')]:
                with self.assertRaisesRegex(ValueError, '持仓'):
                    ledger.add_sell(**common, quantity=quantity, price='12', fee='0', occurred_at=time)
                self.assertEqual(ledger.snapshot(), state)

    def test_spec_cross_batch_sale_and_buy_details(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = StockLedger(Path(directory) / 'ledger.sqlite3')
            ledger.add_funding('deposit', '5000', '2026-12-01T09:00:00', actor='demo')
            common = dict(exchange='SH', code='609801', reason='虚构演示', actor='demo')
            ledger.add_buy(**common, quantity=100, price='10', fee='2', occurred_at='2026-12-01T10:00:00')
            ledger.add_buy(**common, quantity=100, price='12', fee='3', occurred_at='2026-12-02T10:00:00')
            ledger.add_sell(**common, quantity=150, price='13', fee='4.50', occurred_at='2026-12-03T10:00:00')
            state = ledger.snapshot()
            sale = state['records'][-1]
            self.assertEqual(sale['cost'], '1603.50')
            self.assertEqual(sale['net'], '1945.50')
            self.assertEqual(sale['realized'], '342.00')
            self.assertEqual(sale['unit_cost'], '10.69')
            self.assertEqual([m['quantity'] for m in sale['matches']], [100, 50])
            self.assertEqual([m['holding_days'] for m in sale['matches']], [2, 1])
            second = state['records'][2]
            self.assertEqual(second['remaining_quantity'], 50)
            self.assertEqual(second['remaining_cost'], '601.50')
            self.assertEqual(second['realized'], '47.00')
            self.assertEqual(state['stocks'][0]['realized'], '342.00')
            self.assertEqual(state['holdings'][0]['average_price'], '12')


if __name__ == '__main__':
    unittest.main()
