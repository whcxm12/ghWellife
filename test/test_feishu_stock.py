"""Actual HTTP bridge and shared ledger; all identities and money are fictional."""
import json
import secrets
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from mywellife.app import Account, create_server
from mywellife.feishu import FeishuConfig


class StockHTTPTests(unittest.TestCase):
    def test_statistics_match_web_modules_and_default_profit_uses_server_date(self):
        from datetime import datetime
        import http.cookiejar
        fixed=datetime.fromisoformat('2026-02-12T12:00:00+08:00')
        handler=self.server.RequestHandlerClass
        handler.now=fixed
        handler.feishu_query.now=fixed
        client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        base=f'http://127.0.0.1:{self.server.server_port}/mywellife/api/'
        def web(path,data=None):
            req=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
            with client.open(req) as response:return json.loads(response.read())
        token=web('session')['csrf_token']
        web('login',dict(username='fixture',password='synthetic-browser-only',csrf_token=token))
        self.assertEqual(web('stock/profit')['anchor'],'2026-02-12')
        status,result=self.command('statistics.query')
        self.assertEqual(status,200)
        self.assertEqual(result['result']['sections'],web('dashboard')['sections'])

    def test_original_entitlement_cycle_includes_later_bonus(self):
        ledger=self.ledger
        ledger.add_funding('deposit','5000','2026-01-01T09:00:00',actor='demo')
        common=dict(exchange='SH',code='600000',actor='demo')
        ledger.add_buy(**common,quantity=100,price='10',fee='0',reason='样例',occurred_at='2026-01-02T10:00:00')
        ledger.add_sell(**common,quantity=100,price='11',fee='0',reason='样例',occurred_at='2026-01-03T10:00:00')
        ledger.add_bonus_shares(**common,quantity=10,record_date='2026-01-02',occurred_at='2026-01-04T10:00:00')
        status,result=self.command('stock.query',dict(exchange='SH',code='600000',cycle_id=2))
        self.assertEqual(status,200)
        self.assertEqual([r['id'] for r in result['result']['snapshot']['records']],[2,3,4])

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / 'state.json'
        self.config = FeishuConfig(secrets.token_urlsafe(32), 'fictional-owner', 'fictional-dm')
        self.server = create_server(port=0, account=Account('fixture', 'synthetic-browser-only'),
                                  data_file=self.path, feishu_config=self.config)
        self.worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.worker.start()
        self.ledger = self.server.RequestHandlerClass.stock_module.ledger
        self.tm = self.server.RequestHandlerClass.task_management
        self.sequence = 0

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.worker.join()
        self.folder.cleanup()

    def command(self, action=None, payload=None, *, confirm=None, request_id=None, **identity):
        self.sequence += 1
        data = dict(request_id=request_id or f'fictional-{self.sequence}', sender_id='fictional-owner',
                    chat_id='fictional-dm', chat_type='p2p')
        data.update(identity)
        data.update({'confirm': confirm} if confirm else {'action': action, 'payload': payload or {}})
        request = urllib.request.Request(f'http://127.0.0.1:{self.server.server_port}/mywellife/api/feishu/command',
            json.dumps(data).encode(), {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + self.config.bridge_token})
        try: response = urllib.request.urlopen(request)
        except urllib.error.HTTPError as error: response = error
        with response: return response.status, json.loads(response.read())

    def saved(self, action, payload):
        status, response = self.command(action, payload)
        self.assertEqual(status, 200, response)
        if response['outcome'] == 'confirmation_required':
            status, response = self.command(confirm=response['preview_id'])
            self.assertEqual(status, 200, response)
        return response['result']

    def test_add_preview_shared_web_ledger_and_message_audit(self):
        status, preview = self.command('stock.funding', dict(kind='deposit', amount='5000', occurred_at='2026-01-01T09:00:00'))
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview['outcome'], 'confirmation_required')
        self.assertEqual(self.ledger.snapshot()['cash'], '0.00')
        status, result = self.command(confirm=preview['preview_id'], request_id='fictional-deposit-confirm')
        self.assertEqual(status, 200, result)
        self.assertEqual(self.ledger.snapshot()['cash'], '5000.00')
        event = self.ledger.snapshot()['audit'][-1]
        self.assertEqual(event['source_reference'], 'fictional-deposit-confirm')
        self.assertEqual(event['platform'], 'feishu')
        self.assertEqual(event['object_id'], result['result']['record']['id'])
        self.assertEqual(self.command('stock.query')[1]['result']['snapshot']['cash'], '5000.00')

    def test_history_and_export_projection_preserve_version_and_export_message_source(self):
        from mywellife.audit import audit_context
        self.saved('stock.funding', dict(kind='deposit', amount='5000', occurred_at='2026-01-01T09:00:00'))
        version = self.command('stock.query')[1]['result']['version']
        self.saved('stock.correct', dict(record_id=1, changes={'amount':'6000'}, reason='Fictional correction', version=version))
        history = self.command('stock.history.query')[1]['result']
        self.assertEqual(history['history']['records'][0]['original']['amount'], '5000')
        self.assertEqual(history['history']['records'][0]['effective']['amount'], '6000')
        self.assertEqual(history['history'], self.ledger.history())
        view = self.ledger.export_view({'kind':'funding', 'end':'2026-01-31'})
        self.assertEqual(view['records'][0]['amount'], '6000')
        self.assertEqual(self.command('stock.query')[1]['result']['version'], history['version'])
        with audit_context(actor='bound-owner', platform='feishu', source_reference='fictional-export-message'):
            body = self.ledger.export_workbook({'kind':'funding', 'end':'2026-01-31'}, actor='bound-owner', platform='feishu')
        self.assertTrue(body.startswith(b'PK'))
        event = self.command('stock.query')[1]['result']['snapshot']['audit'][-1]
        self.assertEqual(event['operation'], 'export')
        self.assertEqual(event['source_reference'], 'fictional-export-message')
        self.assertEqual(event['after']['record_ids'], [1])
        self.assertNotEqual(self.command('stock.query')[1]['result']['version'], history['version'])

    def test_missing_fields_and_identity_rejection_do_not_project_private_state(self):
        status, response = self.command('stock.buy', {'exchange':'SH', 'code':'600001'})
        self.assertEqual(status, 400)
        self.assertEqual(response['error'], 'fields_required')
        self.assertIn('reason', response['fields'])
        before = self.ledger.snapshot()
        for identity in ({'chat_type':'group'}, {'sender_id':'fictional-stranger'}, {'chat_id':'fictional-other'}):
            status, response = self.command('stock.query', **identity)
            self.assertEqual((status, response['error']), (403, 'bound_dm_required'))
            self.assertNotIn('snapshot', response)
        self.assertEqual(self.ledger.snapshot(), before)
        self.assertEqual(self.command('stock.buy', {'actor':'forged'})[0], 400)
        public = self.command('stock.query')[1]
        for private in ('bridge_token', 'sender_id', 'chat_id', 'stock_command_receipts', 'feishu_commands', 'audit_recovery'):
            self.assertNotIn(private, json.dumps(public))

    def test_direct_correction_receipt_failure_restart_replay_and_payload_conflict(self):
        self.saved('stock.funding', dict(kind='deposit', amount='5000', occurred_at='2026-01-01T09:00:00'))
        version = self.command('stock.query')[1]['result']['version']
        payload = dict(record_id=1, changes={'amount':'6000'}, reason='Fictional correction', version=version)
        blocker = self.path.with_suffix('.json.tmp'); blocker.mkdir()
        try: self.assertEqual(self.command('stock.correct', payload, request_id='fictional-edit-retry')[0], 503)
        finally: blocker.rmdir()
        self.assertEqual(self.ledger.snapshot()['cash'], '6000.00')
        self.server.shutdown(); self.server.server_close(); self.worker.join()
        self.server = create_server(port=0, account=Account('fixture', 'synthetic-browser-only'),
                                  data_file=self.path, feishu_config=self.config)
        self.worker = threading.Thread(target=self.server.serve_forever, daemon=True); self.worker.start()
        self.ledger = self.server.RequestHandlerClass.stock_module.ledger
        self.assertEqual(self.command('stock.correct', dict(payload, changes={'amount':'7000'}), request_id='fictional-edit-retry')[0], 409)
        self.assertEqual(self.command('stock.correct', payload, request_id='fictional-edit-retry')[0], 200)
        self.assertEqual(self.ledger.snapshot()['cash'], '6000.00')
        changes = self.ledger.history()['changes']
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]['source_reference'], 'fictional-edit-retry')

    def test_cross_module_and_system_audit_keep_message_source(self):
        from datetime import datetime
        from mywellife.stock import BEIJING
        self.tm.generate_daily_plan(datetime.now(BEIJING).replace(hour=23, minute=59))
        idea = self.saved('idea', {'text':'Fictional source task'})['id']
        self.saved('idea-task', {'id':idea})
        status, result = self.command('workspace.query', request_id='fictional-refresh-source')
        self.assertEqual(status, 200, result)
        events = self.command('audit.query')[1]['result']['events']
        automatic = [e for e in events if e['platform'] == 'system' and e['source_reference'] == 'fictional-refresh-source']
        self.assertTrue(automatic)
        self.assertTrue(all(e['source_reference'] == 'fictional-refresh-source' for e in automatic))
        self.assertTrue(any(e['object_type'] == 'task' and e['platform'] == 'feishu' and e['source_reference'] for e in events))
        preview = self.command('goals.create', dict(period_type='month', period='2026-12', title='Fictional goal',
            completion_criterion='Done', kind='qualitative', target_value='', monthly_goal_id=''))[1]
        self.assertEqual(self.command(confirm=preview['preview_id'], request_id='fictional-goal-source')[0], 200)
        events = self.command('goals.query')[1]['result']['audit_events']
        self.assertEqual(events[-1]['source_reference'], 'fictional-goal-source')

    def test_price_dates_formula_daily_bar_correction_and_stale_preview(self):
        from mywellife.xlsx import workbook
        self.saved('stock.funding', dict(kind='deposit', amount='5000', occurred_at='2026-01-01T09:00:00'))
        self.saved('stock.buy', dict(exchange='SH', code='600001', quantity=100, price='10', fee='2',
            reason='Fictional purchase', occurred_at='2026-01-02T09:00:00'))
        sale = dict(exchange='SH', code='600001', quantity=50, price='13', fee='0',
            reason='Fictional sale', occurred_at='2026-01-12T09:00:00')
        preview = self.command('stock.sell', sale)[1]
        content = workbook({'日K':[self.ledger.daily_bar_headers(), ['SH','600001','Fictional','2026-01-10','14','14','13','14','100']]})
        market = self.ledger.preview_daily_bars(content)
        self.ledger.confirm_daily_bars(market['token'], [2], actor='owner')
        self.assertEqual(self.command(confirm=preview['preview_id'])[0], 409)
        query = self.command('stock.query', {'cutoff':'2026-01-31'})[1]['result']
        self.assertEqual(query['snapshot']['valuation_date'], '2026-01-31')
        self.assertEqual(query['snapshot']['holdings'][0]['price_date'], '2026-01-10')
        report = self.command('stock.period.query', {'period':'month', 'anchor':'2026-01-12'})[1]['result']['report']
        self.assertEqual(report['total']['profit'], '398.00')
        self.assertEqual(report, self.ledger.period_profit('month', '2026-01-12'))
        bar = dict(exchange='SH', code='600001', day='2026-01-10', reason='Fictional price correction', version=query['version'])
        self.saved('stock.bar.correct', dict(bar, changes={'close':'13'}))
        self.assertEqual(self.command('stock.period.query', {'period':'month', 'anchor':'2026-01-12'})[1]['result']['report']['total']['profit'], '298.00')
        bar['version'] = self.command('stock.query')[1]['result']['version']
        self.saved('stock.bar.void', bar)
        self.assertFalse(self.command('stock.query')[1]['result']['snapshot']['valuation_complete'])
        bar['version'] = self.command('stock.query')[1]['result']['version']
        self.saved('stock.bar.restore', bar)
        self.assertEqual(self.ledger.snapshot()['holdings'][0]['close'], '13')

    def test_web_change_invalidates_preview_and_failed_json_receipt_retries_once(self):
        payload = dict(kind='deposit', amount='5000', occurred_at='2026-01-01T09:00:00')
        preview = self.command('stock.funding', payload)[1]
        self.ledger.add_funding('deposit', '100', '2025-12-31T09:00:00', actor='owner')
        self.assertEqual(self.command(confirm=preview['preview_id'])[0], 409)
        self.assertEqual(self.ledger.snapshot()['cash'], '100.00')
        preview = self.command('stock.funding', payload)[1]
        blocker = self.path.with_suffix('.json.tmp'); blocker.mkdir()
        try:
            self.assertEqual(self.command(confirm=preview['preview_id'], request_id='fictional-retry')[0], 503)
        finally: blocker.rmdir()
        self.assertEqual(self.ledger.snapshot()['cash'], '5100.00')
        self.assertEqual(self.command(confirm=preview['preview_id'], request_id='fictional-retry')[0], 200)
        self.assertEqual(self.command(confirm=preview['preview_id'])[0], 200)
        self.assertEqual(self.ledger.snapshot()['cash'], '5100.00')
        self.assertEqual(len(self.ledger.history()['records']), 2)

    def test_fifo_period_formula_correction_void_restore_and_failed_change_atomicity(self):
        self.saved('stock.funding', dict(kind='deposit', amount='5000', occurred_at='2026-01-01T09:00:00'))
        trade = dict(exchange='SH', code='600001', name='Fictional', quantity=100, price='10', fee='2',
                     reason='Fictional purchase', occurred_at='2026-01-02T09:00:00')
        first = self.saved('stock.buy', trade)['record']['id']
        self.saved('stock.buy', dict(trade, price='12', fee='3', occurred_at='2026-01-03T09:00:00'))
        sell = self.saved('stock.sell', dict(trade, quantity=150, price='13', fee='4.50', occurred_at='2026-01-04T09:00:00'))['record']['id']
        query = self.command('stock.query')[1]['result']
        self.assertEqual(query['snapshot']['cash'], '4740.50')
        self.assertEqual(query['snapshot']['holdings'][0]['quantity'], 50)
        self.assertFalse(query['snapshot']['valuation_complete'])
        report = self.command('stock.period.query', {'period':'month', 'anchor':'2026-01-12'})[1]['result']['report']
        self.assertEqual(report, self.ledger.period_profit('month', '2026-01-12'))
        self.assertEqual(report['total']['realized'], '342.00')
        self.assertIsNone(report['total']['profit'])
        before = self.ledger.snapshot()
        invalid = dict(record_id=first, changes={'quantity':1}, reason='Fictional correction', version=query['version'])
        self.assertEqual(self.command('stock.correct', invalid)[0], 400)
        self.assertEqual(self.ledger.snapshot(), before)
        self.saved('stock.correct', dict(record_id=sell, changes={'quantity':100}, reason='Fictional correction', version=query['version']))
        self.assertEqual(self.ledger.snapshot()['holdings'][0]['quantity'], 100)

        self.assertEqual(self.command('stock.correct', invalid)[0], 409)
        version = self.command('stock.query')[1]['result']['version']
        self.saved('stock.void', dict(record_id=sell, reason='Fictional void', version=version))
        voided = self.command('stock.history.query', {'voided':True})[1]['result']
        self.assertEqual([r['id'] for r in voided['history']['records']], [sell])
        self.saved('stock.restore', dict(record_id=sell, reason='Fictional restore', version=voided['version']))
        self.assertEqual(self.ledger.snapshot()['holdings'][0]['quantity'], 100)

    def test_distributions_repo_return_retry_funding_and_watch_share_business_rules(self):
        self.saved('stock.funding', dict(kind='deposit', amount='20000', occurred_at='2026-01-01T09:00:00'))
        self.saved('stock.watch', dict(exchange='SZ', code='000001', name='Fictional watch'))
        self.assertEqual(self.command('stock.query')[1]['result']['snapshot']['watchlist'][0]['code'], '000001')
        trade = dict(exchange='SH', code='600001', name='Fictional', quantity=100, price='10', fee='0',
                     reason='Fictional purchase', occurred_at='2026-01-02T09:00:00')
        buy = self.saved('stock.buy', trade)['record']['id']
        common = dict(exchange='SH', code='600001', occurred_at='2026-01-03T09:00:00', record_date='2026-01-02')
        self.saved('stock.dividend', dict(common, amount='20'))
        self.saved('stock.dividend_tax', dict(common, amount='2', occurred_at='2026-01-04T09:00:00'))
        self.saved('stock.bonus_shares', dict(common, quantity=10, occurred_at='2026-01-05T09:00:00'))
        self.assertEqual(self.ledger.snapshot()['holdings'][0]['quantity'], 110)
        repo = self.saved('stock.repo', dict(code='204001', term_days=1, principal='10000', fee='1',
            reason='Fictional repo', occurred_at='2026-01-06T09:00:00', confirmation_id='fictional-repo'))['record']['id']
        preview = self.command('stock.repo_return', dict(repo_id=repo, amount='10002', interest='2',
            occurred_at='2026-01-07T09:00:00', confirmation_id='fictional-repo-return'))[1]
        blocker = self.path.with_suffix('.json.tmp'); blocker.mkdir()
        try: self.assertEqual(self.command(confirm=preview['preview_id'], request_id='fictional-return-confirm')[0], 503)
        finally: blocker.rmdir()
        self.assertEqual(self.command(confirm=preview['preview_id'], request_id='fictional-return-confirm')[0], 200)
        self.assertEqual(self.ledger.snapshot()['cash'], '19019.00')
        self.assertEqual(self.ledger.snapshot()['repo_occupied'], '0.00')
        self.assertEqual(self.ledger.snapshot()['repo_net_income'], '1.00')
        self.saved('stock.funding', dict(kind='withdrawal', amount='19', occurred_at='2026-01-08T09:00:00'))
        self.assertEqual(self.ledger.snapshot()['cash'], '19000.00')
        selected = self.command('stock.query', {'exchange':'SH', 'code':'600001', 'cycle_id':buy})[1]['result']
        self.assertEqual(len(selected['snapshot']['records']), 4)



if __name__ == '__main__': unittest.main()
