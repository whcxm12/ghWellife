"""Close a reviewed local issue. Preserve the entire discussion and evidence."""
import argparse
from pathlib import Path
import re
import tempfile
from urllib.parse import unquote, urlsplit


CHECKED = re.compile(r'^ {0,3}(?:[-*+]|\d{1,9}[.)]) {1,4}\[[xX]\][ \t]+(.+)$', re.M)
OPEN = re.compile(r'(?:[-*+]|\d+[.)])[ \t]+\[[ \t]+\]')
CONFIRMATION = re.compile(
    r'(?:\d{4}-\d{2}-\d{2}[ \t]*·[ \t]*)?'
    r'(?:用户已确认|用户确认|用户同意|已批准|验收通过)'
    r'(?:[ \t]+[0-9a-f]{7,40})?[，,。]?[ \t]*(?:参见|见)?[ \t]*'
    r'\[(?P<label>[\w .·/#-]+)\]\((?P<target>[\w./~:%+@#?=&-]+)\)[。.]?'
)


def check_target(target):
    if re.search(r'%(?![0-9A-Fa-f]{2})', target):
        raise ValueError('invalid percent encoding')
    decoded = unquote(target, errors='strict')
    if not decoded.isprintable() or not any(c.isalnum() for c in decoded) or '\\' in decoded:
        raise ValueError('invalid link target')
    url = urlsplit(target)
    if url.scheme or target.startswith('//'):
        if (url.scheme not in ('https', 'http') or not url.hostname or url.username is not None
                or not re.fullmatch(r'[\w-]+(?:\.[\w-]+)*', url.hostname)
                or url.netloc.endswith(':') or url.port == 0):
            raise ValueError('invalid web link')
    elif ':' in url.path or (not url.path and not url.fragment):
        raise ValueError('invalid relative link')


def check_confirmation(confirmation):
    # The linked record holds the reviewed scope. Free-form remarks belong in Comments.
    match = CONFIRMATION.fullmatch(confirmation.strip(' \t'))
    if (not match or len(confirmation.splitlines()) != 1 or not any(c.isalnum() for c in match['label'])):
        raise ValueError('expected a positive decision followed by one evidence link')
    check_target(match['target'])


def complete(text, confirmation):
    statuses = re.findall(r'^Status:.*$', text, re.M)
    sections = re.split(r'^## Comments[ \t]*$', text, flags=re.M)
    if statuses != ['Status: ready-for-human'] or len(sections) != 2:
        raise ValueError('expected a single human review state and discussion')
    body = sections[0]
    if re.search(r'^[ \t]*(?:`{3,}|~{3,}|<)|<!--', body, re.M):
        raise ValueError('keep code and HTML examples in Comments')
    check_confirmation(confirmation)
    checked = [label.strip() for label in CHECKED.findall(body.expandtabs(4))]
    if (OPEN.search(text)
            or not any(c.startswith('敏感信息脱敏检查') for c in checked)
            or not any(c.strip() and not c.startswith('敏感信息脱敏检查') for c in checked)):
        raise ValueError('incomplete acceptance')
    return re.sub(r'^Status: ready-for-human$', 'Status: done', text, flags=re.M) + '\n' + confirmation.strip() + '\n'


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
