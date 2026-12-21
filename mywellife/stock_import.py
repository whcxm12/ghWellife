"""One workbook, one atomic selected batch across ledger and market data."""
import copy
from datetime import datetime
import hashlib
import json
import re
import secrets
from .xlsx import workbook, read_workbook
from .stock_market import HEADERS

# Column keys are also the explicit public repair fields for preview confirmation.
COLUMNS = {
 '股票成交': [('kind','方向'),('exchange','交易所'),('code','股票代码'),('name','股票名称'),('occurred_at','成交时间'),('quantity','成交股数'),('price','成交单价'),('fee','交易费用'),('reason','交易理由'),('broker_id','券商流水标识'),('note','备注'),('business_order','同日业务次序')],
 '资金': [('kind','方向'),('amount','资金金额'),('occurred_at','发生日期或时间'),('broker_id','券商流水标识'),('note','备注'),('business_order','同日业务次序')],
 '股息': [('kind','类型'),('exchange','交易所'),('code','股票代码'),('name','股票名称'),('occurred_at','到账日期或时间'),('amount','实际金额'),('record_date','股权登记日'),('entitlement_cycle_id','权益周期ID'),('broker_id','券商流水标识'),('note','备注'),('business_order','同日业务次序')],
 '红股': [('exchange','交易所'),('code','股票代码'),('name','股票名称'),('occurred_at','到账日期或时间'),('quantity','实际到账股数'),('record_date','股权登记日'),('entitlement_cycle_id','权益周期ID'),('allocations','券商分批明细'),('broker_id','券商流水标识'),('note','备注'),('business_order','同日业务次序')],
 '逆回购': [('kind','类型'),('code','品种代码'),('occurred_at','发生日期或时间'),('term_days','期限天数'),('principal','本金'),('fee','费用'),('reason','交易理由'),('repo_id','原成交记录ID'),('amount','实际回款'),('interest','利息'),('broker_id','券商流水标识'),('confirmation_id','确认标识'),('note','备注'),('business_order','同日业务次序'),('repo_reference','原成交关联')],
 '日K': list(zip(('exchange','code','name','date','open','high','low','close','volume'),HEADERS)),
}
KINDS={'买入':'buy','卖出':'sell','转入':'deposit','转出':'withdrawal','股息':'dividend','后扣税':'dividend_tax','成交':'repo','回款':'repo_return','股息入账':'dividend','实际后扣税':'dividend_tax','逆回购成交':'repo','逆回购回款':'repo_return'}
ALLOWED={'股票成交':('buy','sell'),'资金':('deposit','withdrawal'),'股息':('dividend','dividend_tax'),'红股':('bonus_shares',),'逆回购':('repo','repo_return')}

