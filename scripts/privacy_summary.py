"""Run the trusted external git-privacy scanner afresh. Print counts only."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


def summarize(mode, code, report):
    counts = report.get('counts', {})
    reviews = report.get('reviewed', {})
    valid = (code == 0 and report.get('status') == 'passed' and report.get('mode') == mode
             and report.get('findings') == [] and counts.get('file', 0) > 0
             and ((mode == 'staged' and report.get('tree')) or
                  (mode in ('candidate', 'history') and report.get('commits', 0) > 0)))
    return dict(status='passed' if valid else 'blocked', mode=mode, files=counts.get('file', 0),
                reviewed=sum(reviews.values()), unresolved=len(report.get('findings', [])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scanner', type=Path)
    parser.add_argument('policy', type=Path)
    parser.add_argument('mode', choices=('staged', 'candidate', 'history'))
    parser.add_argument('target', help='external message file or exact commit')
    parser.add_argument('--exclude')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    paths = [args.scanner, args.policy / 'terms.json', args.policy / 'reviews.json']
    if args.mode == 'staged':
        paths.append(Path(args.target))
    if any(not p.is_file() or p.resolve().is_relative_to(root) for p in paths):
        parser.error('use trusted external inputs')
    command = [sys.executable, '-I', str(args.scanner.resolve()), args.mode]
    if args.mode == 'staged':
        command.extend(['--message', str(paths[-1].resolve())])
    else:
        command.append(args.target)
    if args.exclude:
        if args.mode != 'history':
            parser.error('exclude only applies to history')
        command.extend(['--exclude', args.exclude])
    command.extend(['--terms', str(paths[1].resolve()), '--reviews', str(paths[2].resolve())])
    try:
        proc = subprocess.run(command, cwd=root, capture_output=True, timeout=300)
        result = summarize(args.mode, proc.returncode, json.loads(proc.stdout))
    except (AttributeError, OSError, ValueError, TypeError, subprocess.SubprocessError):
        result = dict(status='blocked', mode=args.mode)
    print(json.dumps(result))
    return int(result['status'] != 'passed')


if __name__ == '__main__':
    sys.exit(main())
