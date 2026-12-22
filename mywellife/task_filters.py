"""Store query terms only, keeping calendar ranges relative to the day of use."""
from datetime import date
from .task_audit import journal

CHOICES = {
    'filter': 'all todo in_progress done overdue unfinished due today unplanned conflicts',
    'status': 'todo in_progress waiting paused done cancelled',
    'range': 'day week month', 'sort': 'due name newest', 'relation': 'owner linked',
    'important': 'yes no', 'urgent': 'yes no',
    'source': 'project tasks today idea maintenance unknown',
}


def validate_query(query):
    if type(query) is not dict:
        raise ValueError()
    for key, value in query.items():
        if not isinstance(value, str) or not value or len(value)>500 or not value.isprintable():
            raise ValueError()
        value.encode('utf-8')
        if key in CHOICES:
            if value not in CHOICES[key].split():
                raise ValueError()
        elif key in ('start','end','planned'):
            if date.fromisoformat(value).isoformat()!=value:
                raise ValueError()
        elif key in ('project','goal','tag'):
            if not value.isascii() or not value.isdecimal() or int(value)<1:
                raise ValueError()
        elif key!='q':
            raise ValueError()
    if query.get('start','')>query.get('end','9999-12-31'):
        raise ValueError()
    if 'range' in query and ('start' in query or 'end' in query):
        raise ValueError()
    return dict(query)


class TaskFilters:
    def _filter_name(self, name, current=None):
        name=name.strip()
        if not name or len(name)>60 or not name.isprintable():
            raise ValueError()
        for item in self.data['task_filters']:
            if item['id']!=current and item['name'].casefold()==name.casefold():
                raise ValueError()
        return name

    @journal('filter_save')
    def save_filter(self,name,query):
        item=dict(id=self.data['next_filter_id'],name=self._filter_name(name),query=validate_query(query))
        self.data['task_filters'].append(item)
        self.data['next_filter_id']+=1
        return item

    @journal('filter_manage')
    def change_filter(self,ident,operation,name):
        items=self.data['task_filters']
        item=next((f for f in items if f['id']==ident),None)
        if not item:
            raise KeyError(ident)
        if operation=='rename':
            item['name']=self._filter_name(name,ident)
        elif operation=='default':
            self.data['default_filter']=ident
        elif operation=='delete':
            items.remove(item)
            if self.data['default_filter']==ident:
                self.data['default_filter']=None
        else:
            raise ValueError()
        return item
