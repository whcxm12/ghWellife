"""Create, verify or recover a standalone MyWellife stock SQLite backup."""
import argparse
import ctypes
import errno
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import time

def ordinary_path(path):
    path = Path(os.path.abspath(path))
    for part in (path, *path.parents):
        if part.exists() or part.is_symlink():
            info = part.lstat()
            if part.is_symlink() or getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 1024):
                raise ValueError('Links and reparse points are not backup storage')
    return path


def publish_directory(source, target):
    # POSIX rename can replace an empty directory. Explicit no-replace is required.
    if os.name == 'nt':
        os.rename(source, target)
    elif sys.platform.startswith('linux'):
        libc = ctypes.CDLL(None, use_errno=True)
        rename = libc.renameat2
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        if rename(-100, os.fsencode(source), -100, os.fsencode(target), 1):
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code))
    else:
        raise OSError(errno.ENOTSUP, 'Atomic no-replace publishing is unsupported on this platform')


BACKUP_DATABASE = 'stock.sqlite3'
MANIFEST = 'manifest.json'
SIDECAR_SUFFIXES = ('-wal', '-shm', '-journal')
JOURNAL_MODES = {'delete', 'truncate', 'persist', 'memory', 'wal', 'off'}


def stock_path(data_file):
    return ordinary_path(Path(data_file).with_suffix('.stock.sqlite3'))


def sha256_file(path):
    digest = sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def private_file(path):
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb')


def sync(handle):
    handle.flush()
    os.fsync(handle.fileno())


def sync_directory(path):
    if os.name == 'posix':
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def require_private(path):
    if os.name == 'posix' and stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise ValueError('Stock backup permissions allow group or other access')


def read_database(path):
    return sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=5)


