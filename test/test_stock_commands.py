"""Public transaction seam shared by stock commands and workbook commands."""
from pathlib import Path
import tempfile
import unittest
from mywellife.audit import audit_context
from mywellife.stock import StockLedger
from mywellife.stock_transactions import StockCommandConflict
from mywellife.xlsx import workbook


class StockCommandTransactionsTests(unittest.TestCase):
    def test_business_batch_failure_rolls_back_every_record_audit_and_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger = StockLedger(Path(folder) / 'fixture.sqlite3')
            before = ledger.snapshot()
            version = ledger.stock_version()
            def batch():
                ledger.add_funding('deposit', '100', '2026-01-01T09:00:00', actor='bound-owner', platform='feishu')
                ledger.add_funding('withdrawal', '200', '2026-01-02T09:00:00', actor='bound-owner', platform='feishu')
                return {'saved': True}
            with self.assertRaises(ValueError):
                ledger.apply_command('fictional-batch', 'fictional-fingerprint', version, batch)
            self.assertEqual(ledger.snapshot(), before)
            self.assertEqual(ledger.stock_version(), version)
            result = ledger.apply_command('fictional-batch', 'fictional-fingerprint', version,
                lambda: ledger.add_funding('deposit', '100', '2026-01-01T09:00:00', actor='bound-owner', platform='feishu'))
            self.assertEqual(ledger.snapshot()['cash'], '100.00')
            self.assertEqual(ledger.apply_command('fictional-batch', 'fictional-fingerprint', version, batch), result)
            self.assertEqual(ledger.snapshot()['cash'], '100.00')
            with self.assertRaises(StockCommandConflict):
                ledger.apply_command('fictional-batch', 'different-owner-fingerprint', version, batch)

    def test_workbook_confirmation_and_idempotent_result_share_outer_transaction(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger = StockLedger(Path(folder) / 'fixture.sqlite3')
            headers = ledger.workbook_headers()
            row = ['deposit', '100', '2026-01-01T09:00:00', '', '', '']
            preview = ledger.preview_workbook(workbook({'资金':[headers['资金'], row]}))
            version = ledger.stock_version()
            def confirm():
                return ledger.confirm_workbook(preview['token'], [{'sheet':'资金', 'row':2}], actor='bound-owner', platform='feishu')
            with audit_context(actor='bound-owner', platform='feishu', source_reference='fictional-workbook-message'):
                result = ledger.apply_command('fictional-workbook', 'bound-content-fingerprint', version, confirm)
            self.assertEqual(result['saved'], 1)
            self.assertEqual(ledger.snapshot()['cash'], '100.00')
            self.assertEqual(ledger.snapshot()['audit'][-1]['source_reference'], 'fictional-workbook-message')
            self.assertEqual(ledger.apply_command('fictional-workbook', 'bound-content-fingerprint', version, confirm), result)
            self.assertEqual(len(ledger.history()['records']), 1)
