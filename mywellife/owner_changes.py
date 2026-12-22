"""Private owner-only business changes. Public audit envelopes remain value-free."""
from copy import deepcopy
from datetime import datetime
from .goal_periods import BEIJING
import hashlib
import json
from .audit import make_event


KINDS={'tasks':'task','projects':'project','ideas':'idea','goals':'goal',
       'maintenance_rules':'maintenance_rule','daily_plans':'daily_plan','task_tags':'task_tag'}
# Restrict data at capture, not only at the API.
COMMON='title description status created_at completed_at deleted_at weight source_idea_id'
FIELDS={
    'task':COMMON+' project_id planned_date due_at estimate_minutes value_basis next_action priority_override immediate_response tag_ids resume_date completion_note maintenance_rule_id maintenance_due_date original_rule_id effort',
    'project':COMMON+' parent_project_id purpose expected_outcome references task_links planned_start planned_end',
    'idea':'text state deleted_at created_at tasks projects',
    'goal':'title period period_type kind completion_criterion actual_value achieved target_value parent_goal_id monthly_goal_id task_ids project_ids scope cancelled_at deleted_at carried_to stopped',
    'maintenance_rule':'title frequency annual origin paused resume_day terminated deleted_at due_time lead_days interval_days next_due_date first_due_date weekdays month_days start_date end_date template skipped failures limit_backlog',
    'daily_plan':'date task_ids required_task_ids big_rock_task_ids candidate_task_ids manually_removed_task_ids manual_ids held_ids limit big_rock_limit capacity',
    'task_tag':'name color active order'}
NESTED=set('minutes note at day task_id counted weight mode tasks projects increment title description planned_date due_at tag_ids project_id estimate_minutes value_basis priority_override plan_lead'.split())
RESTRICTED={'deleted_at','completed_at','maintenance_rule_id','original_rule_id','carried_to',
            'stopped','terminated','skipped','failures','cancelled_at','next_due_date'}
LABELS={'task':'任务','project':'项目','idea':'想法','goal':'目标','daily_plan':'今日计划',
        'maintenance_rule':'维护规则','task_tag':'标签','effort':'耗时'}


def safe(value):
    if isinstance(value,list):return [safe(i) for i in value]
    if isinstance(value,dict):
        return {k:safe(v) for k,v in value.items() if k in NESTED or (len(k)==10 and k[4:5]=='-')}
    return value


def objects(data):
    return {(kind,i):row for key,kind in KINDS.items() for i,row in (
        data[key].items() if key=='daily_plans' else ((r['id'],r) for r in data[key]))}


def dependencies(kind,row):
    template=row.get('template') or {}
    for key,target in [('project_id','project'),('parent_project_id','project'),('source_idea_id','idea'),
                       ('maintenance_rule_id','maintenance_rule'),('original_rule_id','maintenance_rule'),
                       ('parent_goal_id','goal'),('carried_to','goal')]:
        ident=row.get(key) or template.get(key)
        if ident:yield (target,ident)
    for key,target in [('tag_ids','task_tag'),('task_ids','task'),('project_ids','project'),
                       ('references','project'),('tasks','task'),('projects','project')]:
        for ident in row.get(key,[]) or template.get(key,[]):
            if type(ident)is int:yield (target,ident)
    for link in row.get('task_links',[]):yield ('task',link['task_id'])


def digest(data,keys):
    records=objects(data)
    scope=set(keys)
    for key,row in records.items():
        refs=set(dependencies(key[0],row))
        if key in keys:scope.update(refs)
        if refs.intersection(keys):scope.add(key)
    history={}
    for e in data['audit_events']:
        key=e['object_type'],e['object_id']
        if key in scope:history[key]=e['id']
    values=[[k,history.get(k),{f:v for f,v in records.get(k,{}).items() if f not in
             ('revision','daily_plan_undo','checked_date','candidate_task_ids','over_limit','over_time')}]
            for k in sorted(scope,key=str)]
    return hashlib.sha256(json.dumps(values,sort_keys=True).encode()).hexdigest()


