"""Build one goal's optional work structure in the same write as its draft."""
from .task_audit import journal
import hashlib
import json


def work_version(tm):
    payload=[tm.data[k] for k in ('tasks','projects','goals')]
    return hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()


def ids(value):
    if type(value) is not list or any(type(i) is not int or i<1 for i in value) or len(value)!=len(set(value)):
        raise ValueError('Invalid choices')
    return list(value)


class GoalWork:
    def linked_goals(self,collection,ident):
        return [g['id'] for g in self.list_goals() if ident in g.get(collection,[]) and not (g.get('snapshot') or g.get('cancelled_at'))]

    def set_memberships(self,collection,ident,goals):
        desired=set(ids(goals))
        current=set(self.linked_goals(collection,ident))
        for goal_id in current^desired:
            self.update_goal_member(goal_id,collection,ident,goal_id in desired)

    @journal('compose_goal')
    def compose_goal(self,goal_id,draft,now):
        keys={'tasks','projects','moves','new_tasks','new_projects','title'}
        if not isinstance(draft,dict) or set(draft)!=keys or not isinstance(draft['title'],str):
            raise ValueError('Invalid composition')
        goal=self.mutable_goal(goal_id)
        tasks,projects=ids(draft['tasks']),ids(draft['projects'])
        moves=draft['moves']
        if not isinstance(moves,list) or any(type(v)is not str for v in moves):
            raise ValueError()
        if not isinstance(draft['new_projects'],list) or any(type(v)is not str for v in draft['new_projects']):
            raise ValueError()
        if not isinstance(draft['new_tasks'],list):
            raise ValueError()
        allowed={'title','description','project_id','planned_date','due_at','goal_ids','tag_ids',
                 'weight','estimate_minutes','next_action','value_basis','immediate_response'}
        for row in draft['new_tasks']:
            if not isinstance(row,dict) or set(row)-allowed or 'title' not in row:
                raise ValueError('Invalid draft')
            tasks.append(self.create_task(**row,entry='goal',created_at=now.isoformat())['id'])
        for title in draft['new_projects']:
            projects.append(self.create_project(title)['id'])
        size=len(tasks)+len(projects)
        if not size:
            raise ValueError('Select work first')
        if size==1:
            self.update_goal_member(goal_id,'task_ids' if tasks else 'project_ids',(tasks or projects)[0],True)
            return goal
        parent=self.create_project(draft['title'])
        ident=parent['id']
        parent['references']=[]
        for i in projects:
            item=self.get_project(i)
            if not item.get('parent_project_id') or 'p'+str(i) in moves:
                item['parent_project_id']=ident
            else:
                parent['references'].append(i)
        for i in tasks:
            item=self.get_task(i)
            if item.get('deleted_at'):
                raise ValueError()
            if not item.get('project_id') or 't'+str(i) in moves:
                item['project_id']=ident
            else:
                self.link_project_task(ident,i,True)
        for i in tasks:
            if i in goal['task_ids']:
                self.update_goal_member(goal_id,'task_ids',i,False)
        self.update_goal_member(goal_id,'project_ids',ident,True)
        return goal
