"""Explicit task/project/maintenance page adapter over existing business services."""
from .day_targets import DayConfirmation
from datetime import datetime,timedelta
import hashlib
import json
import re
from urllib.parse import parse_qs, urlsplit
from .audit import audit_context
from .goal_work import work_version
from .goal_cycle import editable
from .task_bulk import BatchChanged
from .project_state import ReopenRequired, approval, members, blockers
from .task_api import BEIJING
from .maintenance_schedule import preview, backlog
from .task_lifecycle import completed_at
from .task_management import QUADRANT_LABELS,StaleTaskError

class TaskPagesHandlerMixin:
 def handle_task_pages_get(self,path,include_body):
  receipt = path == self.base_path+'api/workspace/receipt'
  changes=path==self.base_path+'api/workspace/changes'
  if not changes and not receipt and path!=self.base_path+'api/workspace':return False
  if not self.is_signed_in():self.task_json({'error':'unauthenticated'},401,include_body);return True
  tm=self.task_management;now=(self.now or datetime.now(BEIJING)).astimezone(BEIJING)
  with tm.lock, audit_context(platform='web'):
   if changes:
    query=parse_qs(urlsplit(self.path).query,keep_blank_values=True)
    if not query:self.task_json({'items':tm.change_index()},include_body=include_body)
    elif set(query)=={'event'} and len(query['event'])==1:
     try:self.task_json(tm.change_detail(query['event'][0]),include_body=include_body)
     except KeyError:self.task_json({'error':'not_found'},404,include_body)
    else:self.task_json({'error':'invalid_fields'},400,include_body)
    return True
   if receipt:
    query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
    keys = query.get('request_id', [])
    if len(query)!=1 or len(keys)!=1 or not re.fullmatch('[a-f0-9]{32}',keys[0]):
     self.task_json({'error':'invalid_fields'},400,include_body)
    else:
     record=tm.data.get('workspace_receipts',{}).get(keys[0])
     self.task_json({'saved':True,'id':record['id']} if record else {'saved':False},include_body=include_body)
    return True
   tm.get_daily_plan(now.date().isoformat(),now=now)
   tasks=list(tm.list_tasks());deleted=list(tm.list_deleted_tasks())
   scope=members(tm.data)
   project_fields=('converted_task','prior_completion','started_at','completed_at','id','title','purpose','expected_outcome','source_idea_id','status',
                   'description','parent_project_id','planned_start','planned_end')
   rule_fields=('resume_day','resume_error','actions','terminated','project_block','start_date','end_date','origin','annual','id','title','frequency','day_of_month','lead_days','first_due_date','interval_days','next_due_date','paused')
   day=now.date().isoformat()
   plan=tm.data['daily_plans'].get(day,{})
   from .preferences import settings
   result={'settings':settings(tm),'advisors':[{k:m[k] for k in ('name','id')} for m in tm.list_ai_models()],
    'day_targets':sorted(tm.day_targets(day)),'plan_ids':plan.get('task_ids',[]),
    'removed_ids':plan.get('manually_removed_task_ids',[]),'rocks':plan.get('big_rock_task_ids',[]),
    'rock_limit':tm.data['big_rock_limit'],'over_limit':plan.get('over_limit',False),
    'work_version':work_version(tm),'corrections':tm.data.get('corrections',[]),
    'removed_goals':[dict(id=g['id'],title=g['title'],deleted_at=g['deleted_at']) for g in tm.data['goals'] if g.get('deleted_at')],
    'removed_rules':[dict(id=r['id'],title=r['title'],deleted_at=r['deleted_at'],rule_version=str(r.get('revision',0))) for r in tm.data['maintenance_rules'] if r.get('deleted_at')],
    'server_time':now.isoformat(),'date':now.date().isoformat(),'ideas':[{'id':i['id'],'text':i['text']} for i in tm.list_ideas()],
    'idea_records':[tm.idea_view(i) for i in tm.data['ideas']],
    'task_filters':tm.data['task_filters'],'default_filter':tm.data['default_filter'],
    'tags':tm.list_tags(),'goal_names':{g['id']:g['title'] for g in tm.list_goals() if editable(g)},
    'tasks':[self.task_projection(t,now) for t in tasks],
    'deleted':[dict(self.task_projection(t,now),deleted_at=t.get('deleted_at',''),grouped=bool(t.get('batch'))) for t in deleted],
    'removed_projects':[dict(id=p['id'],title=p['title'],converted_to_task=p.get('converted_to_task'),parent_project_id=p.get('parent_project_id'),
      deleted_at=p['deleted_at'],grouped=bool(p.get('batch'))) for p in tm.data['projects'] if p.get('deleted_at')],
    'project_version':tm.project_tree_version(),
    'projects':[dict({k:p.get(k,'') for k in project_fields},goal_ids=tm.linked_goals('project_ids',p['id']),references=p.get('references',[]),blockers=blockers(scope[p['id']]),progress=tm.project_progress(p['id']),task_links=p.get('task_links',[]),completed_count=tm.get_project_task_counts(p['id'])[0],task_count=tm.get_project_task_counts(p['id'])[1]) for p in tm.list_projects()],
    'rules':[dict({k:r.get(k,'') for k in rule_fields},history=tm.rule_history(r['id'],now),held=[t['title'] for t in tm.list_maintenance_tasks(r['id']) if not t.get('deleted_at') and t['status']=='paused' and r.get('held_tasks',{}).get(str(t['id']))==t.get('status_revision',0)],template=r.get('template'),backlog=backlog(tm,r),limit_backlog=bool(r.get('limit_backlog')),weekdays=r.get('weekdays',[]),month_days=r.get('month_days',[]),rule_version=str(r.get('revision',0)),
                   due_time=r.get('due_time','18:00'),skipped=r.get('skipped',{})) for r in tm.list_maintenance_rules()],
    'due_ids':[t['id'] for t in tm.list_due_tasks(now.replace(tzinfo=None))],
    'overdue_ids':[t['id'] for t in tm.list_due_tasks(now.replace(tzinfo=None),overdue_only=True)],
    'conflict_ids':[t['id'] for t in tm.list_schedule_conflicts()],
    'urgency_threshold_hours':tm.get_urgency_threshold(),'quadrants':QUADRANT_LABELS}
  self.task_json(result,include_body=include_body);return True

 def handle_task_pages_post(self,path):
  if path!=self.base_path+'api/workspace/action':return False
  if not self.is_signed_in():self.task_json({'error':'unauthenticated'},401);return True
  try:
   data=self.read_json(size_status=413,size_error='request_size',content_error='content_type',invalid_error='输入无效，请检查必填内容、日期与数值。')
   if data is None:return True
   if not isinstance(data.get('csrf_token'),str) or not self.has_valid_csrf({'csrf_token':data['csrf_token']}):self.task_json({'error':'csrf'},403);return True
   action=data.get('action');tm=self.task_management
   reopen=data.pop('reopen_version','')
   choices=data.pop('day_decisions',None)
   backfill=data.pop('backfill_version','')
   request_id=data.pop('request_id','')
   if not isinstance(request_id,str) or (request_id and not re.fullmatch('[a-f0-9]{32}',request_id)):
    raise ValueError()
   schemas={'idea':('text',),'idea-task':('id',),'idea-project':('id','title','purpose','expected_outcome'),
    'project-task':('id','title'),'project-complete':('id','confirmed'),'project-reopen':('id',),
    'status':('id','version','status','confirmed'),'priority-inputs':('id','version','value_basis','immediate_response'),
    'priority-override':('id','version','priority_override'),'next-action':('id','version','next_action'),
    'delete':('id','version'),'restore':('id','version'),'urgency':('hours',),
    'monthly-rule':('title','day_of_month','lead_days'),'completion-rule':('title','first_due_date','interval_days','lead_days'),
    'rule-edit':('id','title','day_of_month','lead_days','first_due_date','interval_days'),
    'rule-pause':('id',),'rule-next':('id','next_due_date')}
   project_fields=('title','purpose','description','expected_outcome','planned_start','planned_end','parent_project_id')
   schemas['preferences']=('area','values','settings_version','option')
   schemas['filter-save']=('name','query')
   schemas['filter-manage']=('id','operation','name')
   schemas['project-state']=('id','status')
   work_fields=('kind','id','mode','option')
   schemas['work-preview']=work_fields
   schemas['work-apply']=work_fields+('work_version','confirmed')
   schemas['goal-action']=('id','operation','work_version')
   schemas['goal-edit']=('id','title','period_type','period','parent_goal_id','completion_criterion','ids','projects','work_version')
   schemas['goal-carry']=('id','title','period_type','period','ids','work_version')
   schemas['rule-action']=('id','operation','rule_version','day','effect','option','clock')
   schemas['occurrence-detach']=('id','version','choice','due')
   schemas['occurrence-retry']=('id','day','rule_version')
   schemas['history-preview']=('id','day')
   schemas['history-adjust']=('id','day','ids','option','reason','impact_version')
   schemas['change-undo']=('event_id','change_version')
   schemas['replan']=('id','version')
   schemas['day-action']=('id','version','operation','choice')
   schemas['goal-scope']=('id','mode','ids','projects','work_version','increment')
   schemas['postpone']=('id','version','choice','custom','move_due')
   schemas['transition']=('id','version','status','confirmed','actual','resume_date','note','following','create_next')
   batch=('ids','operation','value')
   schemas['batch-preview']=batch
   schemas['batch-apply']=batch+('token','confirmed')
   schemas['effort']=('id','version','day','minutes','note')
   if 'extra_minutes' in data:schemas['transition']+=('extra_minutes',)
   schemas['project-link']=('id','task_id','counted','link_weight','remove','tree_version')
   if 'goal_ids' in data:project_fields+=('goal_ids',)
   schemas['project-create']=project_fields+('tree_version',)
   schemas['project-edit']=project_fields+('tree_version','id')
   schemas['task-create']=('title','description','project_id','planned_date','due_at','weight',
                           'immediate_response','value_basis','next_action','entry')
   schemas['tag-save']=('name','color','order')+(('id','tag_version') if 'id' in data else ())
   schemas['tag-retire']=('id','target','tag_version','target_version')
   schemas['idea-change']=('id','operation','revision','text','target')
   if data.get('entry')=='idea':schemas['task-create']+=('source_idea_id',)
   if data.get('entry')=='project':schemas['task-create']+=('context_project_id','counted','link_weight')
   if 'day_choice' in data:schemas['task-create']+=('day_choice','day_operation')
   if 'rejoin' in data and action in ('transition','status'):schemas[action]+= ('rejoin',)
   if 'remove_target' in data:schemas['transition']+=('remove_target',)
   if 'goal_ids' in data:schemas['task-create']+=('goal_ids',)
   if 'estimate_minutes' in data:schemas['task-create']+=('estimate_minutes',)
   if 'tag_ids' in data:schemas['task-create']+=('tag_ids',)
   schemas['goal-create']=('period_type','period','title','completion_criterion','kind','target_value','parent_goal_id')
   if 'indicator' in data:schemas['goal-create']+=('indicator',)
   if 'work' in data:schemas['goal-create']+=('work','work_version')
   schemas['goal-work']=('id','work','work_version')
   schemas['goal-actual']=('id','actual_value','revision')
   schemas['goal-parent']=('id','parent_goal_id','revision')
   schedule=('frequency','title','weekdays','lead_days','due_time','day_of_month','first_due_date','interval_days')
   schedule+=tuple(k for k in ('template','sync','sync_version','limit_backlog','month_days','annual','origin','start_date','end_date') if k in data)
   for key in ('schedule-preview','schedule-save'):
    schemas[key]=schedule+(('id','rule_version') if 'id' in data else ())
   fields=set(schemas.get(action,()))|{'action','csrf_token'}
   if action in ('status','transition') and 'completion_date' in data:fields.add('completion_date')
   if action not in schemas or set(data)!=fields:raise ValueError()
   if 'completion_date' in data and (not isinstance(data['completion_date'],str) or len(data['completion_date'])!=10):raise ValueError()
   for key in schemas[action]:
    value=data[key]
    if key in ('id','task_id','context_project_id','source_idea_id'):
     if type(value)is not int or value<=0:raise ValueError()
    elif key in ('values','indicator','query','work','template'):
     if not isinstance(value,dict):raise ValueError()
    elif key in ('tag_ids','ids','goal_ids','projects'):
     if not isinstance(value,list) or any(type(i)is not int or i<=0 for i in value):raise ValueError()
    elif key=='month_days':
     if not isinstance(value,list) or len(value)>31 or any(type(day)is not int or not 1<=day<=31 for day in value):raise ValueError()
    elif key=='weekdays':
     if not isinstance(value,list) or len(value)>7 or any(type(day)is not int or not 1<=day<=7 for day in value):raise ValueError()
    elif key=='weight':
     if type(value) not in (float,int):raise ValueError()
    elif key in ('increment','extra_minutes','estimate_minutes','minutes'):
     if value is not None and (type(value)is not int or value<=0):raise ValueError()
    elif key in ('parent_project_id','project_id','parent_goal_id','target'):
     if value is not None and (type(value)is not int or value<=0):raise ValueError()
    elif key in ('rejoin','remove_target','confirmed','immediate_response','counted','remove','create_next','move_due','limit_backlog','sync','option'):
     if type(value)is not bool:raise ValueError()
    elif not isinstance(value,str) or len(value)>10000 or any(ord(c)<32 and c not in '\n\r\t' for c in value):raise ValueError()
    elif isinstance(value,str):value.encode('utf8')
   result={}
   # Persist the mutation and its receipt in the same file replacement.
   with tm.lock, audit_context(platform='web'):
    if request_id:
     payload={key:value for key,value in data.items() if key!='csrf_token'}
     if choices:payload['day_decisions']=choices
     fingerprint=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
     previous=tm.data.get('workspace_receipts',{}).get(request_id)
     if previous:
      if previous['fingerprint']!=fingerprint:raise StaleTaskError()
      self.task_json({'saved':True,'id':previous['id']})
      return True
    now=(self.now or datetime.now(BEIJING)).astimezone(BEIJING)
    tm.settle_goals(now)
    if action in ('history-adjust','history-preview'):
     if data['day']>=now.date().isoformat():raise ValueError()
     if action=='history-preview':
      self.task_json(tm.history_impact(data['id'],data['day']))
      return True
    past=data.get('day') if action=='effort' else data.get('actual','')[:10] if action=='transition' else ''
    if past and past<now.date().isoformat():
     impact=tm.history_impact(data['id'],past)
     if backfill!=impact['version']:
      self.task_json(dict(error='backfill_required',day=past,version=impact['version'],
        titles=tm.backfill_scope(data['id'],past,action=='transition')),409)
      return True
    if action in ('goal-work','goal-create') and 'work' in data and data['work_version']!=work_version(tm):
     self.task_json({'error':'任务、项目或目标已有变化，请刷新后重新核对。'},409)
     return True
    if action in ('work-preview','work-apply'):
     change=dict(kind=data['kind'],ident=data['id'],mode=data['mode'],choice=data['option'])
     if action=='work-preview':
      self.task_json(tm.work_preview(**change))
      return True
    if action=='batch-preview':
     self.task_json(tm.batch_preview(now,**{k:data[k] for k in batch}))
     return True
    if action in ('schedule-preview','schedule-save'):
     if 'id' in data and data['rule_version']!=str(tm.get_maintenance_rule(data['id']).get('revision',0)):
      self.task_json({'error':'规则已更新，请保留输入，重新读取规则并核对。'},409)
      return True
     params={k:data[k] for k in schedule}
     if action=='schedule-preview':
      self.task_json(preview(tm,now,params,data.get('id')))
      return True
    if action in ('tag-save','tag-retire') and 'id' in data:
     tag=next((t for t in tm.list_tags() if t['id']==data['id'] and t['active']),None)
     if not tag or data['tag_version']!=str(tag.get('revision',0)):
      self.task_json({'error':'标签已更改，请保留输入并重新读取。'},409)
      return True
     if action=='tag-retire' and data['target'] is not None:
      target=next((t for t in tm.list_tags() if t['id']==data['target'] and t['active']),None)
      if not target or data['target_version']!=str(target.get('revision',0)):
       self.task_json({'error':'合并目标已变化，请刷新后重新确认。'},409)
       return True
    if 'version' in data:
     task=tm.get_task(data['id'])
     if bool(task.get('deleted_at'))!=(action=='restore'):raise KeyError(task['id'])
     if data['version']!=tm.daily_plan_task_version(task['id']):raise StaleTaskError()
    if action in ('status','transition'):
     completion_day=completed_at(now,data.get('actual','')).date()
     rule=tm.get_maintenance_rule(task['maintenance_rule_id']) if task.get('maintenance_rule_id') else None
     if rule and rule['frequency']=='completion_based' and data['status']=='done' and task['status']!='done':
      if not data['confirmed']:
       self.task_json({'confirmation':{'title':task['title'],'interval_days':rule['interval_days'],'completion_date':completion_day.isoformat(),'next_due_date':(completion_day+timedelta(days=rule['interval_days'])).isoformat()}});return True
      if data.get('completion_date')!=completion_day.isoformat():
       self.task_json({'error':'stale_confirmation'},409);return True
    with approval(reopen,now),tm.business_transaction():
     before=tm.day_targets(now.date().isoformat())
     if action in ('goal-action','goal-edit','goal-carry') and data['work_version']!=work_version(tm):raise StaleTaskError()
     if action=='preferences':
      from .preferences import settings,apply
      if settings(tm)['version']!=data['settings_version']:raise StaleTaskError()
      apply(tm,data['area'],data['values'],data['settings_version'],data['option'])
     elif action=='change-undo':
      try:tm.undo_change(data['event_id'],data['change_version'],now)
      except ValueError as exc:raise StaleTaskError('Undo conflict') from exc
     elif action=='history-adjust':
      result=tm.correct_history(data['id'],data['day'],data['ids'],data['option'],data['reason'],data['impact_version'])
     elif action=='occurrence-detach':
      result=tm.detach_occurrence(data['id'],now,data['choice'],data['due'])
     elif action=='occurrence-retry':
      if str(tm.get_maintenance_rule(data['id']).get('revision',0))!=data['rule_version']:raise StaleTaskError()
      result=tm.retry_occurrence(data['id'],data['day'],now)
     elif action=='goal-action':
      result=tm.goal_action(data['id'],data['operation'],now)
     elif action in ('goal-edit','goal-carry'):
      method=tm.edit_goal if action=='goal-edit' else tm.carry_goal
      result=method(data['id'],**{k:data[k] for k in schemas[action] if k not in ('id','work_version')})
     elif action=='rule-action':
      if str(tm.get_maintenance_rule(data['id']).get('revision',0))!=data['rule_version']:raise StaleTaskError()
      result=tm.rule_action(data['id'],data['operation'],now,data['day'],data['effect'],data['option'],data['clock'])
     elif action=='replan':
      if data['id'] not in tm.yesterday_tasks(now):raise ValueError()
      result=tm.set_task_planned_date(data['id'],now.date().isoformat())
     elif action=='day-action':
      result=tm.day_action(data['id'],now,data['operation'],data['choice'])
     elif action in ('project-create','project-edit'):
      if data['tree_version']!=tm.project_tree_version():raise StaleTaskError()
      params={k:data[k] for k in project_fields}
      result=(tm.create_project(**params) if action=='project-create'
              else tm.edit_project(data['id'],data['tree_version'],**params))
     elif action=='filter-save':result=tm.save_filter(data['name'],data['query'])
     elif action=='filter-manage':result=tm.change_filter(data['id'],data['operation'],data['name'])
     elif action=='tag-save':result=tm.save_tag(data['name'],data['color'],data['order'],data.get('id'))
     elif action=='tag-retire':result=tm.retire_tag(data['id'],data['target'])
     elif action=='project-link':
      if data['tree_version']!=tm.project_tree_version():raise StaleTaskError()
      result=tm.link_project_task(data['id'],data['task_id'],data['counted'],data['link_weight'],data['remove'])
     elif action=='schedule-save':
      result=tm.save_schedule(now,params,data.get('id'))
     elif action=='goal-create':
      result=tm.create_goal(registered=now.date().isoformat(),**{k:data[k] for k in schemas[action] if k not in ('work','work_version')})
      if 'work' in data:tm.compose_goal(result['id'],data['work'],now)
     elif action=='goal-work':result=tm.compose_goal(data['id'],data['work'],now)
     elif action in ('goal-parent','goal-actual'):
      if data['revision']!=str(tm.data.get('goal_edit_revision',0)):
       self.task_json({'error':'目标已更新，请重新读取后核对上级。'},409)
       return True
      if action=='goal-parent':result=tm.link_goal_parent(data['id'],data['parent_goal_id'])
      else:
       if not tm.get_goal(data['id']).get('indicator'):raise ValueError()
       result=tm.save_goal_progress(data['id'],data['actual_value'],updated_at=now.isoformat())
     elif action=='task-create':
      result=tm.create_task(created_at=now.isoformat(),**{k:data[k] for k in schemas[action] if not k.startswith('day_')})
      if 'day_choice' in data:
       tm.day_action(result['id'],now,data['day_operation'],data['day_choice'])
     elif action=='idea':result=tm.create_idea(data['text'],now.isoformat())
     elif action=='idea-change':
      if str(tm.get_idea(data['id']).get('revision',0))!=data['revision']:raise StaleTaskError()
      result=tm.change_idea(data['id'],data['operation'],now,data['text'],data['target'])
     elif action=='idea-task':result=tm.create_task_from_idea(data['id'],now.isoformat())
     elif action=='idea-project':result=tm.project_from_idea(data['id'],data['title'],data['purpose'],data['expected_outcome'])
     elif action=='project-task':result=tm.create_project_task(data['id'],data['title'],now.isoformat())
     elif action=='project-state':result=tm.set_project_state(data['id'],data['status'])
     elif action=='project-complete':result=tm.complete_project(data['id'],data['confirmed'],now.isoformat())
     elif action=='project-reopen':result=tm.reopen_project(data['id'])
     elif action in ('transition','status'):
      if data.get('remove_target'):
       if data['status'] not in ('paused','cancelled'):raise ValueError()
       tm.day_action(data['id'],now,'remove','keep')
      result=tm.transition(data['id'],data['status'],now,**{k:data[k] for k in schemas[action][3:] if k!='remove_target'})
     elif action=='work-apply':
      if not data['confirmed']:raise ValueError()
      result=tm.apply_work(now,**change,version=data['work_version'])
     elif action=='goal-scope':
      if data['work_version']!=work_version(tm):raise StaleTaskError()
      result=tm.set_goal_scope(data['id'],data['mode'],data['ids'],data['projects'],data['increment'])
     elif action=='batch-apply':
      result=tm.apply_batch(now,**{k:data[k] for k in schemas[action]})
     elif action=='effort':
      result=tm.log_effort(data['id'],data['day'],data['minutes'],data['note'],now)
     elif action=='postpone':
      result=tm.postpone(data['id'],now,data['choice'],data['custom'],data['move_due'])
     elif action=='priority-inputs':result=tm.save_task_priority_inputs(data['id'],data['value_basis'],data['immediate_response'])
     elif action=='priority-override':result=tm.save_task_priority_override(data['id'],data['priority_override'])
     elif action=='next-action':result=tm.save_task_next_action(data['id'],data['next_action'])
     elif action=='delete':result=tm.delete_task(data['id'],now.isoformat())
     elif action=='restore':result=tm.restore_task(data['id'])
     elif action=='urgency':tm.set_urgency_threshold(data['hours'])
     elif action=='monthly-rule':result=tm.create_maintenance_rule(data['title'],data['day_of_month'],data['lead_days'])
     elif action=='completion-rule':result=tm.create_completion_maintenance_rule(data['title'],data['first_due_date'],data['interval_days'],data['lead_days'])
     elif action=='rule-edit':result=tm.update_maintenance_rule(data['id'],**{k:data[k] for k in ('title','day_of_month','lead_days','first_due_date','interval_days')})
     elif action=='rule-pause':result=tm.pause_completion_maintenance_rule(data['id'])
     elif action=='rule-next':result=tm.set_completion_maintenance_next_due_date(data['id'],data['next_due_date'],now)
     if action in ('goal-work','goal-create','goal-carry','goal-edit','goal-scope','batch-apply','task-create'):
      tm.sync_day_targets(before,now,choices)
     if request_id:
      tm.data.setdefault('workspace_receipts',{})[request_id]={'fingerprint':fingerprint,'id':result.get('id')}
   self.task_json({'saved':True,'id':result.get('id')})
  except DayConfirmation as exc:self.task_json({'error':'day_confirmation','items':exc.items},409)
  except BatchChanged:self.task_json({'error':'记录已变化，本批未保存，请重新预览。'},409)
  except ReopenRequired as exc:self.task_json(exc.response(),409)
  except StaleTaskError:self.task_json({'error':'后续记录已变化，无法直接撤回。请核对影响范围。' if action=='change-undo' else '项目层级已变化，请刷新资料并重新核对。' if action in ('project-edit','project-create','project-link') else 'stale_version'},409)
  except KeyError:self.task_json({'error':'not_found'},404)
  except (ValueError,TypeError,UnicodeError,OverflowError,RecursionError) as exc:self.task_json({'error':'预览后记录已变化，请重新预览。' if str(exc) in ('Review impact','Stale schedule','Check correction') else '维护任务须先解除本次执行关联。' if str(exc)=='Detach first' else '请先提前生成任务，或调晚计划执行日。' if str(exc)=='Plan too early' else '仍有未完成的事项，请先处理任务和子项目。' if str(exc)=='Unfinished project work' else '登记日不在所选周期内，请改用期初记录或手动补录。' if str(exc)=='Registration outside period' else '找不到唯一的上期末记录，请补录期初值或从登记日起算。' if str(exc)=='No verified starting point' else '请重选未来的到期时间。' if str(exc)=='Reselect future due date' else '输入无效，请检查必填内容、日期与数值。'},400)
  return True
