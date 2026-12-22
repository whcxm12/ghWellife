"""The execution of a scope and acceptance of its project outcomes are distinct."""
from .project_tree import resolve, summary
from .goal_audit import audited
from .goal_cycle import project_result
from .goal_work import ids
from .goal_periods import goal_view


def available(tm,goal):
    projects={p['id']:p for p in tm.list_projects() if p['status']!='cancelled'}
    roots=set(goal.get('project_ids',[])) & projects.keys()
    covered,work=resolve(tm.data,roots,goal['task_ids'])
    return projects,roots,covered,work


class Scope:
    @audited('scope','goal')
    def set_goal_scope(self,goal_id,mode,tasks,projects,increment=0):
        goal=self.mutable_goal(goal_id)
        if mode not in ('whole','selected','increment') or goal['kind']!='qualitative':
            raise ValueError('Invalid scope')
        _,_,covered,work=available(self,goal)
        if set(ids(tasks))-work.keys() or set(ids(projects))-covered:
            raise ValueError('Invalid selection')
        if mode=='increment' and (type(increment)is not int or increment<1):
            raise ValueError('Expected additions required')
        goal['scope']=dict(mode=mode,tasks=tasks,projects=projects,increment=increment)
        return goal

    def scope_progress(self,goal):
        projects,roots,covered,work=available(self,goal)
        whole=summary(work)
        spec=goal.get('scope',{})
        mode=spec.get('mode','whole')
        required=roots
        selected=work
        if mode=='selected':
            required=set(spec['projects']) & covered
            _,nested=resolve(self.data,required,[])
            selected={i:row for i,row in nested.items() if i in work}
            selected.update({i:work[i] for i in spec['tasks'] if i in work})
        elif mode=='increment':
            period=goal_view(goal)
            selected={i:row for i,row in work.items()
                      if not row[1] or self.get_task(i).get('completed_at','')[:10]>=period['start']}
            required=set()
        stats=summary(selected)
        if mode=='increment':
            stats.update(count=spec['increment'],percent=round(100*stats['done']/spec['increment'],2))
        pending=[i for i in required if projects[i]['status']!='completed']
        done=bool(selected) and not pending and stats['count']<=stats['done']
        status=('待补范围' if not selected else '已达成' if done else
                '待确认成果' if pending and stats['count']==stats['done'] else '进行中')
        label=f"执行 {stats['percent']}% · {status}" if selected else status
        return dict(done=done,progress=label,whole=whole,execution=stats,
                    available=sorted(work),included=sorted(selected),covered=sorted(covered),
                    pending=sorted(pending),scope=spec)

    def goal_projection(self,goal,today):
        period=goal_view(goal)
        if goal.get('snapshot'):
            snap=goal['snapshot']
            return dict(snap['result'],snapshot=snap,latest=project_result(self,goal,today),
                        stopped=goal.get('stopped'),carried_to=goal.get('carried_to'))
        if goal.get('cancelled_at'):
            return dict(period,progress='已取消',cancelled_at=goal['cancelled_at'],done=False)
        if goal.get('indicator'):
            return project_result(self,goal,today)
        active=period['start']<=today<=period['end']
        if goal['kind']=='qualitative' and (goal.get('project_ids') or goal.get('scope') or goal.get('task_ids')):
            if active:
                return {**period,**self.scope_progress(goal)}
        return dict(period,progress=self.get_dashboard_goal_status(goal,today))
