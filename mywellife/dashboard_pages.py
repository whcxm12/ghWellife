"""Dashboard, model configuration and structured module page HTTP contracts."""
import re
from .day_review import queues
from .model_audit import ModelUndoConflict
from datetime import datetime
from urllib.parse import parse_qs, urlsplit
from .task_api import BEIJING
from .ai import AIModelError
from .audit import audit_context

def public_endpoint(value):
    # Old configurations may contain URL credentials. Those never enter a DTO.
    try:
        parsed=urlsplit(value)
        return parsed._replace(netloc=parsed.netloc.rsplit('@',1)[-1],query='',fragment='').geturl()
    except ValueError:
        return ''

def relative_path(value):
    if not isinstance(value,str) or value.startswith(('/', '\\')) or any(c in value for c in (':','\\','%')) or '..' in value.split('/'):
        raise ValueError('Invalid module path')
    return value

def sections_view(sections,frontend=True):
    return [{'title':str(s['title']), 'summary':str(s.get('summary','')),
             'progress':s.get('progress') if isinstance(s.get('progress'),(int,float)) and 0<=s['progress']<=1 else None,
             'items':[{**{k:str(i.get(k,'')) for k in ('title','status','emphasis','link_label')},
                       'detail_path':relative_path(i.get('detail_path','')), 'frontend':frontend} for i in s.get('items',[])]} for s in sections]


def dashboard_sections(modules, task_management, now):
    sections=[]
    for module in modules:
        provider=getattr(module,'get_dashboard_sections',None)
        if provider:
            sections.extend(sections_view(provider(now), module is task_management or callable(getattr(module,'get_frontend_page',None))))
    return sections

def web_dashboard(modules, tm, stock, now):
    """Include only current goal and portfolio fields needed by the signed-in workbench."""
    with tm.lock:
        task_sections = sections_view(tm.get_dashboard_sections(now))
        groups = queues(tm,now)
        periods = tm.get_goal_period_context(now)
        goals = [
            {**{key: g[key] for key in ('id', 'title', 'period_type', 'kind', 'target_value', 'actual_value')},
             'progress': tm.get_dashboard_goal_status(g,periods['current_day'])}
            for g in tm.list_goals() if g['period_type'] in ('day','week','month') and not g.get('cancelled_at') and g['period'] == periods['current_' + g['period_type']]
        ]
    state = stock.ledger.snapshot(view='workspace')
    stock_sections = sections_view(stock.dashboard_from_snapshot(state))
    others = dashboard_sections([m for m in modules if m is not tm and m is not stock], tm, now)
    portfolio = {key: state[key] for key in (
        'cash', 'market_value', 'repo_occupied', 'total_assets', 'known_market_value', 'valuation_date'
    )}
    portfolio['count'] = len(state['holdings'])
    return {'sections': task_sections + stock_sections + others, 'modules': others,
            'queues':groups,'goals': goals, 'portfolio': portfolio}


def module_page_view(page):
    # A module explicitly constructs public text, links and select actions. No HTML/config spread.
    return {'title':str(page['title']), 'sections':sections_view(page.get('sections',[])),
            'actions':[{'key':str(a['key']), 'label':str(a['label']), 'description':str(a.get('description','')),
                        'model_selection':bool(a.get('model_selection',False))} for a in page.get('actions',[])]}

