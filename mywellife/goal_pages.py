"""Explicit goal and summary browser contracts; model requests remain in ai.py."""
from .project_state import approval,ReopenRequired
from .proposals import ChangedProposal
from .day_review import statistics
from .day_targets import DayConfirmation
from datetime import datetime, date
from urllib.parse import parse_qs, urlsplit
import hashlib, json, re
from .goal_work import work_version
from .task_api import BEIJING
from .goal_periods import goal_view
from .indicators import measure
from .audit import audit_context
from .ai import advice, AIModelError, generate_goal_draft, generate_summary_draft

GOAL_FIELDS=('id','period_type','period','title','completion_criterion','kind','target_value','actual_value','achieved','monthly_goal_id','task_ids')
DRAFT_FIELDS=('period_type','period','title','completion_criterion','kind','target_value','model_name','status','goal_id')

def summary_version(tm,day):
    saved=[tm.get_summary(day),tm.get_summary_state(day),tm.data.get('summary_versions',{}).get(day,[])]
    return hashlib.sha256(json.dumps(saved,sort_keys=True).encode()).hexdigest()


def draft_view(draft):
    if not draft: return None
    result={k:draft.get(k) for k in DRAFT_FIELDS}
    result.update(mode=draft.get('mode','goal'),effects=draft.get('effects',[]))
    result['proposed_tasks']=[{k:t.get(k,'') for k in ('title','planned_date','due_at')} for t in draft.get('proposed_tasks',[])]
    result['task_changes']=[{k:t[k] for k in ('task_id','status','planned_date','due_at') if k in t} for t in draft.get('task_changes',[])]
    result['version']=hashlib.sha256(json.dumps(draft,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return result

class GoalPagesMixin:
    def goal_now(self):return (self.now or datetime.now(BEIJING)).astimezone(BEIJING)

    def handle_goal_pages_get(self,path,include_body):
        if path not in (self.base_path+'api/goals',self.base_path+'api/summary'):return False
        if not self.is_signed_in():
            self.send_json({'error':'unauthenticated'},401,include_body=include_body);return True
        tm=self.task_management
        try:
            with tm.lock:
                models=[{'id':m['id'],'name':m['name']} for m in tm.list_ai_models()]
                if path.endswith('/goals'):
                    today=self.goal_now().date().isoformat()
                    result={'goal_defaults':tm.data.get('preferences',{}).get('goal'),'ideas':[{'id':i['id'],'text':i['text']} for i in tm.list_ideas()],'work_version':work_version(tm),'projects':[{k:p.get(k) for k in ('id','title','parent_project_id')} for p in tm.list_projects()],'revision':str(tm.data.get('goal_edit_revision',0)),'periods':tm.get_goal_period_context(self.goal_now()),'models':models,
                        'removed_goals':[g['id'] for g in tm.data['goals'] if g.get('deleted_at')],
                        'goals':[{**{k:g[k] for k in GOAL_FIELDS},'project_ids':g.get('project_ids',[]),**tm.goal_projection(g,today)} for g in tm.list_goals()],
                        'tasks':[{k:t.get(k) for k in ('id','title','status','project_id')} for t in tm.list_tasks()], 'draft':draft_view(tm.get_goal_draft())}
                else:
                    query=parse_qs(urlsplit(self.path).query,max_num_fields=2)
                    selected=query.get('date',[self.goal_now().date().isoformat()])[0]
                    if date.fromisoformat(selected).isoformat()!=selected:raise ValueError()
                    state=tm.get_summary_state(selected)
                    minutes=sum(row['minutes'] for t in tm.data['tasks'] for row in t.get('effort',[]) if row['day']==selected)
                    result={'version':summary_version(tm,selected),'statistics':statistics(tm,selected,self.goal_now().date().isoformat(),self.goal_now()),
                            'versions':tm.data.get('summary_versions',{}).get(selected,[]),
                            'workload':tm.workload(selected,self.goal_now().date().isoformat()),'effort_minutes':minutes or None,'date':selected,'content':tm.get_summary(selected),'state':{k:state[k] for k in ('status','source','model_name') if k in state},
                            'generation_time':tm.get_daily_summary_generation_time(),'before_generation':tm.is_before_daily_summary_generation(selected,self.goal_now()),'models':models}
            result['audit_events'] = [e for e in tm.list_audit_events() if e['module'] == ('goals' if path.endswith('/goals') else 'summaries')]
            self.send_json(result,include_body=include_body)
        except (ValueError,TypeError):self.send_json({'error':'日期无效，请使用 YYYY-MM-DD。'},400,include_body=include_body)
        return True

    def handle_goal_pages_post(self,path):
        with audit_context(platform='web'):
            return self._handle_goal_pages_post(path)

    def _handle_goal_pages_post(self,path):
        prefix=self.base_path+'api/'
        actions={'work/advice','goals/create','goals/progress','goals/link','goals/draft','goals/confirm','goals/cancel','summary/save','summary/draft','summary/settings','summary/cancel','goals/undo','goals/monthly-link'}
        if not path.startswith(prefix) or path[len(prefix):] not in actions:return False
        if not self.is_signed_in():self.send_json({'error':'unauthenticated'},401);return True
        action=path[len(prefix):];tm=self.task_management
        try:
            data=self.read_json(size_status=413,size_error='request_size',content_error='请求必须使用 JSON。',invalid_error='保存失败，请检查周期、必填内容、数值及字数（总结最多 2000 字，请精简后保存）。')
            if data is None:return True
            if not self.require_api_csrf(data):return True
            request_id=data.pop('request_id','') if action in ('summary/save','goals/confirm') else ''
            if not isinstance(request_id,str) or request_id and not re.fullmatch('[a-f0-9]{32}',request_id):raise ValueError()
            if action=='work/advice':
                if set(data)!={'scope','id','model_id','csrf_token'} or not isinstance(data['model_id'],str):raise ValueError()
                result=advice(tm,data['scope'],data['id'],data['model_id'],self.goal_now())
                self.send_json(result);return True
            base_version=data.pop('summary_version',None) if action in ('summary/save','summary/draft') else None
            mode,source='goal',0
            if action=='goals/draft':
                mode=data.pop('mode','goal')
                source=data.pop('source',0)
                if type(source)is not int or source<0:raise ValueError()
            reopen=data.pop('reopen_version','') if action=='goals/confirm' else ''
            choices=data.pop('day_decisions',None)
            fields={
                'goals/create':('period_type','period','title','completion_criterion','kind','target_value','monthly_goal_id'),
                'goals/progress':('id','actual_value','achieved'),'goals/link':('id','task_id'),
                'goals/draft':('period_type','period','guidance','include_notes','notes','include_attachments','attachment_text','model_id'),
                'goals/confirm':('version',),'goals/cancel':('version',),
                'summary/save':('date','content'),'summary/draft':('date','model_id'),'summary/settings':('generation_time',),'summary/cancel':('date',),'goals/undo':('event_id',),'goals/monthly-link':('id','monthly_goal_id')}[action]
            if set(data)!=set(fields)|{'csrf_token'}:raise ValueError()
            for key in fields:
                value=data[key]
                if key in ('id','task_id'):
                    if type(value) is not int or value<1:raise ValueError()
                elif key in ('achieved','include_notes','include_attachments'):
                    if type(value) is not bool:raise ValueError()
                elif not isinstance(value,str) or len(value)>10000:raise ValueError()
                if isinstance(value,str):value.encode('utf-8')
            if 'date' in data and date.fromisoformat(data['date']).isoformat()!=data['date']:raise ValueError()
            tm.settle_goals(self.goal_now())
            if action=='goals/draft':
                # Existing service constructs the minimal model payload and validates proposals.
                generate_goal_draft(tm,data['period_type'],data['period'],data['guidance'],data['include_notes'],data['notes'],data['include_attachments'],data['attachment_text'],data['model_id'],mode,source)
                self.send_json({'draft':draft_view(tm.get_goal_draft())});return True
            if action=='summary/draft':
                if not data['model_id']:raise AIModelError()
                with tm.lock:
                    selected_version=summary_version(tm,data['date'])
                    if base_version is not None and selected_version!=base_version:
                        self.send_json({'error':'原稿已更新，请先核对最新版本。'},409);return True
                content,model=generate_summary_draft(tm,data['date'],data['model_id'])
                tm.record_summary_draft(data['date'])
                self.send_json({'content':content,'model_name':model,'version':selected_version});return True
            with tm.lock, approval(reopen,self.goal_now()), tm.business_transaction():
                if request_id:
                    fingerprint=hashlib.sha256(json.dumps([action,{k:data[k] for k in fields}],sort_keys=True).encode()).hexdigest()
                    receipts=tm.data.setdefault('workspace_receipts',{})
                    if request_id in receipts:
                        if receipts[request_id]['fingerprint']!=fingerprint:raise ValueError()
                        self.send_json({'saved':True,'id':receipts[request_id]['id']});return True
                if action=='summary/save' and (base_version is not None or tm.has_summary(data['date'])) and base_version!=summary_version(tm,data['date']):
                    self.send_json({'error':'原稿已更新，本次未保存。请核对最新版本。'},409);return True
                if action=='goals/create':result={'goal_id':tm.create_goal(**{k:data[k] for k in fields})['id']}
                elif action=='goals/progress':tm.save_goal_progress(data['id'],data['actual_value'],data['achieved'],self.goal_now().isoformat());result={'saved':True}
                elif action=='goals/link':
                    with tm.business_transaction():
                        before=tm.day_targets(self.goal_now().date().isoformat())
                        tm.add_task_to_goal(data['id'],data['task_id'])
                        tm.sync_day_targets(before,self.goal_now(),choices)
                        result={'saved':True}
                elif action in ('goals/confirm','goals/cancel'):
                    draft=draft_view(tm.get_goal_draft())
                    if not draft or draft['status']!='draft' or data['version']!=draft['version']:
                        self.send_json({'error':'草稿已变更或已处理，请刷新后重试。'},409);return True
                    if action=='goals/cancel':tm.save_goal_draft(None);result={'cancelled':True}
                    else:result={'goal_id':tm.confirm_goal_draft(self.goal_now().isoformat(),choices=choices)['id']}
                elif action=='goals/undo':
                    try:tm.undo_goal_edit(data['event_id'])
                    except ValueError:
                        self.send_json({'error':'后续业务记录已变更，请查看受影响记录并确认更正方式。'},409);return True
                    result={'saved':True}
                elif action=='goals/monthly-link':tm.link_monthly_goal(data['id'],int(data['monthly_goal_id']) if data['monthly_goal_id'] else None);result={'saved':True}
                elif action=='summary/cancel':tm.record_summary_draft(data['date'],'cancel_draft');result={'cancelled':True}
                elif action=='summary/save':tm.save_summary(data['date'],data['content']);result={'saved':True}
                else:tm.save_daily_summary_generation_time(data['generation_time']);result={'saved':True}
                if request_id:
                    result['id']=result.get('goal_id')
                    receipts[request_id]=dict(fingerprint=fingerprint,id=result['id'])
            self.send_json(result)
        except ReopenRequired as exc:self.send_json(exc.response(),409)
        except ChangedProposal:self.send_json({'error':'关联记录已更新，整组未执行。请重新生成并核对差异。'},409)
        except DayConfirmation as exc:self.send_json({'error':'day_confirmation','items':exc.items},409)
        except AIModelError:self.send_json({'error':'模型暂不可用或返回内容无效，输入已保留，请重试或手工填写。'},502)
        except KeyError:self.send_json({'error':'目标、任务或模型不存在，请刷新。'},404)
        except (ValueError,TypeError,UnicodeError,OverflowError,RecursionError):self.send_json({'error':'保存失败，请检查周期、必填内容、数值及字数（总结最多 2000 字，请精简后保存）。'},400)
        return True