def check_database(database):
    if not database.is_file():
        raise ValueError('Standalone stock database is missing')
    for suffix in SIDECAR_SUFFIXES:
        sidecar = database.with_name(database.name + suffix)
        if sidecar.exists() or sidecar.is_symlink():
            raise ValueError('Standalone stock database has a sidecar')
    with closing(read_database(database)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        if db.execute('PRAGMA journal_mode').fetchone()[0] != 'delete':
            raise ValueError('Standalone stock database requires DELETE journal mode')
        if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise ValueError('Stock database integrity check failed')
        if db.execute('PRAGMA foreign_key_check').fetchone() is not None:
            raise ValueError('Stock database foreign key check failed')
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if not {'stock_records', 'stock_audit'} <= tables:
            raise ValueError('Stock database schema is missing')
        db.execute('SELECT id, payload FROM stock_records LIMIT 0').fetchall()
        db.execute('SELECT id, payload FROM stock_audit LIMIT 0').fetchall()


def online_copy(source, destination):
    with private_file(destination):
        pass
    deadline = time.monotonic() + 120

    def check_deadline(_status, _remaining, _total):
        if time.monotonic() >= deadline:
            raise ValueError('Timed out while copying the stock snapshot')

    # Pin a read transaction before taking the snapshot. A WAL reader sees
    # committed pages even when they have yet to reach the main file.
    with closing(read_database(source)) as reader, closing(sqlite3.connect(destination)) as writer:
        reader.execute('BEGIN')
        reader.execute('SELECT count(*) FROM sqlite_master').fetchone()
        mode = reader.execute('PRAGMA journal_mode').fetchone()[0]
        reader.backup(writer, pages=256, sleep=0.05, progress=check_deadline)
        if writer.execute('PRAGMA journal_mode=DELETE').fetchone()[0] != 'delete':
            raise ValueError('Could not make the snapshot a standalone database')
    return mode


def backup(data_file, directory):
    database = stock_path(data_file)
    if not database.is_file():
        raise ValueError('No stock database exists for the configured data file')
    for suffix in SIDECAR_SUFFIXES:
        path = ordinary_path(database.with_name(database.name + suffix))
        if path.exists() and not path.is_file():
            raise ValueError('Stock database sidecar is not a regular file')
    directory = ordinary_path(directory)
    if directory.exists():
        raise ValueError('Choose a new backup directory')
    with tempfile.TemporaryDirectory(prefix='.stock-backup-', dir=directory.parent) as staging:
        scratch = Path(staging)
        copy = scratch / BACKUP_DATABASE
        mode = online_copy(database, copy)
        check_database(copy)
        with copy.open('r+b') as handle:
            sync(handle)
        manifest = {'schema': 1, 'file': BACKUP_DATABASE, 'size': copy.stat().st_size,
                    'sha256': sha256_file(copy), 'source_journal_mode': mode}
        with private_file(scratch / MANIFEST) as handle:
            handle.write(json.dumps(manifest, sort_keys=True).encode('utf-8') + b'\n')
            sync(handle)
        sync_directory(scratch)
        publish_directory(scratch, directory)
        sync_directory(directory.parent)
    return manifest


def verify(directory):
    directory = ordinary_path(directory)
    require_private(directory)
    manifest_path = ordinary_path(directory / MANIFEST)
    if not manifest_path.is_file():
        raise ValueError('Stock backup manifest is missing')
    require_private(manifest_path)
    manifest = json.loads(manifest_path.read_bytes())
    if (not isinstance(manifest, dict)
            or set(manifest) != {'schema', 'file', 'size', 'sha256', 'source_journal_mode'}
            or type(manifest['schema']) is not int or manifest['schema'] != 1
            or manifest['file'] != BACKUP_DATABASE
            or type(manifest['size']) is not int or manifest['size'] <= 0
            or not isinstance(manifest['sha256'], str)
            or not re.fullmatch('[0-9a-f]{64}', manifest['sha256'])
            or not isinstance(manifest['source_journal_mode'], str)
            or manifest['source_journal_mode'] not in JOURNAL_MODES):
        raise ValueError('Stock backup manifest is invalid')
    database = ordinary_path(directory / BACKUP_DATABASE)
    match_snapshot(database, manifest)
    return manifest


def match_snapshot(database, manifest):
    if (not database.is_file() or database.stat().st_size != manifest['size']
            or sha256_file(database) != manifest['sha256']):
        raise ValueError('Stock database checksum or size differs from its manifest')
    require_private(database)
    check_database(database)


def restore(directory, data_file):
    destination = stock_path(data_file)
    target = destination.parent
    if target.exists():
        raise ValueError('Choose a data file in a new directory for recovery')
    manifest = verify(directory)
    with tempfile.TemporaryDirectory(prefix='.stock-restore-', dir=target.parent) as staging:
        scratch = Path(staging)
        recovered = scratch / destination.name
        with ordinary_path(directory / BACKUP_DATABASE).open('rb') as reader, private_file(recovered) as writer:
            shutil.copyfileobj(reader, writer)
            sync(writer)
        match_snapshot(recovered, manifest)
        sync_directory(scratch)
        publish_directory(scratch, target)
        sync_directory(target.parent)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    for action in ('backup', 'verify', 'restore'):
        command = actions.add_parser(action)
        command.add_argument('--backup-dir', required=True, type=Path)
        if action != 'verify':
            command.add_argument('--data-file', required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.action == 'backup':
            manifest = backup(args.data_file, args.backup_dir)
        elif args.action == 'verify':
            manifest = verify(args.backup_dir)
        else:
            manifest = restore(args.backup_dir, args.data_file)
        result = {'status': 'passed', 'action': args.action, 'integrity': 'passed',
                  'source_journal_mode': manifest['source_journal_mode']}
    except (OSError, sqlite3.Error, ValueError, UnicodeError) as error:
        # SQLite and OS exception text may contain private filesystem paths.
        reason = (str(error) if type(error) is ValueError
                  else 'Stock backup or recovery I/O, SQLite or manifest error')
        print(json.dumps({'status': 'blocked', 'action': args.action, 'reason': reason}))
        return 2
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    sys.exit(main())
