"""Public checks for the quality command using deliberately broken copies."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def without_ticket(source, ticket):
    rows = []
    for line in source.splitlines():
        if line.startswith('|AC-'):
            fields = line.split('|')
            remaining = [item for item in fields[4].split() if item != ticket]
            fields[4] = ' '.join(remaining) or ('02' if ticket == '01' else '01')
            line = '|'.join(fields)
        rows.append(line)
    return '\n'.join(rows)


class QualityChecks(unittest.TestCase):
    def test_matrix_rejects_incomplete_or_stale_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for folder in ('scripts', 'docs', 'test'):
                shutil.copytree(ROOT / folder, root / folder, ignore=shutil.ignore_patterns('__pycache__'))
            matrix = root / 'docs/quality-matrix.md'
            source = matrix.read_text(encoding='utf8')
            for valid, text in [
                *((False, without_ticket(source, f'{number:02}')) for number in range(1, 8)),
                (True, source), (False, source + '\n' + source),
                (False, source.replace('recovery.summary', 'recovery.not_a_test')),
                (False, source.replace('P14', 'P01')),
                (False, source.replace('P04.6', 'P04')),
                (False, source.replace('R7', 'R3')),
                (False, source.replace('TM01', 'TM45')),
                (False, source.replace('|AC-01|', '|removed|')),
                (False, source.replace('|P01 P14|', '|P01 P01 P14|')),
                (False, source + '\n' + next(line for line in source.splitlines()
                                             if line.startswith('|AC-01|')).replace('AC-01', 'AC-29')),
            ]:
                with self.subTest(valid=valid, size=len(text)):
                    matrix.write_text(text, encoding='utf8')
                    p = subprocess.run([sys.executable, '-B', 'scripts/quality.py', '--check-matrix'],
                                       cwd=root, capture_output=True, timeout=25)
                    self.assertEqual(p.returncode, 0 if valid else 1, p.stderr[-300:])


    def test_counts_accept_both_line_endings_and_require_real_evidence(self):
        from scripts.quality import command
        for ending in ('\r\n', '\n'):
            output = ending.join(('VERIFIED test_example.test_valid', 'UNIT_COUNTS 2 1', ''))
            script = f'import sys; sys.stdout.buffer.write({output.encode()!r})'
            summary = command('unit', [sys.executable, '-c', script])
            self.assertEqual(summary['status'], 'passed_with_skips')
            self.assertEqual(summary['total'], 2)
            self.assertEqual(summary['completed'], {'test_example.test_valid': 1})
        for body in ('pass', 'print("UNIT_COUNTS 2 0")', 'raise SystemExit(2)'):
            self.assertEqual(command('unit', [sys.executable, '-c', body])['status'], 'failed')

    def test_one_width_does_not_certify_four(self):
        from scripts.quality import evaluate
        case = 'authentication.check_access'
        for state, count, expected in [('passed', 1, 'incomplete'), ('passed', 4, 'passed'),
                                       ('failed', 4, 'failed'), ('passed_with_skips', 0, 'incomplete')]:
            row = {'cases': [case]}
            sizes = ['320', '390', '768', '1440'][:count]
            evaluate(row, {'authentication': {'status': state, 'completed': {case: count},
                                              'variants': {case: sizes}}})
            self.assertEqual(row['status'], expected)
        evaluate(row, {'authentication': {'status': 'passed', 'completed': {case: 4},
                                          'variants': {case: ['390'] * 4}}})
        self.assertEqual(row['status'], 'incomplete')
