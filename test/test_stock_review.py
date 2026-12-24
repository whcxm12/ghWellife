"""Synthetic cases for the personal review. No production data or client state."""
import json
import tempfile
import unittest
from pathlib import Path

from mywellife.stock import StockLedger
from mywellife.stock_review import review
from mywellife.xlsx import workbook


class ReviewTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.ledger = StockLedger(Path(folder.name) / 'test.sqlite')
        self.ledger.add_funding('deposit', '9000', '2024-01-01T09:00:00', actor='fixture')

    def trade(self, action, date, price, code='600001', qty=10):
        return getattr(self.ledger, 'add_' + action)(
            exchange='SH', code=code, name='合成样例', quantity=qty, price=str(price), fee='0',
            reason='合成判据', actor='fixture', occurred_at=date+'T10:00:00')

    def bars(self, rows):
        ledger = self.ledger
        lines = [['SH','600001','合成样例',d,p,p,p,p,'10'] for d,p in rows]
        preview = ledger.preview_daily_bars(workbook({'日K':[ledger.daily_bar_headers(),*lines]}))
        ledger.confirm_daily_bars(preview['token'],list(range(2,2+len(rows))),actor='fixture')

    def report(self, **filters):
        return review(self.ledger, filters, '2025-07-20')

    def test_empty_account_before_any_deposit(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger = StockLedger(Path(folder) / 'empty.sqlite')
            def tables():
                with ledger.connect() as db:
                    return set(db.execute("SELECT name FROM sqlite_master WHERE type='table'"))
            initial = tables()
            for opts in ({},dict(reveal=True,cash=True,journal=True)):
                report = review(ledger,opts,'2025-07-20')
                self.assertEqual(report['securities'],[])
                self.assertEqual(report['count'],0)
                self.assertEqual(report['total']['p'],'0.00' if opts else None)
                self.assertEqual(tables(),initial)

    def test_closed_wins_do_not_hide_open_loss(self):
        for m in ('01','02'):
            self.trade('buy','2024-'+m+'-02',10)
            self.trade('sell','2024-'+m+'-05',13)
        self.trade('buy','2024-03-01',13)
        self.bars([('2024-04-01','4')])
        masked = self.report()
        for value in ['600001','合成样例','合成判据','2024-01-02','broker_id','daily_bars','record_id']:
            self.assertNotIn(value, json.dumps(masked, ensure_ascii=False))
        result = self.report(reveal=True,cash=True)
        self.assertEqual(result['total']['p'], '-30.00')
        self.assertEqual(result['cycles']['closed']['wins'], 2)
        self.assertEqual(result['cycles']['held']['losses'], 1)
        self.assertEqual(self.report(start='2024-03-02')['total']['p'], None)
        self.assertEqual(self.report(start='2024-04-02')['total']['p'], '0.00')

    def test_batch_matches_and_revisions(self):
        self.trade('buy','2024-01-02',10)
        self.trade('buy','2024-01-03',8)
        self.trade('sell','2024-01-05',12,qty=15)
        self.bars([('2024-01-04','11'),('2024-01-05','9')])
        r = self.report(reveal=True,cash=True)
        self.assertEqual([(t['type'],t['p']) for t in r['batches']], [('first','20.00'),('down','25.00')])
        self.assertIsNone(self.report(reveal=True)['batches'][1]['prior'])
        self.assertEqual(r['cycles']['held']['p'],'45.00')
        before = self.report(end='2024-01-04',reveal=True,cash=True)
        self.assertEqual(before['total']['p'],'40.00')
        self.ledger.correct_daily_bar('SH','600001','2024-01-05',{'close':'8','low':'8'},reason='合成更正',actor='fixture')
        self.assertEqual(self.report(reveal=True,cash=True)['total']['p'],'40.00')
        self.assertEqual(self.report(reveal=True,cash=True,start='2024-01-05')['total']['p'],'0.00')
        self.assertIsNone(self.report(end='2024-01-03')['total']['p'])
        with self.assertRaises(ValueError):
            self.report(end='2027-01-01')

    def test_same_window_censoring_and_equity_dates(self):
        from datetime import date,timedelta
        self.trade('buy','2024-01-02',10)
        rows=[((date(2024,1,2)+timedelta(days=i)).isoformat(),str(10+i/10)) for i in range(61)]
        self.bars(rows)
        result = self.report()['events']['first']
        self.assertEqual([x['median'] for x in result['stats']],[5,20,60])
        self.assertEqual(self.report(end=rows[59][0])['events']['first']['excluded'],{'short':1})
        self.ledger.add_dividend(exchange='SH',code='600001',amount='3',actor='fixture',
                                 occurred_at='2024-01-16T12:00:00',record_date='2024-01-11')
        self.assertEqual(self.report()['events']['first']['excluded'],{'rights':1})
        self.assertEqual(self.report(reveal=True,cash=True)['total']['p'],'63.00')
        self.assertEqual(self.report(asset='fund')['securities'],[])

    def test_private_decisions_atomic_and_versioned(self):
        from mywellife.stock_decisions import save_decision
        note = dict(intent='计划内分批',basis='仅供本次模拟',invalid='原条件消失',due='',budget='80',reviewed=False)
        args = dict(operation='fixture-request-A', decision=note)
        def add():
            return self.trade('buy','2024-01-03',10)
        rid = save_decision(self.ledger,args,add)
        self.assertEqual(save_decision(self.ledger,args,add),rid)
        self.assertEqual(len(self.ledger.snapshot()['records']),2)
        with self.assertRaises(ValueError):
            save_decision(self.ledger,{**args,'decision':dict(note,basis='修改')},add)
        self.assertNotIn(note['basis'],str(self.ledger.snapshot()))
        self.assertNotIn('journal',self.report())
        record = self.report(reveal=True,cash=True,journal=True)['journal']['items'][0]
        for options in (dict(reveal=True,journal=True),dict(reveal=True,cash=True),dict(cash=True,journal=True)):
            scoped = self.report(**options)
            self.assertNotIn('journal',scoped)
            self.assertNotIn(note['basis'],str(scoped))
        self.assertTrue(record['over'])
        self.assertEqual(record['notes'][0]['origin'],'事后补记')
        save_decision(self.ledger,dict(args,operation='fixture-request-B',record_id=rid,version=1,revision=0))
        with self.assertRaises(ValueError):
            save_decision(self.ledger,dict(args,operation='fixture-request-C',record_id=rid,version=1,revision=0))
        with self.assertRaises(ValueError):
            save_decision(self.ledger,dict(args,operation='fixture-request-D',decision=dict(note,due='2023-02-01')),add)
        self.assertEqual(len(self.report(reveal=True,cash=True,journal=True)['journal']['items'][0]['notes']),2)
        self.assertEqual(len(self.ledger.snapshot()['records']),2)