def capture(tm,before):
    events=tm.data['audit_events'][len(before['audit_events']):]
    if not events:return
    old=objects(before)
    rows=[]
    created=[]
    restricted=False
    for key,current in objects(tm.data).items():
        previous=old.get(key,{})
        if previous==current:continue
        kind,i=key
        changes={}
        for field in FIELDS[kind].split():
            if previous.get(field)==current.get(field):continue
            changes[field]=dict(before=safe(previous.get(field)),after=safe(current.get(field)))
            if field in RESTRICTED or (field=='status' and kind in ('project','task')):restricted=True
            if safe(previous.get(field))!=previous.get(field):restricted=True
        if not changes:continue
        if not previous:created.append(key)
        rows.append(dict(kind=kind,object_id=i,changes=changes,
                         absent=[k for k in changes if k not in previous]))
    for c in tm.data.get('corrections',[])[len(before.get('corrections',[])):]:
        for change in ([c['plan']] if c.get('plan') else [])+c.get('goals',[]):
            is_goal='period' in change
            rows.append(dict(kind='goal' if is_goal else 'daily_plan',
                object_id=change['id'] if is_goal else c['day'],absent=[],changes={
                'correction':dict(before=change['before'],after=change['after']),
                'reason':dict(before=None,after=c['reason']),
                'date':dict(before=None,after=c['day'])}))
        restricted=True
    if not rows:return
    from .day_review import record_progress
    if any(row['kind'] in ('project','goal','task') for row in rows):record_progress(tm,before,events[-1])
    keys={(r['kind'],r['object_id']) for r in rows}
    prior={ref for k in keys for ref in dependencies(k[0],old.get(k,{}))}
    simple=bool(created and len(rows)==1 and created[0][0]!='daily_plan'
                and not list(dependencies(created[0][0],objects(tm.data)[created[0]])))
    if created:restricted=not simple
    version=digest(tm.data,keys|prior)
    event=next((e for e in reversed(events) if (e['object_type'],e['object_id']) in keys),events[-1])
    if event.get('undo_of') or event['actor']=='scheduler':restricted=True
    if any(e['operation'] in ('postpone','task_transition','rule_action','work_change','tag_retire','correct_history','settle','confirm','undo') for e in events):restricted=True
    tm.data.setdefault('owner_changes',{})[event['id']]=dict(rows=rows,prior=sorted(prior,key=str),version=version,locked=restricted,created=simple)


def public_kind(row):
    return 'effort' if 'effort' in row['changes'] else row['kind']


class Ledger:
    def change_index(self):
        details=self.data.get('owner_changes',{})
        result=[]
        for event in reversed(self.data['audit_events']):
            record=details.get(event['id'])
            if not record:continue
            for row in record['rows']:
                result.append(dict(id=event['id'],kind=public_kind(row),object_id=row['object_id'],
                    operation=event['operation'],platform=event['platform'],actor=event['actor'],at=event['at'],
                    fields=list(row['changes'])))
        return result

    def change_detail(self,ident):
        record=self.data.get('owner_changes',{})[ident]
        keys={(r['kind'],r['object_id']) for r in record['rows']}
        keys.update(tuple(k) for k in record.get('prior',[]))
        version=digest(self.data,keys)
        reason=('已撤回' if record.get('used') else
                '后续记录已变化，无法直接撤回。请核对关联对象、成果或期次。' if version!=record['version'] else
                '涉及创建、状态或系统联动，请从原业务入口处理。' if record['locked'] else '')
        changes=[dict(kind=public_kind(row),object_id=row['object_id'],fields=row['changes']) for row in record['rows']]
        return dict(version=version,creation=record.get('created',False),allowed=not reason,reason=reason,changes=changes)

    def undo_change(self,ident,version,now=None):
        with self.business_transaction():
            detail=self.change_detail(ident)
            if not detail['allowed'] or detail['version']!=version:raise ValueError('Later changes')
            record=self.data['owner_changes'][ident]
            entries=objects(self.data)
            for row in record['rows']:
                item=entries[row['kind'],row['object_id']]
                if record.get('created'):
                    if row['kind']=='task_tag':
                        item['active']=False
                    else:
                        item['deleted_at']=(now or datetime.now(BEIJING)).isoformat()
                        if row['kind']=='maintenance_rule':item['paused']=True
                    if row['kind'] in ('task_tag','idea'):item['revision']=item.get('revision',0)+1
                    if row['kind']=='goal':self.data['goal_edit_revision']=self.data.get('goal_edit_revision',0)+1
                    continue
                for k,change in row['changes'].items():
                    if k in row['absent']:item.pop(k,None)
                    else:item[k]=deepcopy(change['before'])
                if row['kind'] in ('idea','task_tag'):item['revision']=item.get('revision',0)+1
                if row['kind']=='goal':self.data['goal_edit_revision']=self.data.get('goal_edit_revision',0)+1
                if row['kind']=='daily_plan':self._update_daily_plan_over_limit(item)
            if original_edit:=self.data.get('task_edit_recovery',{}).get(ident):
                original_edit['used']=True
            if original_goal:=self.data.get('goal_edit_recovery',{}).get(ident):
                original_goal['used']=True
            names=[t['name'].casefold() for t in self.list_tags() if t['active']]
            if len(names)!=len(set(names)):raise ValueError('Later changes')
            record['used']=True
            first=record['rows'][0]
            original=next(e for e in self.data['audit_events'] if e['id']==ident)
            event=make_event(original['module'],first['kind'],first['object_id'],'undo',first['changes'],undo_of=ident)
            self.data['audit_events'].append(event)
            return event