class StockImportMixin:
    @staticmethod
    def workbook_headers(): return {s:[label for _,label in columns] for s,columns in COLUMNS.items()}

    def workbook_template(self): return workbook({s:[headers] for s,headers in self.workbook_headers().items()})

    def _import_schema(self, connection):
        self._market_schema(connection)
        connection.execute('CREATE TABLE IF NOT EXISTS stock_workbook_previews (token TEXT PRIMARY KEY,digest TEXT NOT NULL,payload TEXT NOT NULL,processed INTEGER NOT NULL DEFAULT 0)')

    def _import_processed(self, connection, digest):
        return (connection.execute('SELECT 1 FROM stock_workbook_previews WHERE digest=? AND processed=1',(digest,)).fetchone()
            or connection.execute('SELECT 1 FROM stock_previews WHERE digest=? AND processed=1',(digest,)).fetchone())

    def _import_record(self, sheet, fields, selection=None):
        selection=selection or {}
        if sheet=='日K': return self._bar([fields.get(k,'') for k,_ in COLUMNS[sheet]])
        record=dict(fields)
        record['kind']=KINDS.get(record.get('kind'),record.get('kind','bonus_shares' if sheet=='红股' else ''))
        if record['kind'] not in ALLOWED[sheet]: raise ValueError('记录类型不属于当前工作表。')
        for key in ('quantity','term_days','repo_id','entitlement_cycle_id','business_order'):
            if key in record:
                value=record[key]
                if value=='': record.pop(key)
                elif not isinstance(value,str) or not re.fullmatch(r'[1-9]\d{0,9}',value): raise ValueError(f'{key}须为正整数。')
                else: record[key]=int(value)
        if record.get('allocations'):
            try:
                raw=record['allocations'].strip()
                if raw.startswith('['): record['allocations']=json.loads(raw)
                else:
                    parts=[part.strip().split(':') for part in raw.split(',')]
                    if not all(len(p)==2 and all(re.fullmatch(r'[1-9]\d*',v.strip()) for v in p) for p in parts): raise ValueError()
                    record['allocations']=[dict(buy_id=int(p[0]),quantity=int(p[1])) for p in parts]
            except (ValueError,TypeError): raise ValueError('券商分批须按 来源买入编号:到账股数 填写，多批用英文逗号分隔。') from None
        elif 'allocations' in record: record.pop('allocations')
        if not record.get('record_date'): record.pop('record_date',None)
        if record['kind']=='repo':
            for key in ('repo_id','amount','interest'): record.pop(key,None)
        elif record['kind']=='repo_return':
            if record.get('repo_reference'):
                if record.get('repo_id'): raise ValueError('原成交记录ID与关联引用请只填一项。')
                record['repo_id']=1  # Resolved to a selected/active repo before any replay or write.
            for key in ('code','term_days','principal','fee','reason'): record.pop(key,None)
        record.setdefault('name','')
        record.setdefault('broker_id','')
        record.setdefault('note','')
        record['order_confirmed']=selection.get('order_confirmed') is True
        record['same_time_order_confirmed']=selection.get('order_confirmed') is True
        if record['kind'] in ('buy','sell') and (not record.get('reason') or record.get('reason')=='历史理由不详'):
            from .stock import BEIJING
            when=record.get('occurred_at','')
            if when[:10]>=datetime.now(BEIJING).date().isoformat() or selection.get('historical_reason_confirmed') is not True:
                raise ValueError('缺少交易理由；历史成交须本人逐笔确认，新成交须填写实际理由。')
            record['reason']='历史理由不详'
            record['historical_reason_confirmed']=True
        return self._normalize_record(record)

    def preview_workbook(self, content):
        sheets=read_workbook(content)
        if not sheets or any(s not in COLUMNS for s in sheets): raise ValueError('请使用统一股票工作簿工作表。')
        rows=[]
        for sheet,data in sheets.items():
            if not data or data[0][1]!=self.workbook_headers()[sheet]: raise ValueError(f'{sheet}工作表须保留模板表头。')
            for number,values in data[1:]:
                if not any(values): continue
                fields={k:values[i] if i<len(values) else '' for i,(k,_) in enumerate(COLUMNS[sheet])}
                item=dict(sheet=sheet,row=number,fields=fields,values=values,error=None,warnings=[])
                try:
                    if len(values)>len(COLUMNS[sheet]): raise ValueError('数据列超出模板。')
                    self._import_record(sheet,fields)
                except (ValueError,KeyError,TypeError) as error: item['error']=str(error)
                rows.append(item)
        if not rows: raise ValueError('工作簿没有数据行。')
        digest=hashlib.sha256(content).hexdigest()
        token=secrets.token_urlsafe(24)
        with self.connect() as connection:
            self._import_schema(connection)
            if self._import_processed(connection,digest): raise ValueError('此文件已处理，请勿重复导入。')
            originals=self._identity_records(connection)
            for index,item in enumerate(rows):
                f=item['fields']
                if item['sheet']=='日K': continue
                candidates=originals+[r['fields'] for r in rows[:index] if r['sheet']==item['sheet']]
                if any(r.get('code')==f.get('code') and str(r.get('quantity',''))==f.get('quantity','') and r.get('price')==f.get('price') and r.get('occurred_at','')[:10]==f.get('occurred_at','')[:10] for r in candidates):
                    item['warnings'].append('日期、价格、数量等特征相似，请人工核对；相似本身不会拒绝第二笔。')
                if f.get('broker_id') and any(r.get('broker_id')==f['broker_id'] for r in originals):
                    item['error']='确定券商流水已存在（可能已作废），请核对原记录。'
            connection.execute('INSERT INTO stock_workbook_previews(token,digest,payload) VALUES (?,?,?)',(token,digest,json.dumps(rows,ensure_ascii=False)))
        return dict(token=token,rows=rows,headers=self.workbook_headers(),columns={s:[k for k,_ in cs] for s,cs in COLUMNS.items()})

    def confirm_workbook(self, token, selected_rows, *, actor, platform='web'):
        if not isinstance(actor,str) or not actor.strip() or platform not in ('web','feishu','import'): raise ValueError('操作者和操作平台无效。')
        if not isinstance(token,str) or not isinstance(selected_rows,list) or not selected_rows: raise ValueError('请选择工作表及真实行号。')
        try:
            with self.connect() as connection:
                if not connection.in_transaction:
                    connection.execute('BEGIN IMMEDIATE')
                self._import_schema(connection)
                stored=connection.execute('SELECT payload,digest FROM stock_workbook_previews WHERE token=?',(token,)).fetchone()
                if not stored: raise ValueError('预览不存在，请重新上传。')
                if self._import_processed(connection,stored[1]): raise ValueError('此文件已处理。')
                source={(r['sheet'],r['row']):r for r in json.loads(stored[0])}
                seen=set(); batch=[]; bars=[]; originals=self._identity_records(connection)
                next_id=max((r['id'] for r in originals),default=0)
                for selection in selected_rows:
                    if not isinstance(selection,dict): raise ValueError('选择项须包含工作表及真实行号。')
                    sheet,number=selection.get('sheet'),selection.get('row')
                    if not isinstance(sheet,str) or type(number) is not int or (sheet,number) not in source or (sheet,number) in seen: raise ValueError('工作表或真实行号无效、重复。')
                    seen.add((sheet,number)); item=source[(sheet,number)]
                    try:
                        fields=dict(item['fields']); updates=selection.get('updates',{})
                        if not isinstance(updates,dict) or any(k not in fields or not isinstance(v,str) or len(v)>2000 for k,v in updates.items()): raise ValueError('补齐字段无效。')
                        fields.update(updates)
                        record=self._import_record(sheet,fields,selection)
                        provenance=dict(batch=stored[1],receipt_id=stored[1],sheet=sheet,row=number,input=item['fields'],updates=updates,processed_fields=fields,
                            historical_reason_confirmed=selection.get('historical_reason_confirmed') is True,order_confirmed=selection.get('order_confirmed') is True)
                        if sheet=='日K':
                            bar=record; key=(bar['exchange'],bar['code'],bar['date'])
                            if any((b[0]['exchange'],b[0]['code'],b[0]['date'])==key for b in bars) or connection.execute('SELECT 1 FROM stock_bars WHERE exchange=? AND code=? AND day=?',key).fetchone(): raise ValueError('该股票交易日行情已存在，不能重复或覆盖。')
                            bars.append((bar,provenance))
                        else:
                            from .stock import BEIJING
                            record['recorded_at']=datetime.now(BEIJING).isoformat(timespec='seconds')
                            next_id+=1; record['id']=next_id; record['source']=dict(provenance,entry='import')
                            if any(r['occurred_at']==record['occurred_at'] for r in self._records(connection)+[r for r,_ in batch]) and record.get('same_time_order_confirmed') is not True:
                                raise ValueError('相同发生时间须本人核对券商顺序并逐条确认。')
                            if record.get('broker_id') and any(r.get('broker_id')==record['broker_id'] for r in originals+[r for r,_ in batch]): raise ValueError('确定券商流水已存在（含作废记录），请核对原记录。')
                            batch.append((record,provenance))
                    except (ValueError,KeyError,TypeError) as error: raise ValueError(f'{sheet} 第{number}行：{error}') from None
                for index,(record,provenance) in enumerate(batch):
                    try:
                        reference=record.get('repo_reference','')
                        if record['kind']=='repo_return' and reference:
                            if reference.startswith('本表行:') and re.fullmatch(r'[1-9]\d*',reference[4:]):
                                candidates=[r for r,p in batch if p['sheet']=='逆回购' and p['row']==int(reference[4:]) and r['kind']=='repo']
                            elif reference.startswith('券商流水:') and reference[5:]:
                                candidates=[r for r in self._records(connection)+[r for r,_ in batch] if r['kind']=='repo' and r.get('broker_id')==reference[5:]]
                            else: raise ValueError('原成交关联请填写 本表行:2 或 券商流水:唯一流水标识。')
                            if len(candidates)!=1: raise ValueError('原成交关联不存在、未选中或不唯一，请核对明确引用。')
                            record['repo_id']=candidates[0]['id']
                            provenance['resolved_repo_id']=record['repo_id']
                        self._validate_identity(originals+[r for r,_ in batch[:index]],record)
                    except ValueError as error: raise ValueError(f"{provenance['sheet']} 第{provenance['row']}行：{error}") from None
                try: self._state(copy.deepcopy(self._records(connection)+[r for r,_ in batch]))
                except ValueError as error: raise ValueError('所选批次 '+ '、'.join(f'{s}第{n}行' for s,n in seen)+f'：{error}') from None
                for record,provenance in batch:
                    connection.execute('INSERT INTO stock_records VALUES (?,?)',(record['id'],json.dumps(record,ensure_ascii=False)))
                    self._market_audit(connection,actor,platform,'import','stock_record',record['id'],None,dict(record,import_source=provenance))
                for bar,provenance in bars:
                    connection.execute('INSERT INTO stock_bars VALUES (?,?,?,?)',(bar['exchange'],bar['code'],bar['date'],json.dumps(bar,ensure_ascii=False)))
                    self._market_audit(connection,actor,platform,'import','daily_bar',f"{bar['exchange']}:{bar['code']}:{bar['date']}",None,dict(bar,import_source=provenance))
                connection.execute('UPDATE stock_workbook_previews SET processed=1 WHERE token=?',(token,))
            return dict(saved=len(selected_rows),batch=stored[1],receipt_id=stored[1])
        except ValueError as error:
            with self.connect() as connection:
                # The audit row ID identifies the failure. Never persist the preview credential here.
                self._market_audit(connection, actor, platform, 'import_failed', 'workbook',
                                   None, None, dict(row_count=len(selected_rows), failure_reason=str(error)))
            raise
