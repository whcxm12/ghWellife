"""Exercise the public stock SQLite backup, verify and recovery commands."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest

from mywellife.stock import StockLedger


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'stock_sqlite.py'


class StockSQLiteCommandsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='stock-sqlite-test-')
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.live = self.root / 'live' / 'mywellife.json'
        self.ledger = StockLedger(self.live.with_suffix('.stock.sqlite3'))
        self.live.write_text('{"fixture": true}', encoding='utf-8')
        self.backup = self.root / 'backup'
        self.recovered = self.root / 'recovered' / self.live.name

    def command(self, *args, expected=0):
        result = subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                                check=False, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_recovers_committed_wal_data_and_retains_later_live_writes(self):
        with closing(sqlite3.connect(self.ledger.path)) as anchor:
            self.assertEqual(anchor.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
            anchor.execute('BEGIN')
            anchor.execute('SELECT count(*) FROM stock_records').fetchone()
            self.ledger.add_funding('deposit', '3000', '2026-12-12T09:00:00', actor='fixture')
            self.assertGreater(Path(str(self.ledger.path) + '-wal').stat().st_size, 32)
            receipt = self.command('backup', '--data-file', self.live, '--backup-dir', self.backup)
            self.assertEqual(receipt['source_journal_mode'], 'wal')
            self.ledger.add_funding('withdrawal', '125', '2026-12-12T10:00:00', actor='fixture')

        self.command('verify', '--backup-dir', self.backup)
        self.command('restore', '--backup-dir', self.backup, '--data-file', self.recovered)
        self.assertFalse(self.recovered.exists())
        self.assertEqual(self.live.read_text(encoding='utf-8'), '{"fixture": true}')
        self.assertEqual(self.ledger.snapshot()['cash'], '2875.00')
        recovered = self.recovered.with_suffix('.stock.sqlite3')
        self.assertEqual(StockLedger(recovered).snapshot()['cash'], '3000.00')
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(self.backup.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(recovered.stat().st_mode), 0o600)



    def test_rejects_insecure_backup_permissions(self):
        if os.name != 'posix':
            self.skipTest('Windows uses the private parent directory ACL')
        self.command('backup', '--data-file', self.live, '--backup-dir', self.backup)
        self.backup.chmod(0o755)
        result = self.command('verify', '--backup-dir', self.backup, expected=2)
        self.assertEqual(result['status'], 'blocked')


    def test_refuses_to_restore_over_existing_data(self):
        self.command('backup', '--data-file', self.live, '--backup-dir', self.backup)
        result = self.command('restore', '--backup-dir', self.backup, '--data-file', self.live, expected=2)
        self.assertEqual(result['status'], 'blocked')
        self.assertEqual(self.live.read_text(encoding='utf-8'), '{"fixture": true}')
        self.assertTrue(self.ledger.path.exists())

    def test_rejects_altered_backup_without_publishing_partial_recovery(self):
        self.command('backup', '--data-file', self.live, '--backup-dir', self.backup)
        database = self.backup / 'stock.sqlite3'
        with database.open('r+b') as handle:
            handle.write(b'corrupt')
        self.command('verify', '--backup-dir', self.backup, expected=2)
        self.command('restore', '--backup-dir', self.backup, '--data-file', self.recovered, expected=2)
        self.assertFalse(self.recovered.parent.exists())

    def test_rejects_restore_with_stale_sidecar(self):
        self.command('backup', '--data-file', self.live, '--backup-dir', self.backup)
        (self.backup / 'stock.sqlite3-wal').touch()
        self.command('restore', '--backup-dir', self.backup, '--data-file', self.recovered, expected=2)
        self.assertFalse(self.recovered.parent.exists())

    def test_first_release_does_not_create_stock_data_when_backup_source_is_absent(self):
        first_run = self.root / 'first-run' / 'mywellife.json'
        self.command('backup', '--data-file', first_run, '--backup-dir', self.backup, expected=2)
        self.assertFalse(first_run.parent.exists())
        self.assertFalse(self.backup.exists())
