"""Run MyWellife checks locally. Evidence contains identifiers and counts only."""
if __package__:
    from .preflight import probe
else:
    from preflight import probe

import argparse
import ast
import collections
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / 'docs/quality-matrix.md'
BROWSER = ROOT / 'test/browser'
SUITES = ('workbench', 'authentication', 'recovery', 'permissions', 'network_failures',
          'mobile', 'stock_navigation', 'receipt', 'plan_history', 'task_conflict', 'task_navigation', 'task_batch', 'task_extensions', 'task_workflows', 'task_planning', 'task_recovery', 'task_cycle', 'task_history', 'task_ledger', 'task_assistance', 'task_preferences', 'task_outcomes', 'task_help')
VARIANTS = {
    'task_help.check_stock_manual': ['1440', '768', '390', '320'],
    'task_help.check_manual': ['1440', '768', '390', '320'],
    'task_assistance.bridge': ['1440', '768', '390', '320'],
    'task_assistance.overview': ['1440', '768', '390', '320'],
    'task_assistance.writing': ['1440', '768', '390', '320'],
    'task_assistance.proposal': ['1440', '768', '390', '320'],
    'task_preferences.settings': ['1440', '768', '390', '320'],
    'task_preferences.advice': ['1440', '768', '390', '320'],
    'task_outcomes.web_readback': ['1440', '768', '390', '320'],
    'task_ledger.totals': ['1440', '768', '390', '320'],
    'task_ledger.changes': ['1440', '768', '390', '320'],
    'task_history.history': ['1440', '768', '390', '320'],
    'task_history.occurrence': ['1440', '768', '390', '320'],
    'task_history.ordered': ['1440', '768', '390', '320'],
    'task_cycle.carry': ['1440', '768', '390', '320'],
    'task_cycle.pause': ['1440', '768', '390', '320'],
    'task_cycle.quadrants': ['1440', '768', '390', '320'],
    'task_cycle.day': ['1440', '768', '390', '320'],
    'task_recovery.recycle': ['1440', '768', '390', '320'],
    'task_recovery.convert': ['1440', '768', '390', '320'],
    'task_recovery.outcome': ['1440', '768', '390', '320'],
    'task_recovery.template': ['1440', '768', '390', '320'],
    'task_planning.bulk': ['1440', '768', '390', '320'],
    'task_planning.effort': ['1440', '768', '390', '320'],
    'task_planning.ideas': ['1440', '768', '390', '320'],
    'task_planning.closure': ['1440', '768', '390', '320'],
    'task_planning.composition': ['1440', '768', '390', '320'],
    'task_planning.backlog': ['1440', '768', '390', '320'],
    'task_workflows.lifecycle': ['1440', '768', '390', '320'],
    'task_workflows.filters': ['1440', '768', '390', '320'],
    'task_workflows.projects': ['1440', '768', '390', '320'],
    'task_extensions.cross_project': ['1440', '768', '390', '320'],
    'task_extensions.tags': ['1440', '768', '390', '320'],
    'task_extensions.indicator': ['1440', '768', '390', '320'],
    'task_extensions.calendar': ['1440', '768', '390', '320'],
    'task_batch.project_tree': ['1440', '768', '390', '320'],
    'task_batch.task_create': ['1440', '768', '390', '320'],
    'task_batch.goal_periods': ['1440', '768', '390', '320'],
    'task_batch.weekly_schedule': ['1440', '768', '390', '320'],
    'task_navigation.check_columns': ['1440', '768', '390', '320'],
    'task_conflict.check_edit_conflict': ['1440', '768', '390', '320'],
    'plan_history.check_plan_history': ['1440', '768', '390', '320'],
    'plan_history.check_legacy_details': ['1440', '768', '390', '320'],
    'authentication.check_access': ['1440', '768', '390', '320'],
    'authentication.check_common_layout': ['1440', '768', '390', '320'],
    'recovery.stock': [f'{origin}-2026-12-{day}' for origin in ('overview', 'trades')
                       for day in (10, 15, 18)],
    'stock_navigation.discipline_review': ['1440', '768', '390', '320'],
    'stock_navigation.personal_review': ['1440', '768', '390', '320'],
    'stock_navigation.cash_detail': ['390', '320'],
    'stock_navigation.stock_layout': ['once'],
    'mobile.toggle_completion': ['390', '320'],
}


