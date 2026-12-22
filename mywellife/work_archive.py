"""Reversible project removal and conversion. References never imply ownership."""
from uuid import uuid4
import hashlib
import json
from .task_audit import journal
from .goal_work import work_version
from .project_state import graph, members, blockers


def subtree(tm,root):
    ids={root}
    pending=[root]
    while pending:
        current=pending.pop()
        for p in tm.list_projects():
            if p.get('parent_project_id')==current and p['id'] not in ids:
                ids.add(p['id'])
                pending.append(p['id'])
    return ids


def get_item(tm,kind,ident):
    if kind=='project':return tm.get_project(ident)
    if kind=='task':return tm.get_task(ident)
    raise ValueError('Unknown kind')


def affected(tm,kind,item,mode,choice):
    ident=item['id']
    projects=set()
    tasks=set()
    if mode in ('group','restore'):
        if not item.get('deleted_at'):raise ValueError('Not deleted')
        if mode=='group' and item.get('batch'):
            for key,ids in (('projects',projects),('tasks',tasks)):
                ids.update(t['id'] for t in tm.data[key] if t.get('batch')==item['batch'] and t.get('deleted_at'))
        (projects if kind=='project' else tasks).add(ident)
        if choice:
            for i in tasks:
                owner=tm.get_task(i).get('project_id')
                if owner and tm.get_project(owner).get('deleted_at'):projects.add(owner)
            for i in list(projects):
                parent=tm.get_project(i).get('parent_project_id')
                while parent and tm.get_project(parent).get('deleted_at'):
                    projects.add(parent)
                    parent=tm.get_project(parent).get('parent_project_id')
    elif item.get('deleted_at'):
        raise ValueError('Deleted')
    elif kind=='task' and mode=='promote':
        if item.get('maintenance_rule_id'):raise ValueError('Detach first')
        tasks.add(ident)
    elif kind=='project' and mode in ('single','tree','cascade','demote'):
        projects=subtree(tm,ident) if mode in ('tree','cascade') else {ident}
        tasks={t['id'] for t in tm.list_tasks() if t.get('project_id') in projects}
    else:
        raise ValueError('Invalid work action')
    return projects,tasks


class WorkArchive:
    def work_preview(self,kind,ident,mode,choice=False):
        item=get_item(self,kind,ident)
        projects,tasks=affected(self,kind,item,mode,choice)
        if mode=='single':
            projects.update(p['id'] for p in self.list_projects() if p.get('parent_project_id')==ident)
        if mode in ('group','restore'):
            tasks.update(t['id'] for t in self.list_tasks() if t.get('detached_from') in projects and not t.get('project_id'))
            projects.update([p['id'] for p in self.list_projects() if p.get('lifted_from') in projects
                             and p.get('parent_project_id')==self.get_project(p['lifted_from']).get('parent_project_id')])
        goals=[g['title'] for g in self.list_goals()
               if tasks.intersection(g['task_ids']) or projects.intersection(g.get('project_ids',[]))]
        blocked=[]
        if mode=='demote':
            unfinished,_=blockers(members(self.data)[ident])
            blocked.extend(self.get_task(i)['title'] for i in unfinished)
            blocked.extend(self.get_project(i)['title'] for i in graph(self.data)[1][ident])
        version=hashlib.sha256(json.dumps([work_version(self),kind,ident,mode,choice]).encode()).hexdigest()
        return dict(version=version,projects=[self.get_project(i)['title'] for i in sorted(projects)],
                    tasks=[self.get_task(i)['title'] for i in sorted(tasks)],goals=goals,blocked=blocked)

    @journal('work_change')
    def apply_work(self,now,kind,ident,mode,choice,version):
        item=get_item(self,kind,ident)
        plan=self.work_preview(kind,ident,mode,choice)
        if plan['version']!=version or plan['blocked']:raise ValueError('Review impact')
        projects,tasks=affected(self,kind,item,mode,choice)
        if mode in ('group','restore'):
            self._recover(projects,tasks)
            return item
        if mode=='promote':
            return self._promote(item,choice,now)
        result=self._demote(item,now) if mode=='demote' else item
        batch=uuid4().hex
        for p in self.list_projects():
            if p['id'] in projects:
                p.update(deleted_at=now.isoformat(),batch=batch)
            elif p.get('parent_project_id')==ident:
                p['lifted_from']=ident
                p['parent_project_id']=item.get('parent_project_id')
        for i in tasks:
            task=self.get_task(i)
            if mode=='cascade':
                self.delete_task(i,now.isoformat())
                task['batch']=batch
            else:
                task['detached_from']=task['project_id']
                task['project_id']=None
        return result

    def _recover(self,projects,tasks):
        for i in projects:
            p=self.get_project(i)
            p.pop('deleted_at',None)
            p.pop('batch',None)
        for i in projects:
            p=self.get_project(i)
            parent=p.get('parent_project_id')
            if parent and self.get_project(parent).get('deleted_at'):p['parent_project_id']=None
            for child in self.list_projects():
                if child.get('lifted_from')==i:
                    if child.get('parent_project_id')==p.get('parent_project_id'):
                        child['parent_project_id']=i
                    child.pop('lifted_from')
        for i in tasks:
            task=self.restore_task(i)
            task.pop('batch',None)
            owner=task.get('project_id')
            if owner and self.get_project(owner).get('deleted_at'):
                task['project_id']=None
        for t in self.list_tasks():
            if t.get('detached_from') in projects:
                if t.get('project_id') is None:t['project_id']=t['detached_from']
                t.pop('detached_from')

    def _promote(self,task,keep,now):
        i=task['id']
        project=self.create_project(task['title'],description=task.get('description',''),
            parent_project_id=task.get('project_id'),goal_ids=self.linked_goals('task_ids',i))
        project.update(prior_completion=task.get('completed_at',''),source_idea_id=task.get('source_idea_id'),converted_task=i)
        task['converted_project']=project['id']
        if keep:
            task['project_id']=project['id']
        else:
            self.delete_task(i,now.isoformat())
        return project

    def _demote(self,project,now):
        i=project['id']
        task=self.create_task(project['title'],description=project.get('description',''),
            project_id=project.get('parent_project_id'),created_at=now.isoformat(),
            goal_ids=self.linked_goals('project_ids',i))
        task.update(prior_completion=project.get('completed_at',''),source_idea_id=project.get('source_idea_id'),converted_project=i,entry='conversion')
        project['converted_to_task']=task['id']
        if project.get('completed_at'):
            self.set_task_status(task['id'],'done',project['completed_at'])
        return task
