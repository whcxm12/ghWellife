"""Project ownership. Only the moved root changes its direct parent."""
from datetime import date
import hashlib
import json


def tree_version(data):
    events = [event['id'] for event in data['audit_events'] if event['object_type'] == 'project']
    payload = json.dumps([data['projects'], events], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def project_fields(projects, ident, title, *, purpose='', description='', expected_outcome='',
                   planned_start='', planned_end='', parent_project_id=None):
    fields = dict(title=title, purpose=purpose, description=description, expected_outcome=expected_outcome,
                  planned_start=planned_start, planned_end=planned_end)
    if any(not isinstance(value, str) or len(value) > 10000 for value in fields.values()):
        raise ValueError('项目字段无效')
    fields['title'] = title.strip()
    if not fields['title'] or len(fields['title']) > 500:
        raise ValueError('请填写项目名称')
    for day in (planned_start, planned_end):
        if day and date.fromisoformat(day).isoformat() != day:
            raise ValueError('项目日期无效')
    if planned_start and planned_end and planned_start > planned_end:
        raise ValueError('结束日期不能早于开始日期')
    indexed = {p['id']: p for p in projects}
    seen = {ident}
    current = parent_project_id
    while current is not None:
        if type(current) is not int or current not in indexed:
            raise ValueError('母项目不存在')
        if current in seen:
            raise ValueError('此调整会形成循环，项目关系未改变')
        seen.add(current)
        if indexed[current]['status'] == 'completed' and (
                ident not in indexed or indexed[ident].get('parent_project_id') != parent_project_id):
            raise ValueError('请先重开已完成的母项目')
        current = indexed[current].get('parent_project_id')
    return dict(fields, parent_project_id=parent_project_id)