def sources():
    for path in sorted([*BROWSER.glob('*.py'), *(ROOT / 'test').glob('test_*.py')]):
        text = path.read_text(encoding='utf8')
        tree = ast.parse(text)
        if path.parent == BROWSER and len(text.splitlines()) > 500:
            raise ValueError(f'{path.name} exceeds 500 lines')
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if path.parent == BROWSER:
                if node.end_lineno - node.lineno + 1 > 80:
                    raise ValueError(f'{path.name}:{node.lineno} exceeds 80 lines')
                if not any(isinstance(d, ast.Name) and d.id == 'verified' for d in node.decorator_list):
                    continue
            elif not node.name.startswith('test_'):
                continue
            yield f'{path.stem}.{node.name}'


def matrix():
    functions = collections.Counter(sources())
    rows, covered, signatures = [], set(), set()
    srs, = ROOT.glob('docs/01-*/*SRS*md')
    section = srs.read_text(encoding='utf8').split('### 3.3 ', 1)[-1].split('### 3.4 ', 1)[0]
    links = re.findall(r'^\|(P[^|]+)\|[^|]+\|[^|]+\|([^|]+)\|', section, re.M)
    page_ids = {f'P{i:02}' for i in range(1, 16) if i != 4} | {f'P04.{i}' for i in range(1, 7)}
    if {p for p, _ in links} != page_ids or len(links) != len(page_ids):
        raise ValueError('SRS must enumerate all pages including P04.1 through P04.6')
    if any(not re.fullmatch(r'R[1-7](、R[1-7])*', rules) for _, rules in links):
        raise ValueError('Invalid SRS rule')
    required = {(p, r) for p, rules in links for r in rules.split('、')}
    for line in MATRIX.read_text(encoding='utf8').splitlines():
        if not line.startswith('|AC-'):
            continue
        key, pages, rules, issues, behavior, names = line[1:-1].split('|')
        if key != f'AC-{len(rows)+1:02}' or not behavior.strip():
            raise ValueError(f'Duplicate, missing or invalid condition near {key}')
        signature = (' '.join(behavior.split()), tuple(sorted(names.split())))
        if signature in signatures or any(len(tokens.split()) != len(set(tokens.split()))
                                          for tokens in (pages, rules, issues)):
            raise ValueError(f'{key}: duplicate condition or link')
        signatures.add(signature)
        cases = names.split()
        if not cases or len(set(cases)) != len(cases) or any(functions[c] != 1 for c in cases):
            raise ValueError(f'{key}: missing or ambiguous test reference')
        if not issues.split() or any(not re.fullmatch(r'0[1-7]|TM(?:0[1-9]|[1-3][0-9]|4[0-4])', ticket)
                                     for ticket in issues.split()):
            raise ValueError(f'{key}: invalid ticket')
        if not pages.split() or set(pages.split()) - page_ids or not re.fullmatch(
                r'R[1-7]( R[1-7])*', rules):
            raise ValueError(f'{key}: invalid page or rule')
        covered.update((p, r) for p in pages.split() for r in rules.split())
        rows.append(dict(id=key, pages=pages.split(), rules=rules.split(), tickets=issues.split(), cases=cases))
    if required - covered or len(rows) < 28:
        raise ValueError(f'Missing conditions or SRS pairs: {sorted(required - covered)}')
    tickets = {ticket for row in rows for ticket in row['tickets']}
    missing_tickets = {f'{i:02}' for i in range(1, 8)} - tickets
    if missing_tickets:
        raise ValueError(f'Unlinked tickets: {sorted(missing_tickets)}')
    linked = {case for row in rows for case in row['cases']}
    missing = {c for c in functions if not c.startswith('test_')} - linked
    if missing:
        raise ValueError(f'Unmapped browser scenarios: {sorted(missing)}')
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-matrix', action='store_true', help='Validate links and browser code size only')
    args = parser.parse_args()
    report = ROOT / 'data/quality/last.json'
    try:
        if not args.check_matrix:
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text('{"status":"running"}', encoding='utf8')
        rows = matrix()
        print(f'Matrix: {len(rows)} conditions', flush=True)
        if args.check_matrix:
            return 0
        return run(rows)
    except (OSError, ValueError, SyntaxError) as error:
        if not args.check_matrix and report.is_file():
            report.write_text('{"status":"failed"}', encoding='utf8')
        print(f'Check failed: {error}', file=sys.stderr)
        return 1



