"""Explicit task/project/maintenance page adapter over existing business services."""
from datetime import datetime,timedelta
import hashlib
import json
import re
from urllib.parse import parse_qs, urlsplit
from .audit import audit_context
from .task_api import BEIJING
from .task_management import QUADRANT_LABELS,StaleTaskError

class TaskPagesHandlerMixin:
 def handle_task_pages_get(self,path,include_body):
  receipt = path == self.base_path+'api/workspace/receipt'
  if not receipt and path!=self.base_path+'api/workspace':return False
  if not self.is_signed_in():self.task_json({'error':'unauthenticated'},401,include_body);return True
  tm=self.task_management;now=(self.now or datetime.now(BEIJING)).astimezone(BEIJING)
  with tm.lock, audit_context(platform='web'):
   if receipt:
    query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
    keys = query.get('request_id', [])
    if len(query)!=1 or len(keys)!=1 or not re.fullmatch('[a-f0-9]{32}',keys[0]):
     self.task_json({'error':'invalid_fields'},400,include_body)
    else:
     self.task_json({'saved':keys[0] in tm.data.get('workspace_receipts',{})},include_body=include_body)
    return True
   tm.get_daily_plan(now.date().isoformat(),now=now)
   tasks=list(tm.list_tasks());deleted=list(tm.list_deleted_tasks())
   project_fields=('id','title','purpose','expected_outcome','source_idea_id','status')
   rule_fields=('id','title','frequency','day_of_month','lead_days','first_due_date','interval_days','next_due_date','paused')
   result={'date':now.date().isoformat(),'ideas':[{'id':i['id'],'text':i['text']} for i in tm.list_ideas()],
    'tasks':[self.task_projection(t,now) for t in tasks],
    'deleted':[dict(self.task_projection(t,now),deleted_at=t.get('deleted_at','')) for t in deleted],
    'projects':[dict({k:p.get(k,'') for k in project_fields},completed_count=tm.get_project_task_counts(p['id'])[0],task_count=tm.get_project_task_counts(p['id'])[1]) for p in tm.list_projects()],
    'rules':[{k:r.get(k,'') for k in rule_fields} for r in tm.list_maintenance_rules()],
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
   fields=set(schemas.get(action,()))|{'action','csrf_token'}
   if action=='status' and 'completion_date' in data:fields.add('completion_date')
   if action not in schemas or set(data)!=fields:raise ValueError()
   if 'completion_date' in data and (not isinstance(data['completion_date'],str) or len(data['completion_date'])!=10):raise ValueError()
   for key in schemas[action]:
    value=data[key]
    if key=='id':
     if type(value)is not int or value<=0:raise ValueError()
    elif key in ('confirmed','immediate_response'):
     if type(value)is not bool:raise ValueError()
    elif not isinstance(value,str) or len(value)>10000 or any(ord(c)<32 and c not in '\n\r\t' for c in value):raise ValueError()
    elif isinstance(value,str):value.encode('utf8')
   result={}
   # Persist the mutation and its receipt in the same file replacement.
   with tm.lock, audit_context(platform='web'):
    if request_id:
     payload={key:value for key,value in data.items() if key!='csrf_token'}
     fingerprint=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
     previous=tm.data.get('workspace_receipts',{}).get(request_id)
     if previous:
      if previous['fingerprint']!=fingerprint:raise StaleTaskError()
      self.task_json({'saved':True,'id':previous['id']})
      return True
    now=(self.now or datetime.now(BEIJING)).astimezone(BEIJING)
    if 'version' in data:
     task=tm.get_task(data['id'])
     if bool(task.get('deleted_at'))!=(action=='restore'):raise KeyError(task['id'])
     if data['version']!=tm.daily_plan_task_version(task['id']):raise StaleTaskError()
    if action=='status':
     rule=tm.get_maintenance_rule(task['maintenance_rule_id']) if task.get('maintenance_rule_id') else None
     if rule and rule['frequency']=='completion_based' and data['status']=='done' and task['status']!='done':
      if not data['confirmed']:
       self.task_json({'confirmation':{'title':task['title'],'interval_days':rule['interval_days'],'completion_date':now.date().isoformat(),'next_due_date':(now.date()+timedelta(days=rule['interval_days'])).isoformat()}});return True
      if data.get('completion_date')!=now.date().isoformat():
       self.task_json({'error':'stale_confirmation'},409);return True
    with tm.business_transaction():
     if action=='idea':result=tm.create_idea(data['text'])
     elif action=='idea-task':result=tm.create_task_from_idea(data['id'],now.isoformat())
     elif action=='idea-project':result=tm.create_project_from_idea(data['id'],data['title'],data['purpose'],data['expected_outcome'])
     elif action=='project-task':result=tm.create_project_task(data['id'],data['title'],now.isoformat())
     elif action=='project-complete':result=tm.complete_project(data['id'],data['confirmed'],now.isoformat())
     elif action=='project-reopen':result=tm.reopen_project(data['id'])
     elif action=='status':result=tm.set_task_status(data['id'],data['status'],now.isoformat())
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
     elif action=='rule-next':result=tm.set_completion_maintenance_next_due_date(data['id'],data['next_due_date'])
     if request_id:
      tm.data.setdefault('workspace_receipts',{})[request_id]={'fingerprint':fingerprint,'id':result.get('id')}
   self.task_json({'saved':True,'id':result.get('id')})
  except StaleTaskError:self.task_json({'error':'stale_version'},409)
  except KeyError:self.task_json({'error':'not_found'},404)
  except (ValueError,TypeError,UnicodeError,OverflowError,RecursionError):self.task_json({'error':'输入无效，请检查必填内容、日期与数值。'},400)
  return True
