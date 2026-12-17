"""Explicit query plans over live public business APIs; bounded private artifacts.

Natural-language interpretation belongs to the trusted OpenClaw skill. This
service accepts only this schema, never SQL, storage keys, paths or method names.
"""
from calendar import monthrange
from contextlib import closing, ExitStack
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, localcontext
import hashlib
import json
import re
import secrets
import sqlite3
from .xlsx import workbook, MAX_BYTES
from .stock_export import FIELDS, BAR_FIELDS, PROFIT_FIELDS
from .goal_pages import GOAL_FIELDS

BEIJING = timezone(timedelta(hours=8))
FIELDS_BY_OBJECT = {
    'tasks': ('id','title','description','status','project_id','created_at','completed_at','planned_date','due_at','next_action','maintenance_rule_id'),
    'ideas': ('id','text','created_at'),
    'projects': ('id','title','purpose','expected_outcome','status','completed_at','source_idea_id'),
    'maintenance': ('id','title','frequency','day_of_month','lead_days','first_due_date','interval_days','next_due_date','paused'),
    'plans': ('date','task_ids','big_rock_task_ids','required_task_ids','candidate_task_ids','manually_removed_task_ids','limit','over_limit'),
    'goals': GOAL_FIELDS,
    'summaries': ('date','content','status','source','model_name'),
    'models': ('id','name','model','sort_order','auto_summary_allowed','base_url','has_api_key'),
    # Legacy model responses are untrusted and may contain credentials. Never export them.
    'acceptance': ('id','status','model_id','model_name','recorded_at'),
    'stock.records': tuple(k for k,_ in FIELDS) + ('kind','recorded_at','holding_days'),
    'stock.bars': tuple(k for k,_ in BAR_FIELDS),
    'stock.profit': tuple(k for k,_ in PROFIT_FIELDS),
    'stock.cycles': ('key','cycle_id','label','realized','opening_unrealized','closing_unrealized','net_dividend','profit','explanation'),
}
DATE_FIELDS = {
    'tasks': ('created_at','completed_at','planned_date','due_at'), 'ideas': ('created_at',),
    'projects': ('completed_at',), 'maintenance': ('first_due_date','next_due_date'),
    'plans': ('date',), 'goals': (), 'summaries': ('date',), 'models': (),
    'acceptance': ('recorded_at',), 'stock.records': ('occurred_at',),
    'stock.bars': ('date',), 'stock.profit': ('period',), 'stock.cycles': ('period',),
}
SUM_FIELDS = {'stock.records': ('realized',), 'stock.profit': ('realized','opening_unrealized','closing_unrealized','net_dividend','profit'),
              'stock.cycles': ('realized','opening_unrealized','closing_unrealized','net_dividend','profit')}
NUMERIC_FIELDS = {'id','project_id','source_idea_id','maintenance_rule_id','model_id','sort_order','limit','cycle_id',
                  'day_of_month','lead_days','interval_days','quantity','price','fee','unit_cost','cost','net','amount',
                  'principal','interest','realized','remaining_quantity','remaining_cost','unrealized','holding_days',
                  'record_id','opening_unrealized','closing_unrealized','net_dividend','profit','open','high','low','close','volume'}


class QueryPlanError(ValueError):
    """Safe, fixed guidance for callers; never includes input values."""


def fail(message='请明确业务对象、公开字段及有效的查询范围。'):
    raise QueryPlanError(message)


def iso_day(value):
    if not isinstance(value,str): fail('起止日期必须为 YYYY-MM-DD。')
    try: parsed = date.fromisoformat(value)
    except ValueError: fail('起止日期必须为 YYYY-MM-DD。')
    if parsed.isoformat() != value or parsed.year < 2: fail('日期无效。')
    return value


