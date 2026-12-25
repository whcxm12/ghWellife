"""Public contracts for source verification and local delivery checks."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Delivery(unittest.TestCase):
    def test_runtime_excludes_retired_server_pages(self):
        static = ROOT / 'mywellife/static'
        self.assertFalse(list(static.glob('*.html')))
        self.assertFalse((static / 'app.css').exists())
        self.assertFalse(list(static.glob('vendor/bootstrap-*')))
        self.assertTrue((static / 'frontend/index.html').is_file())

    def test_preflight_rejects_dependency_and_line_drift(self):
        from scripts.preflight import inputs
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d = root / 'frontend'
            d.mkdir()
            lock = d / 'package-lock.json'
            pkg = d / 'package.json'
            pkg.write_bytes(b'{"dependencies":{"vue":"3"}}')
            lock.write_bytes(b'{"lockfileVersion":3,"packages":{"":{}}}')
            with self.assertRaises(ValueError):
                inputs(root)
            lock.write_bytes(b'{"lockfileVersion":3,"packages":{"":{"dependencies":{"vue":"3"}}}}')
            self.assertEqual(len(inputs(root)['lock']), 64)
            pkg.write_bytes(pkg.read_bytes() + b'\r\n')
            with self.assertRaises(ValueError):
                inputs(root)

    def test_archives_distinguish_root_from_runtime_and_reject_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}

            def run(*args):
                return subprocess.check_output(args, cwd=path, env=env).decode().strip()
            run('git', 'init', '--quiet')
            (path / 'mywellife').mkdir()
            (path / 'mywellife/item').write_bytes(b'abc')
            (path / 'doc').write_bytes(b'abc')
            run('git', 'add', 'doc', 'mywellife/item')
            tree = run('git', 'write-tree')
            command = [sys.executable, str(ROOT / 'scripts/artifacts.py'), tree, 'qa.tar', 'runtime.tar']
            result = json.loads(run(*command, '--create'))
            self.assertEqual(result['tree'], tree)
            self.assertEqual(result['runtime_tree'], run('git', 'rev-parse', tree + ':mywellife'))
            self.assertEqual(result['qa']['files'], 2)
            self.assertEqual(result['runtime']['files'], 1)
            self.assertEqual(result, json.loads(run(*command)))
            with tarfile.open(path / 'runtime.tar', 'w') as tar:
                directory = tarfile.TarInfo('mywellife/')
                directory.type = tarfile.DIRTYPE
                directory.mode = 0
                tar.addfile(directory)
                info = tarfile.TarInfo('mywellife/item')
                info.size = 3
                tar.addfile(info, io.BytesIO(b'abc'))
            with self.assertRaises(subprocess.CalledProcessError):
                run(*command)
            for name, data in [('doc', b'abc'), ('mywellife/item', b'bad'), ('mywellife/item', b'abc')]:
                with tarfile.open(path / 'runtime.tar', 'w') as tar:
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
                    if data == b'abc':
                        tar.addfile(info, io.BytesIO(data))
                with self.assertRaises(subprocess.CalledProcessError):
                    run(*command)

    def test_request_logs_exclude_opaque_identifiers_and_invalid_input(self):
        from contextlib import redirect_stderr
        import secrets
        import threading
        from urllib.request import build_opener, ProxyHandler, Request
        from urllib.error import HTTPError
        from mywellife.app import Account, create_server
        marker = secrets.token_hex(22)
        log = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, create_server(
                port=0, data_file=Path(folder) / 'fixture.json', account=Account('fixture', marker)
        ) as server, redirect_stderr(log):
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                client = build_opener(ProxyHandler({}))
                base = f'http://127.0.0.1:{server.server_port}/mywellife/'
                for path, data in [('api/session?ref=' + marker, None), ('api/missing/' + marker, None),
                                   ('api/login', json.dumps(dict(password=marker)).encode())]:
                    try:
                        reply = client.open(Request(base + path, data, {'Content-Type': 'application/json'}))
                    except HTTPError as error:
                        reply = error
                    with reply:
                        self.assertFalse(marker.encode() in reply.read())
            finally:
                server.shutdown()
                thread.join()
        self.assertTrue(log.getvalue())
        self.assertFalse(marker in log.getvalue(), 'unsafe request log')

    def test_incomplete_ticket_cannot_be_archived(self):
        from scripts.tickets import complete
        ticket = 'Status: ready-for-human\n- [x] 验证\n- [x] 敏感信息脱敏检查\n## Comments\n保留记录'
        for bad in (ticket.replace('- [x] 验证', ''), ticket.replace('[x]', '[ ]', 1), ticket.replace('敏感信息', '遗漏'),
                    ticket.replace('ready-for-human', 'ready-for-agent'), ticket + '\nStatus: done'):
            with self.assertRaises(ValueError):
                complete(bad, '用户已确认，参见[主规格](../spec.md)')
        with self.assertRaises(ValueError):
            complete(ticket, 'x')
        done = complete(ticket, '用户已确认，参见[主规格](../spec.md)')
        self.assertIn('Status: done', done)
        self.assertIn('保留记录', done)

    def test_privacy_summary_requires_fresh_complete_scans(self):
        from scripts.privacy_summary import summarize
        clean = dict(status='passed', mode='candidate', counts=dict(file=4), findings=[],
                     commits=1, reviewed={'literal': 2})
        self.assertEqual(summarize('candidate', 0, clean)['reviewed'], 2)
        for code, report in [(2, clean), (0, {}), (0, dict(clean, mode='history')),
                             (0, dict(clean, counts={})), (1, dict(clean, findings=[{'value': 'unsafe'}]))]:
            summary = summarize('candidate', code, report)
            self.assertNotEqual(summary['status'], 'passed')
            self.assertNotIn('unsafe', json.dumps(summary))

    def test_rehearsal_needs_three_phases_and_real_counts(self):
        from scripts.quality import rehearsal_result
        evidence = []
        for stage in ('startup', 'business', 'layout'):
            evidence.extend([dict(stage=stage, status='running'), dict(stage=stage, status='passed', elapsed_ms=10)])
        counts = dict(status='passed', scope='loopback', unchanged=True, assets=4, anonymous=8,
                      history=18, layouts=48, errors=0, writes=0)
        for rows, expected in [(evidence + [counts], 'passed'), ([counts], 'failed'),
                               (evidence + [dict(counts, writes=1)], 'failed'),
                               (evidence + [dict(counts, layouts=47)], 'failed'),
                               (evidence + [dict(counts, unchanged=False)], 'failed')]:
            self.assertEqual(rehearsal_result('\n'.join(map(json.dumps, rows)))['status'], expected)

    def test_timeout_preserves_last_stage_without_raw_logs(self):
        from unittest.mock import patch
        from scripts.quality import command
        records = [dict(stage='startup', status='running'), dict(stage='startup', status='passed', elapsed_ms=120),
                   dict(stage='business', status='running')]
        partial = '\n'.join(map(json.dumps, records)) + '\n{"private":'
        error = subprocess.TimeoutExpired('private', 240, output=partial.encode())
        with patch('subprocess.run', side_effect=error):
            result = command('rehearsal', ['fixture'])
        self.assertEqual(result['failed_stage'], 'business')
        self.assertEqual(result['reason'], 'timeout')
        self.assertEqual(result['stages'][0]['elapsed_ms'], 120)
        self.assertNotIn('private', json.dumps(result))

    def test_stock_bookmark_requires_the_expected_document(self):
        from types import SimpleNamespace
        from scripts.release_check import document
        for status, url in [(203, '/app/stock/'), (200, '/app/other/')]:
            with self.assertRaises(AssertionError):
                document(SimpleNamespace(status=status, url=url), '/app/stock/')
        document(SimpleNamespace(status=200, url='/app/stock/'), '/app/stock/')

    def test_release_stops_without_replaying_and_rolls_back(self):
        from scripts.release_check import phases, after_activation
        for fault in ['startup', 'business', 'layout', 'timeout', 'missing', 'postflight', None]:
            calls, events = [], []

            def step(name):
                calls.append(name)
                if fault == name:
                    raise AssertionError('private input')

            def browser(timeout):
                self.assertEqual(timeout, 240)
                if fault == 'timeout':
                    raise subprocess.TimeoutExpired('private input', timeout)
                phases(lambda: step('startup'), lambda: step('business'), lambda: step('layout'), events.append)
                return fault != 'missing'

            def postflight():
                step('postflight')
                return True

            def run():
                after_activation(browser, postflight, lambda: step('rollback'), events.append)

            if fault:
                with self.assertRaises(Exception):
                    run()
                self.assertEqual(calls[-1], 'rollback')
                self.assertEqual(calls.count('rollback'), 1)
                self.assertTrue(any(e['status'] == 'failed' for e in events))
            else:
                run()
                self.assertEqual(calls, ['startup', 'business', 'layout', 'postflight'])
            self.assertEqual(len(set(calls)), len(calls))
            self.assertNotIn('private input', json.dumps(events))
