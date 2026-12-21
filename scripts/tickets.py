"""Close a reviewed local issue. Preserve the entire discussion and evidence."""
import argparse
from pathlib import Path
import re
import tempfile


TASK = re.compile(r'^[ \t]*(?:[-*+]|\d+[.)])[ \t]+\[([xX]|[ \t]+)\]([^\r\n]*)', re.M)
CONFIRMATION = re.compile(
    r'(?:\d{4}-\d{2}-\d{2}[ \t]*·[ \t]*)?'
    r'(?:用户已确认|用户确认|用户同意|已批准|验收通过)'
    r'(?:[ \t]+[0-9a-f]{7,40})?[，,。]?[ \t]*(?:参见|见)?[ \t]*'
    r'\[(?P<label>[\w .·/#-]+)\]\((?P<target>[\w./~:%+@#?=&-]+)\)[。.]?'
)


def check_confirmation(confirmation):
    # The linked record holds the reviewed scope. Free-form remarks belong in Comments.
    match = CONFIRMATION.fullmatch(confirmation.strip(' \t'))
    if (not match or len(confirmation.splitlines()) != 1 or not any(c.isalnum() for c in match['label'])
            or not any(c.isalnum() for c in match['target'])):
        raise ValueError('expected a positive decision followed by one evidence link')


def complete(text, confirmation):
    statuses = re.findall(r'^Status:.*$', text, re.M)
    sections = re.split(r'^## Comments[ \t]*$', text, flags=re.M)
    if statuses != ['Status: ready-for-human'] or len(sections) != 2:
        raise ValueError('expected a single human review state and discussion')
    body = sections[0]
    if re.search(r'^[ \t]*(?:`{3,}|~{3,}|<)|<!--', body, re.M):
        raise ValueError('keep code and HTML examples in Comments')
    check_confirmation(confirmation)
    checked = [match[2].strip() for match in TASK.finditer(body)
               if match[1].lower() == 'x' and not re.match(r'^ {4}|^ *\t', match[0])]
    if (any(not mark.strip() for mark, _ in TASK.findall(text))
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
