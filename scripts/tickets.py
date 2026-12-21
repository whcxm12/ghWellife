"""Close a reviewed local issue. Preserve the entire discussion and evidence."""
import argparse
from pathlib import Path
import re
import tempfile


def complete(text, confirmation):
    statuses = re.findall(r'^Status:.*$', text, re.M)
    if statuses != ['Status: ready-for-human'] or '## Comments' not in text:
        raise ValueError('expected a single human review state and discussion')
    body = text.split('## Comments', 1)[0]
    if not re.fullmatch(r'[^\r\n]*\[[^]\r\n]+\]\([^\s)]+\)[^\r\n]*', confirmation.strip()):
        raise ValueError('record the confirmation and evidence')
    checked = re.findall(r'^- \[x\] (.+)$', body, re.M)
    if (re.search(r'^\s*[-*] \[ \]', text, re.M)
            or not any(c.startswith('敏感信息脱敏检查') for c in checked)
            or not any(c.strip() and not c.startswith('敏感信息脱敏检查') for c in checked)):
        raise ValueError('incomplete acceptance')
    return text.replace(statuses[0], 'Status: done', 1) + '\n' + confirmation.strip() + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('issue', type=Path)
    parser.add_argument('--confirmed', required=True, help='Confirmation date, decision and evidence link')
    args = parser.parse_args()
    path = args.issue.resolve(strict=True)
    root = Path(__file__).resolve().parents[1] / '.scratch'
    if not path.is_relative_to(root) or path.parent.name != 'issues' or path.suffix != '.md':
        parser.error('expected a local issue under .scratch')
    before = path.read_bytes()
    result = complete(before.decode().replace('\r\n', '\n'), args.confirmed)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(result.encode())
    if path.read_bytes() != before:
        raise ValueError('issue changed')
    Path(temp.name).replace(path)
