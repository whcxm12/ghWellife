"""Validate the complete project graph before the outer business write."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from functools import wraps
import hashlib
import json

from .audit import make_event
from .maintenance_schedule import ZONE

_choice=ContextVar('project_reopen',default=('',None))


@contextmanager
def approval(version,now):
    token=_choice.set((version,now))
    try:
        yield
    finally:
        _choice.reset(token)


class ReopenRequired(ValueError):
    def __init__(self,projects,version):
        self.ids=[p['id'] for p in projects]
        self.version=version
        self.titles=[p['title'] for p in projects]
        super().__init__('Confirm reopening affected projects')

    def response(self):
        return dict(error='reopen_required',titles=self.titles,version=self.version)


def guarded(fn):
    @wraps(fn)
    def call(self,*args,**kwargs):
        with self.business_transaction():
            return fn(self,*args,**kwargs)
    return call


def graph(data):
    projects={p['id']:p for p in data['projects'] if not p.get('deleted_at')}
    children={i:set(p.get('references',[])) & projects.keys() for i,p in projects.items()}
    for i,p in projects.items():
        parent=p.get('parent_project_id')
        if parent in projects:
            children[parent].add(i)
    return projects,children


def members(data):
    projects,children=graph(data)
    tasks={i:set() for i in projects}
    live={t['id']:t for t in data['tasks'] if not t.get('deleted_at') and t['status']!='cancelled'}
    for i,t in live.items():
        if t.get('project_id') in tasks:
            tasks[t['project_id']].add(i)
    for i,p in projects.items():
        tasks[i].update(l['task_id'] for l in p.get('task_links',[]) if l['counted'] and l['task_id'] in live)
    return {i:({tid:live[tid]['status'] for tid in tasks[i]},
               {pid:projects[pid]['status'] for pid in ids if projects[pid]['status']!='cancelled'})
            for i,ids in children.items()}


def blockers(state):
    tasks,children=state
    return ([i for i,s in tasks.items() if s!='done'],[i for i,s in children.items() if s!='completed'])


def check_graph(data):
    projects,edges=graph(data)
    pending={i:len(ids) for i,ids in edges.items()}
    parents={i:set() for i in projects}
    for i,ids in edges.items():
        for target in ids:
            parents[target].add(i)
    ordered=[i for i,n in pending.items() if n==0]
    for i in ordered:
        for parent in parents[i]:
            pending[parent]-=1
            if not pending[parent]:
                ordered.append(parent)
    if len(ordered)!=len(projects):
        raise ValueError('Project cycle')
    return ordered


def reconcile(before,data):
    choice,when=_choice.get()
    projects=data['projects']
    if not projects or (before['projects']==projects and before['tasks']==data['tasks']):
        return
    old=members(before)
    current=members(data)
    by_id={p['id']:p for p in projects}
    previous={p['id']:p for p in before['projects']}
    affected=[]
    stamp=(when or datetime.now(ZONE)).isoformat()
    for i in check_graph(data):
        p=by_id[i]
        tasks,children=current[i]
        children.update({k:by_id[k]['status'] for k in children})
        prior=old.get(i,({},{}))
        resumed=p['status']=='active' and previous.get(i,{}).get('status') in ('paused','cancelled')
        if (prior==current[i] and not resumed) or p['status'] in ('paused','cancelled'):
            continue
        incomplete=any(blockers(current[i]))
        started=any(s not in ('todo','not_started') for s in [*tasks.values(),*children.values()])
        if p['status']=='completed':
            if i not in previous or previous[i]['status']!='completed':
                continue
            if not incomplete and not (children.keys()-prior[1].keys() or tasks.keys()-prior[0].keys()):
                continue
            affected.append(p)
            p['status']='active'
            p.pop('completed_at',None)
        elif (tasks or children) and not incomplete:
            p['status']='pending'
        elif started or p['status'] in ('pending','active'):
            p['status']='active'
        if started and not p.get('started_at'):
            p['started_at']=stamp
        changed=[key for key in ('status','started_at','completed_at') if previous.get(i,{}).get(key)!=p.get(key)]
        if changed:
            data['audit_events'].append(make_event('tasks','project',i,'project_progress',changed))
    if affected:
        version=hashlib.sha256(json.dumps([before['projects'],old,[p['id'] for p in affected]],
                                          sort_keys=True).encode()).hexdigest()
        if choice!=version:
            raise ReopenRequired(affected,version)
    elif choice:
        raise ValueError('Project impact changed')
