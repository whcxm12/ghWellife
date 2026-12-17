import tempfile
import unittest
from pathlib import Path
from mywellife.stock import StockLedger

class DistributionTest(unittest.TestCase):
    def test_cash_dividend_and_tax_keep_payment_date_and_entitlement_cycle(self):
        with tempfile.TemporaryDirectory() as d:
            ledger=StockLedger(Path(d)/'demo.db')
            ledger.add_funding('deposit','5000','2026-01-01T09:00:00',actor='demo')
            trade=dict(exchange='SH',code='609801',actor='demo',reason='虚构演示',fee='0',price='10')
            ledger.add_buy(**trade,quantity=100,occurred_at='2026-01-02T10:00:00')
            ledger.add_sell(**trade,quantity=100,occurred_at='2026-01-05T10:00:00')
            ledger.add_buy(**trade,quantity=100,occurred_at='2026-01-06T10:00:00')
            common=dict(exchange='SH',code='609801',actor='demo')
            ledger.add_dividend(**common,amount='25',record_date='2026-01-03',occurred_at='2026-02-01T10:00:00')
            ledger.add_dividend_tax(**common,amount='5',record_date='2026-01-03',occurred_at='2026-03-01T10:00:00')
            ledger.add_dividend(**common,amount='2',occurred_at='2026-03-02T10:00:00')
            state=ledger.snapshot()
            self.assertEqual(state['cash'],'4022.00')
            self.assertEqual([(r['cash_change'],r['cash_balance']) for r in state['records'][-3:]],
                             [('25.00','4025.00'),('-5.00','4020.00'),('2.00','4022.00')])
            self.assertEqual(state['stocks'][0]['cycles'][0]['net_dividend'],'20.00')
            self.assertEqual(state['records'][-1]['attribution_status'],'pending')
            self.assertEqual(state['records'][-3]['cycle_id'],2)
            self.assertEqual(state['records'][-3]['occurred_at'],'2026-02-01T10:00:00')
            self.assertEqual(state['stocks'][0]['realized'],'0.00')

    def test_bonus_largest_remainder_preserves_original_prices_and_adjusts_remaining_investment(self):
        with tempfile.TemporaryDirectory() as d:
            ledger=StockLedger(Path(d)/'demo.db')
            ledger.add_funding('deposit','10000','2026-01-01T09:00:00',actor='demo')
            common=dict(exchange='SH',code='609801',actor='demo')
            trade=dict(**common,reason='虚构演示',fee='0')
            ledger.add_buy(**trade,quantity=100,price='10',occurred_at='2026-01-02T10:00:00')
            ledger.add_buy(**trade,quantity=200,price='20',occurred_at='2026-01-03T10:00:00')
            ledger.add_bonus_shares(**common,quantity=10,record_date='2026-01-04',occurred_at='2026-02-01T10:00:00')
            state=ledger.snapshot()
            self.assertNotIn('cash_change', state['records'][-1])
            self.assertEqual([a['quantity'] for a in state['records'][-1]['allocations']],[3,7])
            self.assertEqual([r['remaining_quantity'] for r in state['records'][1:3]],[103,207])
            self.assertEqual(state['records'][1]['price'],'10')
            self.assertEqual(state['holdings'][0]['cost'],'5000.00')
            self.assertAlmostEqual(float(state['holdings'][0]['average_price']),5000/310)
            ledger.add_sell(**trade,quantity=103,price='12',occurred_at='2026-02-02T10:00:00')
            state=ledger.snapshot()
            self.assertEqual(state['records'][-1]['cost'],'1000.00')
            self.assertEqual(state['records'][-1]['realized'],'236.00')
            self.assertEqual(state['stocks'][0]['realized'],'236.00')
            self.assertEqual(state['holdings'][0]['cost'],'4000.00')
            self.assertEqual(StockLedger(Path(d)/'demo.db').snapshot(),state)

    def test_bonus_after_liquidation_has_zero_cost_inherited_days_and_new_cycle(self):
        with tempfile.TemporaryDirectory() as d:
            ledger=StockLedger(Path(d)/'demo.db')
            ledger.add_funding('deposit','5000','2026-01-01T09:00:00',actor='demo')
            common=dict(exchange='SH',code='609801',actor='demo')
            trade=dict(**common,reason='虚构演示',fee='0',price='10')
            ledger.add_buy(**trade,quantity=100,occurred_at='2026-01-02T10:00:00')
            ledger.add_buy(**trade,quantity=200,occurred_at='2026-01-03T10:00:00')
            ledger.add_sell(**trade,quantity=300,occurred_at='2026-01-05T10:00:00')
            ledger.add_bonus_shares(**common,quantity=10,record_date='2026-01-04',occurred_at='2026-02-01T10:00:00',allocations=[dict(buy_id=2,quantity=4),dict(buy_id=3,quantity=6)])
            state=ledger.snapshot()
            self.assertEqual(state['stocks'][0]['cycle_count'],2)
            self.assertIsNone(state['holdings'][0]['first_buy_at'])
            self.assertEqual(state['holdings'][0]['cost'],'0.00')
            self.assertEqual(state['records'][-1]['allocation_method'],'broker')
            ledger.add_sell(**trade,quantity=2,occurred_at='2026-02-02T10:00:00')
            state=ledger.snapshot()
            self.assertEqual(state['records'][-2]['remaining_quantity'],8)
            self.assertEqual(state['records'][-1]['cost'],'0.00')
            self.assertEqual([m['holding_days'] for m in state['records'][-1]['matches']],[31])
            self.assertEqual(state['stocks'][0]['realized'],'20.00')
            ledger.add_buy(**trade,quantity=1,occurred_at='2026-02-03T10:00:00')
            self.assertEqual(ledger.snapshot()['holdings'][0]['first_buy_at'],'2026-02-03T10:00:00')
            ledger.add_bonus_shares(**common,quantity=2,record_date='2026-02-02',occurred_at='2026-03-01T10:00:00')
            self.assertEqual(ledger.snapshot()['holdings'][0]['quantity'],11)
            self.assertEqual(ledger.snapshot()['stocks'][0]['realized'],'20.00')

    def test_historical_insert_recalculates_proportions_and_invalid_broker_details_are_atomic(self):
        with tempfile.TemporaryDirectory() as d:
            ledger=StockLedger(Path(d)/'demo.db')
            ledger.add_funding('deposit','5000','2026-01-01T09:00:00',actor='demo')
            common=dict(exchange='SH',code='609801',actor='demo')
            trade=dict(**common,reason='虚构演示',fee='0',price='10')
            ledger.add_buy(**trade,quantity=100,occurred_at='2026-01-02T10:00:00')
            ledger.add_bonus_shares(**common,quantity=10,record_date='2026-01-04',occurred_at='2026-02-01T10:00:00')
            ledger.add_buy(**trade,quantity=200,occurred_at='2026-01-03T10:00:00')
            state=ledger.snapshot()
            bonus=next(r for r in state['records'] if r['kind']=='bonus_shares')
            self.assertEqual([a['quantity'] for a in bonus['allocations']],[3,7])
            self.assertEqual(state['holdings'][0]['quantity'],310)
            for changes in [dict(allocations=[dict(buy_id=2,quantity=9)]),dict(allocations=[dict(buy_id=99,quantity=10)]),dict(record_date='2026-04-01'),dict(quantity=1.5)]:
                with self.assertRaises(ValueError):
                    ledger.add_bonus_shares(**(dict(**common,quantity=10,record_date='2026-01-04',occurred_at='2026-03-01T10:00:00')|changes))
                self.assertEqual(ledger.snapshot(),state)

if __name__=='__main__': unittest.main()