def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError('duplicate evidence field')
    return fields


def rehearsal_result(text, timed_out=False):
    stages = ['startup', 'business', 'layout']
    result = dict(status='failed', stages=[])
    active = 'browser'
    running = False
    expected = dict(status='passed', scope='loopback', unchanged=True, assets=4, anonymous=8,
                    history=18, layouts=48, errors=0, writes=0)
    lines = text.splitlines()
    try:
        for index, line in enumerate(lines):
            row = json.loads(line, object_pairs_hook=unique_fields)
            if not isinstance(row, dict):
                break
            done = len(result['stages'])
            if done == len(stages):
                if (not timed_out and index == len(lines) - 1 and row == expected
                        and all(type(row[k]) is type(v) for k, v in expected.items())):
                    result.update(expected)
                break
            if row.get('stage') != stages[done]:
                break
            active = stages[done]
            if row == dict(stage=active, status='running') and not running:
                running = True
                continue
            if not running or type(row.get('elapsed_ms')) is not int or row['elapsed_ms'] < 0:
                break
            if row.get('status') == 'failed':
                reason = row.get('reason')
                result.update(failed_stage=active, elapsed_ms=row['elapsed_ms'],
                              reason=reason if reason in ('mismatch', 'timeout', 'execution') else 'unknown',
                              retry='confirm_rollback_and_review' if reason == 'timeout' else 'resolve_and_reapprove')
                break
            if row.get('status') != 'passed' or set(row) != {'stage', 'status', 'elapsed_ms'}:
                break
            result['stages'].append(dict(stage=active, elapsed_ms=row['elapsed_ms']))
            running = False
    except ValueError:
        pass
    if timed_out:
        result.update(failed_stage=active, reason='timeout', retry='confirm_rollback_and_review',
                      timeout_seconds=240)
    return result


def command(name, args, cwd=ROOT):
    print(f'Checking {name}', flush=True)
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1')
    for key in ('OUTPUT_DIR', 'PYTHONOPTIMIZE', 'MYWELLIFE_DATA_FILE'):
        env.pop(key, None)
    try:
        proc = subprocess.run(args, env=env, cwd=cwd, capture_output=True,
                              timeout=240 if name == 'rehearsal' else 300)
    except (OSError, subprocess.TimeoutExpired) as error:
        if name == 'rehearsal' and isinstance(error, subprocess.TimeoutExpired):
            return rehearsal_result((error.stdout or b'').decode('utf-8', errors='replace'), timed_out=True)
        return dict(status='failed', error=type(error).__name__)
    text = proc.stdout.decode('utf-8', errors='replace').replace('\r\n', '\n')
    info = dict(status='passed' if proc.returncode == 0 else 'failed', exit=proc.returncode)
    if name == 'rehearsal':
        info.update(rehearsal_result(text))
        if proc.returncode:
            info['status'] = 'failed'
    if name == 'unit':
        match = re.search(r'^UNIT_COUNTS (\d+) (\d+)$', text, re.M)
        if match and int(match[1]) > int(match[2]):
            info.update(total=int(match[1]), skipped=int(match[2]))
        else:
            info.update(status='failed', error='missing test totals')
    if name == 'bridge':
        counts = dict(re.findall(r'^(?:ℹ|#) (tests|pass|fail|skipped|todo) (\d+)\s*$', text, re.M))
        info.update({key: int(value) for key, value in counts.items()})
        if not info.get('pass') or info.get('pass', 0) + info.get('skipped', 0) != info.get('tests'):
            info.update(status='failed', error='incomplete test totals')
    if name in SUITES or name == 'unit':
        variants = collections.defaultdict(list)
        for case, value in re.findall(r'^VERIFIED ([a-z_]+\.[a-z_0-9]+)(?: ([a-z0-9-]+))?$', text, re.M):
            variants[case].append(value or 'once')
        info['variants'] = dict(variants)
        info['completed'] = {case: len(values) for case, values in variants.items()}
        if not info['completed']:
            info.update(status='failed', error='no scenarios completed')
    if info.get('skipped') and info['status'] == 'passed':
        info['status'] = 'passed_with_skips'
    if info['status'] == 'failed':
        print(f'Failed: {name}. Run this check separately for diagnostics.', file=sys.stderr)
    return info


