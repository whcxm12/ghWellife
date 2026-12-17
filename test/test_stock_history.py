import tempfile
import unittest
from pathlib import Path
from mywellife.stock import StockLedger

class StockHistoryTest(unittest.TestCase):
    def test_correction_reopens_cycle_and_failed_buy_is_atomic(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger=StockLedger(Path(directory)/'stock.sqlite3')
            ledger.add_funding('deposit','5000','2026-01-01T09:00:00',actor='demo')
            args=dict(exchange='SH',code='600000',quantity=100,price='10',fee='0',reason='演示',actor='demo')
            ledger.add_buy(**args,occurred_at='2026-01-02T09:00:00')
            ledger.add_sell(**args,occurred_at='2026-01-03T09:00:00')
            ledger.correct_record(3,{'quantity':50},reason='核对成交',actor='demo')
            self.assertEqual(ledger.snapshot()['holdings'][0]['quantity'],50)
            self.assertIsNone(ledger.snapshot()['stocks'][0]['cycles'][0]['closed_at'])
            before=ledger.snapshot()
            with self.assertRaises(ValueError): ledger.correct_record(2,{'quantity':40},reason='错误更正',actor='demo')
            self.assertEqual(ledger.snapshot(),before)
            ledger.void_record(3,reason='核对作废',actor='demo')
            self.assertEqual(ledger.snapshot()['holdings'][0]['quantity'],100)
            ledger.restore_record(3,reason='核对恢复',actor='demo')
            self.assertEqual(StockLedger(ledger.path).snapshot()['holdings'][0]['quantity'],50)
            history=ledger.history()
            self.assertEqual(history['records'][2]['original']['quantity'],100)
            self.assertEqual([a['operation'] for a in history['changes']],['correct','void','restore'])
    def test_funding_distribution_repo_and_bar_history_conflicts(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger=StockLedger(Path(directory)/'stock.sqlite3')
            ledger.add_funding('deposit','20000','2026-01-01T09:00:00',actor='demo')
            ledger.add_repo(code='204001',term_days=1,principal='10000',fee='1',reason='演示',confirmation_id='synthetic-repo',occurred_at='2026-01-02T09:00:00',actor='demo')
            ledger.settle_repo(repo_id=2,amount='10002',interest='2',confirmation_id='synthetic-return',occurred_at='2026-01-03T09:00:00',actor='demo')
            before=ledger.snapshot()
            for method,args in [(ledger.correct_record,(1,{'amount':'1'})),(ledger.correct_record,(2,{'principal':'9000'})),(ledger.void_record,(2,))]:
                with self.assertRaises(ValueError): method(*args,reason='冲突',actor='demo')
                self.assertEqual(ledger.snapshot(),before)
            ledger.void_record(3,reason='核对',actor='demo')
            ledger.add_funding('withdrawal','15000','2026-01-04T09:00:00',actor='demo') if False else None
            ledger.restore_record(3,reason='恢复',actor='demo')
            ledger.correct_record(3,{'amount':'10003','interest':'3'},reason='实际利息',actor='demo')
            self.assertEqual(ledger.snapshot()['cash'],'20002.00')
            ledger.add_buy(exchange='SH',code='600000',quantity=100,price='10',fee='0',reason='演示',occurred_at='2026-01-04T09:00:00',actor='demo')
            ledger.add_bonus_shares(exchange='SH',code='600000',quantity=10,record_date='2026-01-04',occurred_at='2026-01-05T09:00:00',actor='demo')
            before=ledger.snapshot()
            with self.assertRaises(ValueError): ledger.void_record(4,reason='权益冲突',actor='demo')
            self.assertEqual(ledger.snapshot(),before)
            ledger.correct_record(5,{'quantity':20},reason='红股核对',actor='demo')
            self.assertEqual(ledger.snapshot()['holdings'][0]['quantity'],120)
            ledger.add_dividend(exchange='SH',code='600000',amount='10',occurred_at='2026-01-06T09:00:00',actor='demo')
            ledger.add_dividend_tax(exchange='SH',code='600000',amount='2',occurred_at='2026-01-07T09:00:00',actor='demo')
            ledger.correct_record(6,{'amount':'20'},reason='股息核对',actor='demo')
            ledger.correct_record(7,{'amount':'3'},reason='扣税核对',actor='demo')
            self.assertEqual(ledger.snapshot()['cash'],'19019.00')
            from mywellife.xlsx import workbook
            headers=ledger.daily_bar_headers()
            preview=ledger.preview_daily_bars(workbook({'日K':[headers,['SH','600000','演示','2026-01-07','10','20','10','14','100']]}))
            ledger.confirm_daily_bars(preview['token'],[2],actor='demo')
            ledger.correct_daily_bar('SH','600000','2026-01-07',{'close':'15'},reason='价格核对',actor='demo')
            self.assertEqual(ledger.snapshot()['market_value'],'1800.00')
            ledger.void_daily_bar('SH','600000','2026-01-07',reason='作废价格',actor='demo')
            self.assertIsNone(ledger.snapshot()['market_value'])
            ledger.restore_daily_bar('SH','600000','2026-01-07',reason='恢复价格',actor='demo')
            self.assertEqual(ledger.snapshot()['market_value'],'1800.00')

    def test_voided_ids_reserved_restore_conflict_and_reason_required(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger=StockLedger(Path(directory)/'stock.sqlite3')
            ledger.add_funding('deposit','100','2026-01-01T09:00:00',actor='demo')
            ledger.add_funding('withdrawal','80','2026-01-02T09:00:00',actor='demo')
            with self.assertRaises(ValueError): ledger.void_record(2,reason='',actor='demo')
            ledger.void_record(2,reason='核对',actor='demo')
            third=ledger.add_funding('withdrawal','90','2026-01-03T09:00:00',actor='demo')
            self.assertEqual(third['id'],3)
            before=ledger.snapshot();history=ledger.history()
            with self.assertRaises(ValueError): ledger.restore_record(2,reason='透支',actor='demo')
            self.assertEqual(ledger.snapshot(),before)
            self.assertEqual(ledger.history(),history)
    def test_dividend_without_position_does_not_create_watchlist(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger=StockLedger(Path(directory)/'stock.sqlite3')
            ledger.add_dividend(exchange='SH',code='600000',amount='10',occurred_at='2026-01-01T09:00:00',actor='demo')
            self.assertEqual(ledger.snapshot()['watchlist'],[])
    def test_revised_and_voided_confirmation_ids_are_reserved(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger=StockLedger(Path(directory)/'stock.sqlite3')
            ledger.add_funding('deposit','20000','2026-01-01T09:00:00',actor='demo')
            args=dict(code='204001',term_days=1,principal='10000',fee='1',reason='演示',confirmation_id='synthetic-old',occurred_at='2026-01-02T09:00:00',actor='demo')
            ledger.add_repo(**args)
            ledger.correct_record(2,{'confirmation_id':'synthetic-new'},reason='核对标识',actor='demo')
            ledger.void_record(2,reason='暂时作废',actor='demo')
            for token in ('synthetic-old','synthetic-new'):
                with self.assertRaises(ValueError): ledger.add_repo(**(args|{'confirmation_id':token,'occurred_at':'2026-01-03T09:00:00'}))
            ledger.restore_record(2,reason='恢复原对象',actor='demo')
            self.assertEqual(ledger.snapshot()['repo_occupied'],'10000.00')
    def test_broker_bonus_allocation_correction_keeps_original(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger=StockLedger(Path(directory)/'stock.sqlite3')
            ledger.add_funding('deposit','5000','2026-01-01T09:00:00',actor='demo')
            ledger.add_buy(exchange='SH',code='600000',quantity=100,price='10',fee='0',reason='演示',occurred_at='2026-01-02T09:00:00',actor='demo')
            ledger.add_bonus_shares(exchange='SH',code='600000',quantity=10,allocations=[{'buy_id':2,'quantity':10}],record_date='2026-01-02',occurred_at='2026-01-03T09:00:00',actor='demo')
            ledger.correct_record(3,{'quantity':20,'allocations':[{'buy_id':2,'quantity':20}]},reason='券商明细核对',actor='demo')
            self.assertEqual(ledger.snapshot()['holdings'][0]['quantity'],120)
            self.assertEqual(ledger.history()['records'][2]['original']['allocations'],[{'buy_id':2,'quantity':10}])
