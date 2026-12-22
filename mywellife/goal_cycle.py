"""Period close captures only business fields, independently of future task edits."""
from copy import deepcopy
from .goal_periods import bounds, goal_view, validated_parent
from .goal_audit import audited
from .goal_work import ids as checked
from .task_audit import automatic_context
from .indicators import measure


def editable(goal):
    return not any(goal.get(k) for k in ('deleted_at','snapshot','cancelled_at'))


def project_result(tm,g,day):
    period=goal_view(g)
    if g.get('indicator'):
        return dict(period,indicator=g['indicator'],**measure(g,day))
    if g['kind']=='qualitative' and (g.get('scope') or g.get('task_ids') or g.get('project_ids')):
        return dict(period,**tm.scope_progress(g))
    return dict(period,progress=tm.get_dashboard_goal_status(g,day))


def capture(tm,g,day):
    result=project_result(tm,g,day)
    members=set(result.get('available',[]))|set(g['task_ids'])
    fields=('id','title','status','project_id','parent_project_id','weight','tag_ids',
            'task_links','references','completed_at','deleted_at','estimate_minutes','effort')
    tasks=[{k:t[k] for k in fields if k in t} for t in tm.data['tasks'] if t['id'] in members]
    projects=set(result.get('covered',[]))|set(g.get('project_ids',[]))|{t.get('project_id') for t in tasks}
    tags={i for t in tasks for i in t.get('tag_ids',[])}
    return deepcopy(dict(day=day,result=result,tasks=tasks,
        projects=[{k:p[k] for k in fields if k in p} for p in tm.data['projects'] if p['id'] in projects],
        tags=[{k:t.get(k) for k in ('id','name')} for t in tm.data['task_tags'] if t['id'] in tags],
        title=g['title'],parent_goal_id=g.get('parent_goal_id'),scope=g.get('scope',{})))


class GoalCycle:
    def mutable_goal(self,goal_id):
        goal=self.get_goal(goal_id)
        if not editable(goal):
            raise ValueError('Closed goal')
        return goal

    def settle_goals(self,now):
        day=now.date().isoformat()
        from .history_adjust import settle_plans
        with self.lock, automatic_context('system'):
            settle_plans(self,day)
            for g in self.data['goals']:
                end=goal_view(g)['end']
                if not g.get('snapshot') and not g.get('cancelled_at') and g.get('track_history') and end and end<day:
                    self._settle_goal(g['id'],day)

    @audited('settle','goal')
    def _settle_goal(self,ident,day):
        g=self.get_goal(ident)
        g['snapshot']=capture(self,g,day)
        return g

    @audited('edit','goal')
    def edit_goal(self,ident,title,period_type,period,parent_goal_id,completion_criterion,ids,projects):
        g=self.mutable_goal(ident)
        if not title.strip() or not completion_criterion.strip():
            raise ValueError()
        bounds(period_type,period)
        if g.get('indicator',{}).get('from_goal') and period!=g['period']:
            raise ValueError('Check baseline before changing period')
        g.update(title=title.strip(),period_type=period_type,period=period,completion_criterion=completion_criterion.strip())
        self.link_goal_parent(ident,parent_goal_id)
        for child in self.list_goals():
            if child.get('parent_goal_id')==ident and editable(child):
                validated_parent(self,child['period_type'],child['period'],ident,child['id'])
        for key,values in [('task_ids',ids),('project_ids',projects)]:
            for i in set(g.get(key,[]))^set(checked(values)):
                self.update_goal_member(ident,key,i,i in values)
        return g

    @audited('lifecycle','goal')
    def goal_action(self,ident,action,now):
        g=self.get_goal(ident)
        if bool(g.get('deleted_at'))!=(action=='restore'):
            raise ValueError()
        if action=='cancel':
            self.mutable_goal(ident)['cancelled_at']=now.isoformat()
        elif action=='delete':
            g['deleted_at']=now.isoformat()
        elif action=='restore':
            g.pop('deleted_at')
        elif action=='stop' and g.get('snapshot') and not g.get('carried_to'):
            g['stopped']=True
        else:
            raise ValueError()
        return g

    @audited('carry','goal')
    def carry_goal(self,ident,period_type,period,ids,title):
        old=self.get_goal(ident)
        snap=old.get('snapshot')
        if not snap or old.get('deleted_at') or old.get('stopped'):
            raise ValueError()
        key=[period_type,period,sorted(checked(ids)),title]
        if old.get('carried_to'):
            if key==old['carry_key']:return self.get_goal(old['carried_to'])
            raise ValueError('Already carried')
        if bounds(period_type,period)[0]<=snap['result']['end']:
            raise ValueError('Choose later period')
        allowed=set(snap['result'].get('included',old['task_ids']))
        remaining={t['id'] for t in snap['tasks'] if t['status'] not in ('done','cancelled')} & allowed
        if not ids or set(ids)-remaining or any(self.get_task(i).get('deleted_at') for i in ids):
            raise ValueError('Select remaining work')
        new=self.create_goal(period_type,period,title,old['completion_criterion'],'qualitative')
        new.update(task_ids=list(ids),carried_from=ident)
        old.update(carried_to=new['id'],carry_key=key)
        return new
