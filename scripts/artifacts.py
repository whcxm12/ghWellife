"""Compare a Git commit or index tree with its QA and runtime tar archives."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile


def git(*args):
    return subprocess.check_output(['git', '--no-replace-objects', *args], stderr=subprocess.DEVNULL)


def inventory(tree):
    entries = {}
    for line in git('ls-tree', '-rz', tree).split(b'\0'):
        if not line:
            continue
        meta, name = line.decode().split('\t', 1)
        mode, kind, oid = meta.split()
        if kind != 'blob' or mode not in ('100644', '100755'):
            raise ValueError('unsupported member')
        entries[name] = (mode, oid)
    if not entries:
        raise ValueError('empty source')
    return entries


def create(package, entries):
    with tarfile.open(package, 'x:') as tar:
        for name, (mode, oid) in entries.items():
            data = git('cat-file', 'blob', oid)
            meta = tarfile.TarInfo(name)
            meta.mode = int(mode[-3:], 8)
            meta.size = len(data)
            tar.addfile(meta, io.BytesIO(data))


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 128), b''):
            h.update(chunk)
    return h.hexdigest()


def verify(package, entries):
    before = digest(package)
    pending = entries.copy()
    hashes = {}
    directories = {str(parent).replace('\\', '/') for name in pending for parent in Path(name).parents
                   if parent != Path('.')}
    with tarfile.open(package, 'r:') as tar:
        for item in tar:
            if item.isdir() and item.name in directories and item.mode in (0o755, 0o775):
                directories.remove(item.name)
                continue
            if not item.isfile() or item.name not in pending:
                raise ValueError('invalid or duplicate member')
            mode, oid = pending.pop(item.name)
            if item.mode not in ((0o755, 0o775) if mode == '100755' else (0o644, 0o664)):
                raise ValueError('mode drift')
            data = tar.extractfile(item).read()
            blob = hashlib.new('sha1' if len(oid) == 40 else 'sha256')
            blob.update(b'blob %d\0' % len(data))
            blob.update(data)
            if blob.hexdigest() != oid:
                raise ValueError('blob drift')
            hashes[item.name] = hashlib.sha256(data).hexdigest()
    if pending or digest(package) != before:
        raise ValueError('incomplete or changed archive')
    return dict(files=len(hashes), sha256=before, members=hashes)


def compare(source, qa, runtime, generate):
    if not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', source):
        raise ValueError('expected full object id')
    kind = git('cat-file', '-t', source).decode().strip()
    if kind not in ('commit', 'tree'):
        raise ValueError('expected commit or tree')
    tree = git('rev-parse', source + '^{tree}').decode().strip()
    subtree = git('rev-parse', tree + ':mywellife').decode().strip()
    entries = inventory(tree)
    subset = {name: value for name, value in entries.items() if name.startswith('mywellife/')}
    if not subset or qa.resolve() == runtime.resolve():
        raise ValueError('missing runtime or ambiguous output')
    if generate:
        if qa.exists() or runtime.exists():
            raise ValueError('use fresh output paths')
        create(qa, entries)
        create(runtime, subset)
    return dict(status='passed', source=source, kind=kind, tree=tree, runtime_tree=subtree,
                qa=verify(qa, entries), runtime=verify(runtime, subset))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('qa', type=Path)
    parser.add_argument('runtime', type=Path)
    parser.add_argument('--create', action='store_true')
    args = parser.parse_args()
    try:
        print(json.dumps(compare(args.source, args.qa, args.runtime, args.create), sort_keys=True))
    except (ValueError, OSError, subprocess.SubprocessError, tarfile.TarError) as error:
        print(json.dumps(dict(status='failed', reason=type(error).__name__)))
        sys.exit(1)
