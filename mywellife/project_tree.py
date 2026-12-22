"""Project ownership. Only the moved root changes its direct parent."""
from datetime import date
import hashlib
import json


def tree_version(data):
    events = [event['id'] for event in data['audit_events'] if event['object_type'] == 'project']
    payload = json.dumps([data['projects'], events,[(g['id'],g['project_ids']) for g in data['goals'] if g.get('project_ids')]], sort_keys=True)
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
        current = indexed[current].get('parent_project_id')
    return dict(fields, parent_project_id=parent_project_id)


def progress(data,root):
    return summary(resolve(data,[root],[])[1])


def resolve(data,roots,direct):
    """Resolve each task once, preferring ownership over every linked path."""
    projects = {p['id']: p for p in data['projects']}
    children = {}
    for p in projects.values():
        children.setdefault(p.get('parent_project_id'), []).append(p['id'])
    scope, pending, links = set(), list(roots), {}
    while pending:
        ident = pending.pop()
        if ident not in projects or projects[ident].get('deleted_at') or ident in scope or projects[ident]['status']=='cancelled':
            continue
        scope.add(ident)
        pending.extend(children.get(ident, ()))
        pending.extend(projects[ident].get('references',[]))
        for link in projects[ident].get('task_links', []):
            if link['counted']:
                links.setdefault(link['task_id'], []).append(link['weight'])
    items = {}
    for task in data['tasks']:
        if task.get('deleted_at') or task.get('status') in ('cancelled','canceled') or task.get('cancelled_at'):
            continue
        weight = task.get('weight') or 1
        key = task['id']
        if task.get('project_id') not in scope and key not in direct:
            if key not in links:
                continue
            weight = max(value or weight for value in links[key])
        items[key] = (weight, task['status']=='done')
    return scope,items


def summary(items):
    total = sum(w for w, _ in items.values())
    completed = [w for w, done in items.values() if done]
    return dict(count=len(items), done=len(completed), weight=total, done_weight=sum(completed),
                percent=round(sum(completed)/total*100, 2) if total else None)