class ExportCommands:
    def __init__(self, tasks, acceptance, stock, receipt_path, config):
        self.tasks, self.acceptance, self.stock = tasks, acceptance, stock
        self.path, self.config = receipt_path, config
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS export_artifacts (id TEXT PRIMARY KEY, binding TEXT NOT NULL, expires TEXT NOT NULL, sha256 TEXT NOT NULL, content BLOB NOT NULL, consumed INTEGER NOT NULL DEFAULT 0)')
            db.execute('CREATE TABLE IF NOT EXISTS export_events (id INTEGER PRIMARY KEY, source_reference TEXT NOT NULL, at TEXT NOT NULL, scope TEXT NOT NULL, row_counts TEXT NOT NULL, outcome TEXT NOT NULL, fingerprint TEXT)')
            db.execute('DELETE FROM export_artifacts WHERE expires<=?',(datetime.now(BEIJING).isoformat(),))

    def validate(self, action, payload):
        if action in ('exports.audit.query','exports.schema.query') and payload=={}: return
        if action not in ('exports.query','exports.generate') or not isinstance(payload,dict) or set(payload) != {'queries'}:
            fail('请提供 queries 查询计划；不能直接执行自然语言或 SQL。')
        queries = payload['queries']
        if not isinstance(queries,list) or not 1 <= len(queries) <= 8: fail('一份工作簿需要1至8个明确查询。')
        for q in queries:
            if not isinstance(q,dict) or set(q)-{'object','fields','date','filters','sort','group_by','aggregates','stock_filters'}: fail()
            obj = q.get('object')
            if not isinstance(obj,str) or obj not in FIELDS_BY_OBJECT: fail('业务对象无效，请选择公开业务对象。')
            fields = q.get('fields')
            if not isinstance(fields,list) or not fields or len(fields)>32 or any(not isinstance(f,str) or f not in FIELDS_BY_OBJECT[obj] for f in fields) or len(set(fields))!=len(fields):
                fail('字段无效，请从该对象的公开字段中选择，密钥和恢复数据不可查询。')
            d = q.get('date')
            if d is not None:
                if not isinstance(d,dict) or d.get('field') not in DATE_FIELDS[obj]: fail('请指定该对象明确的日期字段。完成任务请使用 completed_at。')
                if set(d)=={'field','relative'}:
                    if d['relative'] not in ('today','this_week','this_month','this_year'): fail('相对日期无效。')
                elif set(d)=={'field','start','end'}:
                    if iso_day(d['start'])>iso_day(d['end']): fail('开始日期不能晚于结束日期。')
                else: fail('请填写相对日期或完整起止日期。')
            if obj in ('plans','stock.profit','stock.cycles') and d is None: fail('该对象需要明确的日期范围。')
            filters = q.get('filters',[])
            if not isinstance(filters,list) or len(filters)>10: fail('筛选条件超限。')
            for f in filters:
                if not isinstance(f,dict) or set(f)!={'field','op','value'} or f['field'] not in FIELDS_BY_OBJECT[obj] or f['op'] not in ('eq','contains','in'): fail('筛选字段或运算无效。')
                values = f['value'] if f['op']=='in' else [f['value']]
                if not isinstance(values,list) or len(values)>100 or any(type(v) not in (str,int,bool,type(None)) or isinstance(v,str) and len(v)>200 for v in values): fail('筛选值无效。')
            sorts=q.get('sort',[])
            if not isinstance(sorts,list) or len(sorts)>5: fail('排序条件无效。')
            for s in sorts:
                if not isinstance(s,dict) or set(s)!={'field','direction'} or s['field'] not in FIELDS_BY_OBJECT[obj] or s['direction'] not in ('asc','desc'): fail('排序字段或方向无效。')
            groups=q.get('group_by',[])
            if not isinstance(groups,list) or len(groups)>5 or any(not isinstance(g,str) or g not in fields for g in groups) or len(set(groups))!=len(groups): fail('分组字段必须为已选择的公开字段。')
            aggs=q.get('aggregates',[])
            if not isinstance(aggs,list) or len(aggs)>5 or (groups and not aggs): fail('分组时请指定 count 或允许的 sum 汇总。')
            names=set(fields)
            for a in aggs:
                if not isinstance(a,dict) or set(a)!={'op','field','as'} or a['op'] not in ('count','sum') or not isinstance(a['as'],str) or not re.fullmatch('[a-z][a-z0-9_]{0,31}',a['as']) or a['as'] in names: fail('汇总条件或名称无效。')
                names.add(a['as'])
                if a['op']=='count' and a['field']!='*': fail('计数请使用 *。')
                if a['op']=='sum' and a['field'] not in SUM_FIELDS.get(obj,()): fail('该字段不支持数值汇总。')
            sf=q.get('stock_filters',{})
            if not isinstance(sf,dict) or set(sf)-{'stock','cycle_id','kind'} or (sf and not obj.startswith('stock.')): fail('股票范围无效。')
            if obj=='stock.records' and any(a['op']=='sum' for a in aggs) and sf.get('kind')!='sell': fail('已实现盈亏汇总请明确选择卖出，避免买入镜像重复。')
            if obj in ('stock.cycles','stock.profit') and sf.get('cycle_id') and not sf.get('stock'): fail('周期筛选需要明确股票。')

    def needs_confirmation(self, action, payload, now):
        return False

    def dates(self,q,now):
        d=q.get('date')
        if not d: return None
        if 'relative' not in d: return d['start'],d['end']
        today=now.astimezone(BEIJING).date()
        key=d['relative']
        start=today if key=='today' else today-timedelta(days=today.weekday()) if key=='this_week' else today.replace(day=1) if key=='this_month' else today.replace(month=1,day=1)
        end=today if key=='today' else start+timedelta(days=6) if key=='this_week' else today.replace(day=monthrange(today.year,today.month)[1]) if key=='this_month' else today.replace(month=12,day=31)
        return start.isoformat(),end.isoformat()

    def source(self,q,now):
        tm,obj=self.tasks,q['object']
        span=self.dates(q,now)
        metadata={}
        if obj=='tasks': rows=tm.list_tasks()
        elif obj=='ideas': rows=tm.list_ideas()
        elif obj=='projects': rows=tm.list_projects()
        elif obj=='maintenance': rows=tm.list_maintenance_rules()
        elif obj=='goals': rows=tm.list_goals()
        elif obj=='models': rows=tm.list_public_ai_models()
        elif obj=='acceptance':
            if self.acceptance is None: fail('验收模块尚未注册。')
            rows=self.acceptance.list_successful_checks()
        elif obj=='summaries':
            rows=[dict(date=d,content=tm.get_summary(d),**{k:tm.get_summary_state(d).get(k,'') for k in ('status','source','model_name')}) for d in tm.list_summary_dates()]
        elif obj=='plans':
            first,last=map(date.fromisoformat,span)
            if (last-first).days>366: fail('计划查询最多367天，请缩小范围。')
            rows=[]
            for i in range((last-first).days+1):
                p=tm.get_daily_plan((first+timedelta(days=i)).isoformat())
                if p: rows.append(p)
        else:
            if self.stock is None: fail('股票模块尚未注册。')
            filters=dict(q.get('stock_filters',{}))
            if span: filters.update(start=span[0],end=span[1])
            try: view=self.stock.export_view(filters)
            except ValueError: fail('股票、周期、类型或日期范围无效，请核对查询条件。')
            metadata={k:view[k] for k in ('filters','formula','opening_date','notes')}
            if obj=='stock.records': rows=view['records']
            elif obj=='stock.bars': rows=view['daily_bars']
            elif obj=='stock.profit': rows=view['contributions']
            else:
                report=self.stock.period_profit(start=span[0],end=span[1])
                rows=[r for r in report['cycles'] if (not filters.get('stock') or r['key']==filters['stock']) and (not filters.get('cycle_id') or r['cycle_id']==int(filters['cycle_id']))]
                rows=[dict(r,explanation=f"{r['realized']} + {r['closing_unrealized']} − {r['opening_unrealized']} + {r['net_dividend']} = {r['profit'] if r['profit'] is not None else '估值不完整'}") for r in rows]
                if filters.get('kind'): fail('周期盈亏涵盖全部贡献，请移除类型筛选或使用 stock.profit。')
            # Exact values remain internal; only aggregates use them, never public projection.
            if q.get('aggregates') and obj in SUM_FIELDS:
                report=self.stock.period_profit(start=view['filters']['start'],end=view['filters']['end'])
                exact={r['record_id']:r['exact_values'] for r in report['trades']}
                rows=[dict(r,_exact=r.get('exact_values',exact.get(r.get('id',r.get('record_id')),{}))) for r in rows]
        # An explicit projection protects against legacy storage keys and responses.
        allowed=FIELDS_BY_OBJECT[obj]
        return [dict({k:r.get(k) for k in allowed}, **({'_exact':r['_exact']} if '_exact' in r else {})) for r in rows],metadata

    def query(self,action,payload,now,source_reference=None):
        self.validate(action,payload)
        if action=='exports.audit.query': return {'events':self.list_events()}
        if action=='exports.schema.query':
            return {'objects':{k:{'fields':list(v),'date_fields':list(DATE_FIELDS[k]),'sum_fields':list(SUM_FIELDS.get(k,()))} for k,v in FIELDS_BY_OBJECT.items()},
                    'relative_dates':['today','this_week','this_month','this_year'], 'filter_ops':['eq','contains','in'],
                    'sort_directions':['asc','desc'], 'count_field':'*', 'limits':{'queries':8,'rows_per_table':5000,'workbook_data_rows':10000}}
        tables=[]
        with ExitStack() as stack:
            stack.enter_context(self.tasks.lock)
            if self.stock is not None and any(q['object'].startswith('stock.') for q in payload['queries']):
                # All stock DTOs and exact contributions share one live snapshot.
                stack.enter_context(self.stock.command_transaction())
            for q in payload['queries']:
                rows,metadata=self.source(q,now)
                span=self.dates(q,now)
                if span and q['date']['field']!='period':
                    key=q['date']['field']
                    rows=[r for r in rows if isinstance(r.get(key),str) and span[0]<=r[key][:10]<=span[1]]
                for f in q.get('filters',[]):
                    key,value=f['field'],f['value']
                    if f['op']=='eq': rows=[r for r in rows if r.get(key)==value]
                    elif f['op']=='in': rows=[r for r in rows if r.get(key) in value]
                    else: rows=[r for r in rows if isinstance(r.get(key),str) and isinstance(value,str) and value in r[key]]
                for s in reversed(q.get('sort',[])):
                    key=s['field']
                    def sort_value(r):
                        value=r.get(key)
                        return (value is None, Decimal(str(value)) if key in NUMERIC_FIELDS and value is not None else json.dumps(value,ensure_ascii=False,sort_keys=True))
                    rows.sort(key=sort_value,reverse=s['direction']=='desc')
                fields=q['fields']
                public=[{k:r.get(k) for k in fields} for r in rows]
                summary=[]
                if q.get('aggregates'):
                    groups={}
                    for r in rows:
                        key=tuple(json.dumps(r.get(k),sort_keys=True) for k in q.get('group_by',[]))
                        groups.setdefault(key,[]).append(r)
                    if not rows and not q.get('group_by'): groups[()]=[]
                    with localcontext() as context:
                        context.prec=60
                        for members in groups.values():
                            item={k:members[0].get(k) for k in q.get('group_by',[])}
                            for a in q['aggregates']:
                                if a['op']=='count': item[a['as']]=len(members)
                                else:
                                    values=[r.get('_exact',{}).get(a['field']) if r.get(a['field']) is not None else None for r in members]
                                    item[a['as']]=None if any(v is None for v in values) else format(sum((Decimal(v) for v in values),Decimal(0)).quantize(Decimal('0.01')),'.2f')
                            summary.append(item)
                if len(public)>5000: fail('结果超过5000行，请缩小范围。')
                scope=dict(q)
                if span: scope['date']={'field':q['date']['field'],'start':span[0],'end':span[1]}
                tables.append(dict(object=q['object'],fields=fields,rows=public,row_count=len(public),summary=summary,
                                   scope=scope,metadata=metadata,outcome='found' if public else 'empty'))
        if source_reference:
            self.record_event(source_reference,now,[t['scope'] for t in tables],[t['row_count'] for t in tables],'queried',None)
        return {'tables':tables,'message':'已读取最新业务数据；空结果表只保留表头。', 'generated_at':now.isoformat()}

    def record_event(self,source_reference,now,scope,row_counts,outcome,fingerprint):
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('INSERT INTO export_events(source_reference,at,scope,row_counts,outcome,fingerprint) VALUES (?,?,?,?,?,?)',
                       (source_reference,now.isoformat(),json.dumps(scope,sort_keys=True),json.dumps(row_counts),outcome,fingerprint))

    def binding(self):
        return hashlib.sha256((self.config.sender_id+'\0'+self.config.chat_id).encode()).hexdigest()

    def dispatch(self,action,payload,now,source_reference=None):
        result=self.query(action,payload,now)
        if action=='exports.query': return result
        conditions=[['项目','说明'],['生成时间（北京时间）',now.isoformat()],['消息引用',source_reference or ''],
                    ['说明','字段为业务公开投影；金额遵循网页口径，完整精度加总后取分；空结果仅含表头，缺价不计为零。']]
        sheets={'查询条件':conditions}
        for i,t in enumerate(result['tables'],1):
            name=f"{i}-{t['object']}"
            sheets[name]=[t['fields']]+[[self.cell(r[k]) for k in t['fields']] for r in t['rows']]
            conditions.extend([[name+' 范围',json.dumps(t['scope'],ensure_ascii=False,sort_keys=True)],
                               [name+' 行数',t['row_count']],[name+' 结果',t['outcome']]])
            for k,v in t['metadata'].items(): conditions.append([name+' '+k,self.cell(v)])
            if t['summary']:
                keys=list(t['summary'][0])
                sheets[f'{i}-汇总']=[keys]+[[self.cell(r[k]) for k in keys] for r in t['summary']]
        body=workbook(sheets)
        if len(body)>MAX_BYTES: fail('工作簿超过4MB，请缩小范围。')
        token=secrets.token_urlsafe(32)
        digest=hashlib.sha256(body).hexdigest()
        expiry=(now+timedelta(minutes=10)).isoformat()
        with closing(sqlite3.connect(self.path)) as db,db:
            # Short lived private artifacts are never copied to business databases.
            db.execute('DELETE FROM export_artifacts WHERE expires<=? OR consumed=1',(now.isoformat(),))
            if db.execute('SELECT COUNT(*) FROM export_artifacts').fetchone()[0]>=32:
                fail('已有32份有效文件，请等待部分文件过期后再生成。')
            db.execute('INSERT INTO export_artifacts(id,binding,expires,sha256,content) VALUES (?,?,?,?,?)',
                       (token,self.binding(),expiry,digest,body))
            db.execute('INSERT INTO export_events(source_reference,at,scope,row_counts,outcome,fingerprint) VALUES (?,?,?,?,?,?)',
                (source_reference or '',now.isoformat(),json.dumps([t['scope'] for t in result['tables']],sort_keys=True),
                 json.dumps([t['row_count'] for t in result['tables']]),'generated',digest))
        return {'artifact':{'id':token,'sha256':digest,'expires_at':expiry,'filename':'mywellife-export.xlsx',
                            'download_action':'POST api/feishu/artifact','single_use':False},
                'tables':[{k:t[k] for k in ('object','row_count','outcome')} for t in result['tables']],
                'message':'已生成文件，请在10分钟内从当前绑定私聊下载；可重试读取同一文件。'}

    @staticmethod
    def cell(value):
        if value is None: return '估值不完整或无值'
        text=json.dumps(value,ensure_ascii=False,sort_keys=True) if isinstance(value,(list,dict)) else str(value)
        if len(text)>2000: fail('工作簿单元格超过2000字，请缩小字段或筛选范围。')
        if re.search('[\x00-\x08\x0b\x0c\x0e-\x1f]',text): fail('文本包含工作簿不支持的控制字符，请先修正业务内容。')
        return text

    def download(self,token,request_id):
        if not isinstance(token,str) or not re.fullmatch('[A-Za-z0-9_-]{43}',token): return 404,None
        now=datetime.now(BEIJING).isoformat()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT binding,expires,sha256,content,consumed FROM export_artifacts WHERE id=?',(token,)).fetchone()
            if row is None or row[0]!=self.binding(): return 404,None
            if row[1]<=now:
                db.execute('DELETE FROM export_artifacts WHERE id=?',(token,))
                return 410,None
            if hashlib.sha256(row[3]).hexdigest()!=row[2]: return 410,None
            db.execute('INSERT INTO export_events(source_reference,at,scope,row_counts,outcome,fingerprint) VALUES (?,?,?,?,?,?)',
                       (request_id,now,'[]','[]','download_read',row[2]))
            return 200,row[3]

    def list_events(self):
        """Administrator-facing value-free results and explicit normalized scopes."""
        with closing(sqlite3.connect(self.path)) as db:
            return [dict(source_reference=r[0],at=r[1],scope=json.loads(r[2]),row_counts=json.loads(r[3]),outcome=r[4],fingerprint=r[5])
                    for r in db.execute('SELECT source_reference,at,scope,row_counts,outcome,fingerprint FROM export_events ORDER BY id')]
