"""One SQLite transaction for business writes, optimistic versions and receipts.

JSON bridge receipts are a separate store. A committed SQLite receipt lets a
retry finish that receipt without replaying the stock mutation.
"""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json

_connection = ContextVar('stock_transaction_connection', default=None)


class StockCommandConflict(ValueError):
    pass


class StockTransactionMixin:
    @contextmanager
    def command_transaction(self):
        active = _connection.get()
        if active is not None and active[0] is self:
            yield active[1]
            return
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            token = _connection.set((self, connection))
            try:
                yield connection
            finally:
                _connection.reset(token)

    def stock_version(self, connection=None):
        if connection is None:
            with self.command_transaction() as connection:
                return self.stock_version(connection)
        self._market_schema(connection)
        self._history_schema(connection)
        # Original inputs plus every revision/audit prevent an ABA update from
        # making an old preview valid again. Previews and receipts are excluded.
        values = {table: connection.execute('SELECT * FROM ' + table + ' ORDER BY rowid').fetchall()
                  for table in ('stock_records', 'stock_revisions', 'stock_bars', 'stock_watchlist', 'stock_audit')}
        return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()

    def apply_command(self, operation_id, fingerprint, expected_version, callback, *, valid=True):
        if not isinstance(operation_id, str) or not operation_id or not isinstance(fingerprint, str):
            raise ValueError('Invalid operation identity')
        with self.command_transaction() as connection:
            connection.execute('CREATE TABLE IF NOT EXISTS stock_command_receipts (operation_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, result TEXT NOT NULL)')
            previous = connection.execute('SELECT fingerprint,result FROM stock_command_receipts WHERE operation_id=?', (operation_id,)).fetchone()
            if previous:
                if previous[0] != fingerprint:
                    raise StockCommandConflict('operation_conflict')
                return json.loads(previous[1])
            if not valid or expected_version != self.stock_version(connection):
                raise StockCommandConflict('stale_preview')
            result = callback()
            connection.execute('INSERT INTO stock_command_receipts VALUES (?,?,?)',
                               (operation_id, fingerprint, json.dumps(result, ensure_ascii=False)))
            return result
