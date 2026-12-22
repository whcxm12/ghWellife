"""Model proposals contain only allowlisted actions. Applying a group is atomic."""
from datetime import datetime
from hashlib import sha256
import json
from .audit import audit_context
from .goal_periods import BEIJING,bounds
from .goal_audit import audited
from .owner_changes import digest,objects


class ChangedProposal(ValueError):
    pass


def version(tm):
    # A move may also change ancestor progress, rule relations and plan membership.
    return digest(tm.data,set(objects(tm.data)))


def inputs(tm,mode,source,kind,period,guidance):
    if mode not in ('goal','breakdown','idea-task','idea-project'):raise ValueError()
    data=dict(mode=mode,guidance=guidance.strip())
    if mode.startswith('idea-'):
        data['idea']=tm.live_idea(source)['text']
    else:
        if mode=='breakdown':
            g=tm.mutable_goal(source)
            kind,period=g['period_type'],g['period']
            data['goal']=g['title']
        elif source:raise ValueError()
        bounds(kind,period)
        data.update(period_type=kind,period=period,
                    tasks=[dict(id=t['id'],title=t['title'],status=t['status']) for t in tm.list_tasks()],
                    projects=[dict(id=p['id'],title=p['title']) for p in tm.list_projects()])
    return data


def describe(tm,d):
    mode=d['mode']
    changes=d['task_changes']
    if mode.startswith('idea-'):
        if changes:raise ValueError()
        idea=tm.live_idea(d['source'])
        if mode=='idea-project':
            d['proposed_tasks']=[]
            return [f"新建项目「{d['title']}」，预期成果「{d['completion_criterion']}」，关联想法 #{idea['id']}"]
        if not d['proposed_tasks']:
            d['proposed_tasks']=[dict(title=d['title'],planned_date='',due_at='')]
        effects=[f"关联想法 #{idea['id']}"]
    elif mode=='breakdown':
        if not changes and not d['proposed_tasks']:raise ValueError()
        effects=['分解并关联现有目标 · '+tm.mutable_goal(d['source'])['title']]
    else:
        effects=['新建目标 · '+d['title']]
    effects.extend('新建并关联任务 · '+t['title'] for t in d['proposed_tasks'])
    seen=set()
    for row in changes:
        i=row['task_id']
        task=tm.get_task(i)
        if task.get('deleted_at') or i in seen or len(row)==1:raise ValueError()
        seen.add(i)
        name=f"任务 #{i} {task['title']}"
        if row.get('delete'):
            if len(row)!=2 or task.get('maintenance_rule_id'):raise ValueError()
            goals=tm.linked_goals('task_ids',i)
            effects.append(f"删除{name}至回收站，移出今日计划，影响项目 {task.get('project_id') or '无'}、目标 {goals or '无'}")
        if row.get('link'):effects.append('关联'+name)
        if 'project_id' in row:
            def project(key):
                if key is None:return '无归属'
                p=tm.get_project(key)
                if p.get('deleted_at'):raise ValueError()
                return p['title']
            effects.append(f"移动{name} · {project(task.get('project_id'))} → {project(row['project_id'])}")
        for key,label in [('status','状态'),('planned_date','计划'),('due_at','到期')]:
            if key not in row:continue
            if key=='status' and task.get('maintenance_rule_id'):raise ValueError()
            effects.append(f"修改{name} · {label} {task.get(key) or '未设'} → {row[key] or '清空'}")
    return effects


def apply(tm,changed_at,platform,choices):
    when=datetime.fromisoformat(changed_at) if changed_at else datetime.now(BEIJING)
    with audit_context(actor='ai_confirmed',platform=platform),tm.business_transaction():
        d=tm.get_goal_draft()
        if not d or d.get('status')!='draft':raise ValueError()
        if d.get('dependency')!=version(tm):
            if 'dependency' not in d:
                for c in d.get('task_changes',[]):tm.get_task(c['task_id'])
            raise ChangedProposal()
        if describe(tm,d)!=d['effects']:raise ChangedProposal()
        before=tm.day_targets(when.date().isoformat())
        item=execute(tm,d,when)
        tm.sync_day_targets(before,when,choices)
        d.update(status='confirmed',goal_id=item['id'])
        return item


@audited('confirm','goal_draft')
def execute(tm,d,when):
    mode=d['mode']
    if mode=='idea-project':
        return tm.project_from_idea(d['source'],d['title'],'',d['completion_criterion'])
    goal=None
    if mode=='goal':
        goal=tm.create_goal(d['period_type'],d['period'],d['title'],d['completion_criterion'],d['kind'],d['target_value'])
    elif mode=='breakdown':
        goal=tm.mutable_goal(d['source'])
    for new in d['proposed_tasks']:
        t=tm.create_task(**new,entry='goal' if goal else 'idea',source_idea_id=None if goal else d['source'],
                         created_at=when.isoformat(),goal_ids=[goal['id']] if goal else [])
    for row in d['task_changes']:
        i=row['task_id']
        task=tm.get_task(i)
        if row.get('delete'):
            tm.delete_task(i,when.isoformat())
            continue
        if row.get('link'):tm.update_goal_member(goal['id'],'task_ids',i,True)
        if set(row)&{'project_id','due_at','planned_date'}:
            tm.edit_task(i,tm.daily_plan_task_version(i),task['title'],task.get('description',''),
                row.get('project_id',task.get('project_id')),row.get('planned_date',task.get('planned_date','')),
                row.get('due_at',task.get('due_at','')))
        if 'status' in row and task['status']!=row['status']:
            tm.transition(i,row['status'],when,confirmed=True)
    return goal or t
