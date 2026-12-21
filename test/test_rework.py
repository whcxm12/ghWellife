"""Reproduce acceptance failures through isolated tickets and release evidence."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from scripts import release_check
from scripts.quality import rehearsal_result

ROOT = Path(__file__).resolve().parents[1]


class ReworkChecks(unittest.TestCase):
    def test_close_requires_a_decision_and_completed_tasks(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            script = root / 'scripts/tickets.py'
            script.parent.mkdir()
            shutil.copyfile(ROOT / 'scripts/tickets.py', script)
            issue = root / '.scratch/sample/issues/11-check.md'
            issue.parent.mkdir(parents=True)
            template = 'Status: ready-for-human\n- [x] 已验收\n- [x] 敏感信息脱敏检查\n## Comments\n'
            valid = '用户已确认，参见[主规格](../spec.md)'
            invalid = ['[主规格](../spec.md)', '… [甲](a) [乙](b)', '已确认[ ](spec.md)',
                       '已确认[证据]( )', '已确认\n[证据](a)', '已确认', '2026-12-21 [证据](a)', '见[证据](a)', '请确认[证据](a)']
            invalid.extend(decision + ' [证据](a)' for decision in (
                '等待用户确认', '请用户确认', '尚未验收通过', 'not approved', '用户确认未通过',
                '用户确认 未通过', '用户已确认？', '用户确认不批准', '用户确认，验收未通过',
                '用户已确认，暂不批准', '用户确认，仍待确认', '用户同意，推迟归档'))
            invalid.extend(['用户已确认，见[主规格](<../spec.md)', r'用户已确认，见[主规格](../spec.md\)',
                            r'用户已确认，见[主规格\](../spec.md)'])
            invalid.extend('用户已确认，见[证据](' + path + ')' for path in (
                'https://', 'https:///example', '%GG', '//', 'file:///example', '../%0a'))
            open_items = ['- - [ ]', '> + [ ]', '-  [ ]', '*\t[ ]', '+ [ ]', '  2. [ ]', '1)\t[ ]', '- [\t]', '- [  ]']
            cases = [(bad, '') for bad in invalid] + [(valid, mark + ' 待验') for mark in open_items]
            dated = '2026-12-21 · 用户已确认，见[本轮范围](../spec.md#范围)'
            versioned = '2026-12-21 · 用户已确认 abcdef0，见[范围](../spec.md#验收)。'
            accepted = (valid, dated, versioned, '用户已确认，见[范围](https://example.org/spec.md)')
            for confirmation, extra in cases + [(decision, '') for decision in accepted]:
                with self.subTest(extra=extra, valid=confirmation == valid):
                    original = ('# Status: ready-for-human 示例\n' + template + extra).encode()
                    issue.write_bytes(original)
                    result = subprocess.run([sys.executable, '-B', script, issue, '--confirmed', confirmation],
                                            cwd=root, capture_output=True, timeout=10)
                    if extra or confirmation not in accepted:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertEqual(issue.read_bytes(), original)
                    else:
                        self.assertEqual(result.returncode, 0)
                        changed = issue.read_text(encoding='utf8')
                        self.assertTrue(changed.startswith('# Status: ready-for-human 示例\nStatus: done\n'))

    def test_examples_cannot_replace_acceptance(self):
        from scripts.tickets import complete
        checks = '- [x] 业务验收\n- [x] 敏感信息脱敏检查'
        for opening, closing in [('~~~md', '~~~'), ('```', '```'), ('<!--', '-->'), ('<pre>', '</pre>')]:
            ticket = f'Status: ready-for-human\n{opening}\n{checks}\n{closing}\n## Comments'
            with self.subTest(opening=opening), self.assertRaises(ValueError):
                complete(ticket, '用户已确认，见[记录](../spec.md)')

        with self.assertRaises(ValueError):
            complete('Status: ready-for-human\n' + checks.replace('- ', '-     ') + '\n## Comments',
                     '用户已确认，见[记录](../spec.md)')

    def test_history_requires_each_completed_action_exactly_once(self):
        base = 'http://127.0.0.1/'
        complete = [(w, d, a) for w in (1440, 390, 320) for d in ('clear', 'restore')
                    for a in ('continue', 'discard', 'clean')]
        cases = [complete[:6], complete[:15], complete[:-1], complete + complete[:1],
                 complete[:-1] + complete[:1], complete]
        for paths in cases:
            with (
                self.subTest(size=len(paths)),
                patch.object(release_check, 'restricted_page'),
                patch.object(release_check, 'public_checks', return_value=dict(assets=3, anonymous=8)),
                patch.object(release_check, 'layouts', return_value=48),
                patch.object(release_check, 'navigation', side_effect=lambda p, b, w: [
                    item for item in paths if item[0] == w]),
            ):
                def run():
                    return release_check.verify_browser(
                        MagicMock(), base, '.', lambda: dict(location='/app/', cookies=[{}]), lambda event: None)
                if paths == complete:
                    self.assertEqual(run()['history'], len(paths))
                else:
                    with self.assertRaises(AssertionError):
                        run()

    def test_rehearsal_fails_closed_on_contradictory_events(self):
        events = []
        for stage in ['startup', 'business', 'layout']:
            events.extend([dict(stage=stage, status='running'), dict(stage=stage, status='passed', elapsed_ms=0)])
        summary = dict(status='passed', scope='loopback', unchanged=True, assets=3, anonymous=8,
                       history=18, layouts=48, errors=0, writes=0)

        def status(rows):
            return rehearsal_result('\n'.join(map(json.dumps, rows)))['status']

        self.assertEqual(status(events + [summary]), 'passed')
        for extra in [dict(status='failed'), dict(stage='other', status='failed'), dict(status='unknown'),
                      events[0], events[-1], summary, dict(stage='other', status='passed')]:
            with self.subTest(event=extra):
                self.assertEqual(status(events + [extra, summary]), 'failed')
        for bad in [dict(summary, errors=False), dict(summary, unchanged=1), dict(summary, history=18.0)]:
            self.assertEqual(status(events + [bad]), 'failed')
        self.assertEqual(status(events[2:4] + events[:2] + events[4:] + [summary]), 'failed')
        self.assertEqual(status(events + [summary, events[0]]), 'failed')
        self.assertEqual(status([]), 'failed')
        self.assertEqual(status(events[1:] + [summary]), 'failed')
        self.assertEqual(status(events[:1] + events + [summary]), 'failed')
        stream = '\n'.join(map(json.dumps, events + [summary]))
        self.assertEqual(rehearsal_result(stream.replace('"writes": 0', '"writes": 1, "writes": 0'))['status'],
                         'failed')
