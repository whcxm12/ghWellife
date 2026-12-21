"""Persistence, Beijing trading cutoffs and audit isolation using disposable state."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from mywellife.app import run_scheduled_jobs
from mywellife.stock import BEIJING, StockLedger
from mywellife.task_management import TaskManagement
from mywellife.xlsx import workbook


class BusinessBoundaries(unittest.TestCase):
    def test_manual_summary_survives_job_delayed_result_and_restart(self):
        now = datetime.now(BEIJING).replace(hour=23, minute=58)
        day = now.date().isoformat()
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder) / 'tasks.json'
            tasks = TaskManagement(data)
            tasks.save_summary(day, '本人最后保存的总结')
            run_scheduled_jobs(tasks, now)
            tasks.save_generated_summary(day, '延迟返回的自动内容', '演示')
            restarted = TaskManagement(data)
            self.assertEqual(restarted.get_summary(day), '本人最后保存的总结')
            self.assertEqual(restarted.get_summary_state(day)['source'], 'manual')

    def test_only_confirmed_historical_reason_can_be_omitted(self):
        today = datetime.now(BEIJING).date()
        yesterday = today - timedelta(days=1)
        sheet = '股票成交'
        with tempfile.TemporaryDirectory() as folder:
            ledger = StockLedger(Path(folder) / 'temporary.sqlite3')
            ledger.add_funding('deposit', '5000', f'{yesterday}T08:00:00', actor='demo')

            def preview(day):
                row = ['buy', 'SH', '600000', '演示', f'{day}T09:30:00', '100', '10',
                       '0', '', '', '', '']
                content = workbook({sheet: [ledger.workbook_headers()[sheet], row]})
                return ledger.preview_workbook(content)['token']

            def confirm(key, approved):
                selected = dict(sheet=sheet, row=2, historical_reason_confirmed=approved)
                ledger.confirm_workbook(key, [selected], actor='demo')

            earlier, current = preview(yesterday), preview(today)
            for key, approved in [(current, True), (earlier, False)]:
                with self.assertRaisesRegex(ValueError, '缺少交易理由'):
                    confirm(key, approved)
                self.assertEqual(ledger.snapshot()['cash'], '5000.00')
            confirm(earlier, True)
            state = ledger.snapshot()
            self.assertEqual(state['cash'], '4000.00')
            self.assertEqual(state['records'][-1]['reason'], '历史理由不详')
            # Storage and public results are separate audit evidence.
            with ledger.connect() as connection:
                audit = ' '.join(row[0] for row in connection.execute('SELECT payload FROM stock_audit'))
            if any(key in audit or key in json.dumps(state) for key in (current, earlier)):
                self.fail('Temporary preview identifier appeared in audit or public state')

    def test_mixed_buy_sell_needs_confirmation_for_each_historical_row(self):
        day = datetime.now(BEIJING).date() - timedelta(days=2)
        sheet = '股票成交'
        with tempfile.TemporaryDirectory() as folder:
            ledger = StockLedger(Path(folder) / 'history.sqlite3')
            ledger.add_funding('deposit', '5000', f'{day}T08:00:00', actor='demo')
            trade_rows = [ledger.workbook_headers()[sheet]]
            for kind, offset in [('buy', 0), ('sell', 1)]:
                date = day + timedelta(days=offset)
                trade_rows.append([kind, 'SH', '600000', '示例', f'{date}T09:30:00',
                                   '100', '10', '0', '', '', '', ''])
            batch = ledger.preview_workbook(workbook({sheet: trade_rows}))
            rows = [dict(sheet=sheet, row=n, historical_reason_confirmed=True) for n in (2, 3)]
            for item in rows:
                item['historical_reason_confirmed'] = False
                with self.assertRaisesRegex(ValueError, '缺少交易理由'):
                    ledger.confirm_workbook(batch['token'], rows, actor='demo')
                self.assertEqual(len(ledger.snapshot()['records']), 1)
                item['historical_reason_confirmed'] = True
            ledger.confirm_workbook(batch['token'], rows, actor='demo')
            records = ledger.snapshot()['records'][1:]
            self.assertEqual([r['kind'] for r in records], ['buy', 'sell'])
            self.assertEqual([r['reason'] for r in records], ['历史理由不详'] * 2)
