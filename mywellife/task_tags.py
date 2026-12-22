"""User-defined tags. Retired names remain available for old records."""
import re
from .task_audit import journal


class TaskTags:
    def list_tags(self):
        return sorted(self.data['task_tags'], key=lambda t:(t['order'], t['id']))

    def validate_tags(self, ids, previous=()):
        if not isinstance(ids,list) or any(type(i) is not int for i in ids):
            raise ValueError('Invalid tags')
        if set(ids)-{t['id'] for t in self.list_tags() if t['active']}-set(previous):
            raise ValueError('Unknown or inactive tag')
        return sorted(set(ids))

    def _active_tag(self, key):
        for tag in self.list_tags():
            if tag['id']==key and tag['active']:
                return tag
        raise ValueError('Inactive tag')

    @journal('tag_save')
    def save_tag(self, name, color, order, tag_id=None):
        name=name.strip()
        if not name or len(name)>60 or not re.fullmatch(r'#[0-9a-fA-F]{6}',color):
            raise ValueError('Invalid tag')
        if any(t['id']!=tag_id and t['active'] and t['name'].casefold()==name.casefold() for t in self.list_tags()):
            raise ValueError('Duplicate tag')
        if tag_id is None:
            known=[t['id'] for t in self.list_tags()]
            known.extend(i for task in self.data['tasks'] for i in task.get('tag_ids',[]) if type(i) is int)
            tag=dict(id=max(known,default=0)+1,active=True)
            self.data['task_tags'].append(tag)
        else:
            tag=self._active_tag(tag_id)
        tag.update(revision=tag.get('revision',0)+1,name=name,color=color,order=int(order))
        return tag

    @journal('tag_retire')
    def retire_tag(self, tag_id, target=None):
        tag=self._active_tag(tag_id)
        if target is not None:
            if target==tag_id:
                raise ValueError('Select a different tag')
            self._active_tag(target)
            for task in self.data['tasks']:
                ids=task.get('tag_ids',[])
                if tag_id in ids and not task.get('deleted_at'):
                    task['tag_ids']=sorted((set(ids)-{tag_id})|{target})
            tag['merged_into']=target
        tag['active']=False
        return tag