def assets(root):
    output = root / 'mywellife/static/frontend'
    return {p.relative_to(output): hashlib.sha256(p.read_bytes()).digest()
            for p in output.rglob('*') if p.is_file()}


def frontend(checks, npm):
    # Vite empties its output directory. Never rebuild over the files under test.
    with tempfile.TemporaryDirectory() as tmp:
        clean = Path(tmp)
        shutil.copytree(ROOT / 'frontend', clean / 'frontend',
                        ignore=shutil.ignore_patterns('node_modules', '.env*', 'coverage', '*.log'))
        checks['install'] = command('install', [npm, 'ci', '--prefix', 'frontend', '--no-audit',
                                              '--no-fund', '--prefer-offline'], clean)
        if checks['install']['status'] != 'passed':
            return False
        for task in ('test:lint', 'lint', 'build'):
            checks[task] = command(task, [npm, 'run', task, '--prefix', 'frontend'], clean)
        if checks['build']['status'] != 'passed':
            return False
        built = assets(clean)
        same = bool(built) and built == assets(ROOT)
        checks['assets'] = dict(status='passed' if same else 'failed', count=len(built),
                                sha256={path.as_posix(): value.hex() for path, value in built.items()})
        return same


def suite_for(case):
    module = case.split('.')[0]
    if module.startswith('test_'):
        return 'unit'
    return 'stock_navigation' if module == 'stock_flow' else module


def evaluate(row, checks):
    evidence = {}
    for case in row['cases']:
        suite = suite_for(case)
        check = checks.get(suite, {})
        defaults = {'stock_navigation': ['1440', '390', '320'], 'receipt': ['1440']}
        required = VARIANTS.get(case, defaults.get(suite, ['once']))
        actual = check.get('variants', {}).get(case, [])
        count = check.get('completed', {}).get(case, 0)
        if check.get('status') == 'failed':
            status = 'failed'
        elif count != len(required) or sorted(actual) != sorted(required):
            status = 'incomplete'
        else:
            status = 'passed'
        evidence[case] = dict(suite=suite, expected=required, actual=actual, status=status)
    outcomes = {item['status'] for item in evidence.values()}
    row['evidence'] = evidence
    row['status'] = 'failed' if 'failed' in outcomes else 'incomplete' if 'incomplete' in outcomes else 'passed'


def run(rows):
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE') not in (None, '', '0'):
        raise ValueError('Python assertions must be enabled')
    npm = shutil.which('npm.cmd' if os.name == 'nt' else 'npm')
    if not npm:
        raise ValueError('npm not found')
    checks = {}
    report = ROOT / 'data/quality/last.json'
    evidence = dict(status='running', started=datetime.now(timezone.utc).isoformat(),
                    matrix=hashlib.sha256(MATRIX.read_bytes()).hexdigest(), checks=checks, conditions=rows)
    checks['preflight'] = probe(ROOT)
    if checks['preflight']['status'] != 'passed':
        evidence.update(status='failed', finished=datetime.now(timezone.utc).isoformat())
        report.write_text(json.dumps(evidence), encoding='utf8')
        print('Preflight failed:', checks['preflight']['phase'], file=sys.stderr)
        return 1
    usable = frontend(checks, npm)
    checks['unit'] = command('unit', [sys.executable, '-B', 'scripts/quality_unit.py'])
    checks['bridge'] = command('bridge', [npm, 'test', '--prefix', 'integrations/openclaw'])
    for suite in SUITES:
        checks[suite] = (command(suite, [sys.executable, '-B', f'test/browser/{suite}.py'])
                         if usable else dict(status='not_run'))
    checks['rehearsal'] = (command('rehearsal', [sys.executable, '-B', 'test/browser/rehearse.py'])
                           if usable else dict(status='not_run'))
    for row in rows:
        evaluate(row, checks)
    statuses = {item['status'] for item in list(checks.values()) + rows}
    failed = bool(statuses - {'passed', 'passed_with_skips'})
    evidence.update(finished=datetime.now(timezone.utc).isoformat(),
                    status='failed' if failed else 'passed_with_skips' if 'passed_with_skips' in statuses else 'passed')
    report.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(f"{evidence['status']} | {sum(r['status']=='passed' for r in rows)}/{len(rows)} | data/quality/last.json")
    return int(failed)


if __name__ == '__main__':
    sys.exit(main())
