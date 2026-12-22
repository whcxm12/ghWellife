"""Idea processing state and many independent conversion results."""
from .task_audit import journal


class Ideas:
    def idea_view(self,item):
        def related(collection):
            linked=set(item.get(collection,[]))
            return [v['id'] for v in self.data[collection]
                    if v.get('source_idea_id')==item['id'] or v['id'] in linked]
        tasks,projects=related('tasks'),related('projects')
        state=item.get('state','pending')
        if state=='pending' and (tasks or projects):
            state='converted'
        return dict(id=item['id'],text=item['text'],state=state,created_at=item.get('created_at',''),
                    revision=str(item.get('revision',0)),deleted_at=item.get('deleted_at',''),
                    tasks=tasks,projects=projects)

    def live_idea(self,ident):
        idea=self.get_idea(ident)
        if idea.get('deleted_at'):
            raise KeyError(ident)
        return idea

    @journal('idea_project')
    def project_from_idea(self,ident,title,purpose,expected_outcome):
        self.live_idea(ident)
        project=self.create_project(title,purpose=purpose,expected_outcome=expected_outcome)
        project['source_idea_id']=ident
        return project

    @journal('idea_change')
    def change_idea(self,ident,operation,now,text='',target=None):
        item=self.get_idea(ident)
        if operation=='restore':
            if not item.pop('deleted_at',None):
                raise ValueError()
        elif item.get('deleted_at'):
            raise KeyError(ident)
        elif operation=='delete':
            item['deleted_at']=now.isoformat()
        elif operation=='edit':
            if not text.strip():
                raise ValueError('Empty idea')
            item['text']=text.strip()
        elif operation in ('archive','pending','saved'):
            item['state']=operation
        elif operation in ('link-task','link-project'):
            task=operation=='link-task'
            obj=self.get_task(target) if task else self.get_project(target)
            if obj.get('deleted_at'):
                raise ValueError('Unavailable')
            ids=item.setdefault('tasks' if task else 'projects',[])
            if target not in ids:
                ids.append(target)
        else:
            raise ValueError('Invalid action')
        item['revision']=item.get('revision',0)+1
        return item
