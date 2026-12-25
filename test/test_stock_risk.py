import json
import tempfile
import unittest
from pathlib import Path

from mywellife.stock import StockLedger
from mywellife.stock_review import review
from mywellife.stock_decisions import save_decision


class DisciplineTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.book = StockLedger(Path(root.name)/'example.sqlite')
        self.book.add_funding('deposit','5000','2025-01-01T09:00:00',actor='test')

    def form(self, day, price='10', code='600001', time='10:00:00'):
        return dict(exchange='SH', code=code, quantity=10, price=price, fee='1',
                    occurred_at=f'2025-01-{day:02}T{time}')

    def buy(self, *args, **kwargs):
        return self.book.add_buy(**self.form(*args, **kwargs),actor='test',reason='模拟')

    def sell(self, day, price, code='600001', qty=10):
        data = dict(self.form(day,price,code),quantity=qty)
        self.book.add_sell(**data,actor='test',reason='模拟')

    def test_purchase_review(self):
        from mywellife.stock_risk import preview
        self.buy(2)
        self.buy(2,time='11:00:00')
        self.buy(3)
        self.sell(4,'12')
        self.buy(5)
        self.sell(9,'11',qty=30)
        prior = self.book.snapshot()
        check = preview(self.book,dict(self.form(6),amounts=True))
        self.assertEqual(check['number'],3)
        self.assertTrue(check['required'])
        self.assertEqual(check['after'],'505.00')
        self.assertEqual(preview(self.book,self.form(10))['number'],0)
        self.assertNotIn('after',preview(self.book,self.form(6)))
        self.assertEqual(prior,self.book.snapshot())

    def test_budget_confirmation_and_notes(self):
        from mywellife.stock_risk import preview, record_trade
        note = dict(basis='独立模拟依据',invalid='逻辑变化',intent='依据更新',budget='202',due='',reviewed=False,
                    expectation='模拟预期',fresh='待核实',impact='模拟损失',aligned='否')
        def submit(data):
            return record_trade(self.book,data,lambda:self.buy(3))
        save_decision(self.book,dict(operation='fixture-opening-id',decision=note),lambda:self.buy(2))
        form = dict(self.form(3),kind='buy',operation='fixture-next-buy',decision=dict(note,budget=''))
        save_decision(self.book,dict(operation='fixture-update-plan',record_id=2,version=1,revision=0,
                                     decision=dict(note,budget='')))
        hint = preview(self.book,form)
        self.assertEqual(hint['plan'],'at')
        for token in ('','stale'):
            with self.assertRaises(ValueError):
                submit(dict(form,ack=token))
        rid = submit(dict(form,ack=hint['tag']))
        self.assertEqual(rid,submit(dict(form,ack=hint['tag'])))
        self.assertEqual(len(self.book.snapshot()['records']),3)
        self.assertNotIn(note['impact'],str(self.book.snapshot()))
        self.assertNotIn(note['impact'],str(review(self.book,{},'2025-01-09')))
        journal = review(self.book,dict(reveal=True,cash=True,journal=True),'2025-01-09')['journal']
        entry = journal['items'][0]['notes'][0]
        self.assertEqual(entry['impact'],note['impact'])
        self.assertTrue(entry['check']['confirmed'])
        with self.assertRaises(ValueError):
            save_decision(self.book,dict(operation='fixture-note-test',decision=dict(note,fresh='invalid')),lambda:self.buy(5))

    def test_discipline_extremes_and_month(self):
        for num,price in enumerate(('14','7','11')):
            code = str(600001+num)
            self.buy(2+num*4,code=code)
            self.buy(3+num*4,code=code)
            self.sell(4+num*4,price,code,20)
        r = review(self.book,dict(reveal=True,cash=True),'2025-02-01')['discipline']
        self.assertEqual([r['afterLoss'],r['afterBoth']],['94.00','17.00'])
        self.assertEqual(r['add']['n'],3)
        self.assertEqual(r['add']['win'],'23.50')
        self.assertEqual(r['add']['loss'],'31.50')
        self.assertEqual(r['add']['ratio'],'1.34')
        fresh = review(self.book,dict(start='2025-02-01'),'2025-02-01')['discipline']
        self.assertEqual(fresh['add']['n'],0)
        self.assertIsNone(fresh['afterBoth'])
        self.buy(16)
        self.buy(17)
        hidden = review(self.book,{},'2025-02-01')['discipline']
        self.assertIsNone(hidden['afterLoss'])
        self.assertEqual(hidden['add']['missing'],1)
        self.assertIsNone(hidden['add']['ratio'])
        self.assertFalse(hidden['add']['larger'])
        self.assertNotIn('600001',json.dumps(hidden))