class DashboardPagesMixin:
    def dashboard_now(self):return (self.now or datetime.now(BEIJING)).astimezone(BEIJING)

    def find_module_page(self,relative):
        relative_path(relative)
        for module in self.business_modules:
            provider=getattr(module,'get_frontend_page',None)
            if provider:
                page=provider(relative,self.dashboard_now())
                if page is not None:return module,page
        raise KeyError(relative)

    def handle_dashboard_pages_get(self,path,include_body):
        action=path.removeprefix(self.base_path+'api/')
        if path!=self.base_path+'api/'+action or action not in ('dashboard','models','module'):return False
        if not self.is_signed_in():self.send_json({'error':'unauthenticated'},401,include_body=include_body);return True
        try:
            tm=self.task_management
            if action=='dashboard':
                with audit_context(platform='web'):
                    result=web_dashboard(self.business_modules,tm,self.stock_module,self.dashboard_now())
            elif action=='models':
                with tm.lock:
                    result={'models':tm.list_public_ai_models(),'revision':str(tm.data.get('model_edit_revision',0)),
                            'audit_events':[e for e in tm.list_audit_events() if e['module']=='models']}
            else:
                query=parse_qs(urlsplit(self.path).query,max_num_fields=1)
                _,page=self.find_module_page(query.get('path',[''])[0])
                result=module_page_view(page)
                result['models']=[{'id':m['id'],'name':m['name']} for m in tm.list_ai_models()]
            self.send_json(result,include_body=include_body)
        except KeyError:self.send_json({'error':'页面或模块不存在。'},404,include_body=include_body)
        except (ValueError,TypeError):self.send_json({'error':'页面参数无效。'},400,include_body=include_body)
        return True

    def model_receipt(self,request_id,action,revision):
        tm=self.task_management
        if request_id and request_id in tm.data.get('workspace_receipts',{}):
            if tm.data['workspace_receipts'][request_id]['fingerprint']!=action:raise ValueError()
            return True
        if revision is not None and revision!=str(tm.data.get('model_edit_revision',0)):
            raise ModelUndoConflict()
        if request_id:
            tm.data.setdefault('workspace_receipts',{})[request_id]=dict(id=None,fingerprint=action)
        return False

    def handle_dashboard_pages_post(self,path):
        action=path.removeprefix(self.base_path+'api/')
        if path!=self.base_path+'api/'+action or action not in ('models/save','models/undo','module/action'):return False
        if not self.is_signed_in():self.send_json({'error':'unauthenticated'},401);return True
        try:
            data=self.read_json(size_status=413,size_error='request_size',content_error='请求必须使用 JSON。',invalid_error='保存失败，请检查名称、地址、模型、密钥及正整数顺序。')
            if data is None:return True
            if not self.require_api_csrf(data):return True
            if action.startswith('models/'):
                request_id=data.pop('request_id','')
                revision=data.pop('revision',None)
                if not isinstance(request_id,str) or request_id and not re.fullmatch('[a-f0-9]{32}',request_id):raise ValueError()
            if action=='models/undo':
                if set(data)!={'event_id','csrf_token'} or not isinstance(data['event_id'],str):raise ValueError()
                with audit_context(platform='web'),self.task_management.business_transaction():
                    if not self.model_receipt(request_id,action,revision):
                        self.task_management.undo_ai_model_edit(data['event_id'])
            elif action=='models/save':
                fields={'id','name','base_url','api_key','model','sort_order','auto_summary_allowed','csrf_token'}
                if set(data)!=fields or type(data['auto_summary_allowed']) is not bool:raise ValueError()
                if data['id'] is not None and (type(data['id']) is not int or data['id']<1):raise ValueError()
                for field in ('name','base_url','api_key','model','sort_order'):
                    if not isinstance(data[field],str) or len(data[field])>4096:raise ValueError()
                if not data['sort_order'].isascii() or not data['sort_order'].isdigit() or int(data['sort_order'])<1:raise ValueError()
                # Endpoint credentials belong solely in the secret field.
                endpoint=urlsplit(data['base_url'])
                if endpoint.username or endpoint.password or endpoint.query or endpoint.fragment:raise ValueError()
                values={k:data[k] for k in ('name','base_url','api_key','model','auto_summary_allowed')}
                with audit_context(platform='web'),self.task_management.business_transaction():
                    if not self.model_receipt(request_id,action,revision):
                        if data['id'] is None:self.task_management.save_ai_model(**values)
                        else:self.task_management.update_ai_model(data['id'],**values,sort_order=data['sort_order'])
            else:
                if set(data)!={'path','action','model_id','csrf_token'} or any(not isinstance(data[k],str) or len(data[k])>1024 for k in ('path','action','model_id')):raise ValueError()
                module,page=self.find_module_page(data['path'])
                if data['action'] not in [a['key'] for a in page.get('actions',[])]:raise ValueError()
                with audit_context(platform='web'):
                    module.handle_frontend_action(data['path'],data['action'],data['model_id'],self.invoke_module_ai,self.dashboard_now().isoformat())
            self.send_json({'saved':True})
        except ModelUndoConflict:self.send_json({'error':'内容已更新，请核对差异后重新编辑。' if action=='models/save' else '后续模型配置已变更，无法退回。请刷新后检查最新配置。'},409)
        except AIModelError:self.send_json({'error':'模型暂不可用，配置与输入已保留，请重试。'},502)
        except KeyError:self.send_json({'error':'模型或模块不存在，请刷新。'},404)
        except (ValueError,TypeError,UnicodeError,OverflowError,RecursionError):self.send_json({'error':'保存失败，请检查名称、地址、模型、密钥及正整数顺序。'},400)
        return True
