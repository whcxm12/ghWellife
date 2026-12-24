"""Imported unadjusted daily bars, preview transactions and valuation."""
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
import re
import secrets
from .xlsx import workbook, read_workbook

HEADERS = ['交易所','股票代码','股票名称','交易日','开盘价','最高价','最低价','收盘价','成交量']


class StockMarketMixin:
    @staticmethod
    def daily_bar_headers(): return HEADERS[:]

    def daily_bar_template(self): return self.workbook_template()

    def _market_schema(self, connection):
        connection.execute('CREATE TABLE IF NOT EXISTS stock_bars (exchange TEXT, code TEXT, day TEXT, payload TEXT NOT NULL, PRIMARY KEY(exchange,code,day))')
        connection.execute('CREATE TABLE IF NOT EXISTS stock_previews (token TEXT PRIMARY KEY, digest TEXT NOT NULL, payload TEXT NOT NULL, processed INTEGER NOT NULL DEFAULT 0)')
        connection.execute('CREATE TABLE IF NOT EXISTS stock_watchlist (exchange TEXT, code TEXT, name TEXT NOT NULL, PRIMARY KEY(exchange,code))')

    @staticmethod
    def _stock_key(exchange, code):
        if exchange not in ('SH','SZ','BJ') or not isinstance(code,str) or not re.fullmatch(r'\d{6}',code):
            raise ValueError('请选择沪深北交易所并填写六位股票代码（文本）。')

    @staticmethod
    def _day(value):
        if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):
            raise ValueError('日期须为YYYY-MM-DD文本，请将Excel日期列设为文本。')
        date.fromisoformat(value)
        return value

    def _bar(self, values):
        if len(values) != 9: raise ValueError('日K须包含模板的全部9列。')
        exchange,code,name,day,*prices,volume = values
        self._stock_key(exchange,code)
        self._day(day)
        if len(name)>2000: raise ValueError('股票名称超限。')
        opening,high,low,close = [self._decimal(p,'行情价格',4) for p in prices]
        if not Decimal(low)<=min(Decimal(opening),Decimal(close))<=max(Decimal(opening),Decimal(close))<=Decimal(high):
            raise ValueError('开收盘价须在最低与最高价之间。')
        if not re.fullmatch(r'\d{1,15}',volume): raise ValueError('成交量须为非负整数。')
        return dict(exchange=exchange,code=code,name=name,date=day,open=opening,high=high,low=low,close=close,volume=int(volume))

    def preview_daily_bars(self, content):
        sheets = read_workbook(content)
        rows = sheets.get('日K',[])
        if not rows or rows[0][1] != HEADERS: raise ValueError('请使用统一模板的日K工作表与原表头。')
        digest = hashlib.sha256(content).hexdigest()
        preview=[]
        seen=set()
        for number,values in rows[1:]:
            if not any(values): continue
            item=dict(row=number,values=values,error=None)
            try:
                item['bar']=self._bar(values)
                key=tuple(item['bar'][k] for k in ('exchange','code','date'))
                if key in seen: raise ValueError('文件内同一股票交易日重复。')
                seen.add(key)
            except ValueError as error: item['error']=str(error)
            preview.append(item)
        if not preview: raise ValueError('日K工作表没有数据行。')
        token=secrets.token_urlsafe(24)
        with self.connect() as connection:
            self._import_schema(connection)
            if self._import_processed(connection,digest):
                raise ValueError('此文件已处理，请勿重复导入。')
            for item in preview:
                if item.get('bar'):
                    bar=item['bar']
                    if connection.execute('SELECT 1 FROM stock_bars WHERE exchange=? AND code=? AND day=?',(bar['exchange'],bar['code'],bar['date'])).fetchone():
                        item['error']='已有该股票交易日行情；请核对，不能直接覆盖历史价格。'
            connection.execute('INSERT INTO stock_previews(token,digest,payload) VALUES (?,?,?)',(token,digest,json.dumps(preview,ensure_ascii=False)))
        return dict(token=token,rows=preview)

    def _market_audit(self, connection, actor, platform, operation, object_type, object_id, before, after):
        from .stock import BEIJING
        from .audit import source_reference
        if not isinstance(actor,str) or not actor.strip() or platform not in ('web','feishu','import'): raise ValueError('操作者和平台无效。')
        item=dict(recorded_at=datetime.now(BEIJING).isoformat(timespec='seconds'),actor=actor,platform=platform,operation=operation,object_type=object_type,object_id=object_id,before=before,after=after,source_reference=source_reference())
        connection.execute('INSERT INTO stock_audit(payload) VALUES (?)',(json.dumps(item,ensure_ascii=False),))

    def confirm_daily_bars(self, token, selected_rows, *, actor, platform='web'):
        if not isinstance(token,str) or not isinstance(selected_rows,list) or not selected_rows or any(type(n) is not int for n in selected_rows) or len(set(selected_rows)) != len(selected_rows):
            raise ValueError('请选择有效数据行。')
        with self.connect() as connection:
            if not connection.in_transaction:
                connection.execute('BEGIN IMMEDIATE')
            self._market_schema(connection)
            record=connection.execute('SELECT payload,processed,digest FROM stock_previews WHERE token=?',(token,)).fetchone()
            if not record: raise ValueError('预览不存在，请重新上传。')
            if record[1] or self._import_processed(connection,record[2]): raise ValueError('此文件已处理。')
            rows={item['row']:item for item in json.loads(record[0])}
            for number in selected_rows:
                item=rows.get(number)
                if not item or item['error']: raise ValueError(f'第{number}行无效，请保留预览并修正文件。')
                bar=item['bar']
                if connection.execute('SELECT 1 FROM stock_bars WHERE exchange=? AND code=? AND day=?',(bar['exchange'],bar['code'],bar['date'])).fetchone(): raise ValueError(f'第{number}行已有行情，整批未导入。')
                connection.execute('INSERT INTO stock_bars VALUES (?,?,?,?)',(bar['exchange'],bar['code'],bar['date'],json.dumps(bar,ensure_ascii=False)))
                self._market_audit(connection,actor,platform,'import','daily_bar',f"{bar['exchange']}:{bar['code']}:{bar['date']}",None,bar)
            connection.execute('UPDATE stock_previews SET processed=1 WHERE token=?',(token,))
        return dict(saved=len(selected_rows))

    def add_watchlist(self, exchange, code, name='', *, actor, platform='web'):
        self._stock_key(exchange,code)
        if not isinstance(name,str) or len(name)>2000: raise ValueError('股票名称无效。')
        with self.connect() as connection:
            self._market_schema(connection)
            before=connection.execute('SELECT name FROM stock_watchlist WHERE exchange=? AND code=?',(exchange,code)).fetchone()
            connection.execute('INSERT OR REPLACE INTO stock_watchlist VALUES (?,?,?)',(exchange,code,name))
            self._market_audit(connection,actor,platform,'watch','stock',exchange+':'+code,{'name':before[0]} if before else None,dict(exchange=exchange,code=code,name=name))

    def _value_market(self, connection, state, cutoff, view='full'):
        from .stock import money
        self._market_schema(connection)
        if view == 'full':
            bars = self._history_bars(connection, cutoff)
            latest = {(bar['exchange'], bar['code']): bar for bar in bars}
        else:
            bars, latest = [], {}
            keys = {(s['exchange'], s['code']) for s in state['stocks']}
            if view not in ('workspace', 'receipts', 'audit'):
                self._stock_key(view[:2], view[2:])
                keys.add((view[:2], view[2:]))
            for exchange, code in keys:
                chart = view == exchange + code
                recent = self._recent_bars(connection, cutoff, exchange, code, 90 if chart else 1)
                if recent:
                    latest[exchange, code] = recent[-1]
                if chart:
                    bars = recent
        state['daily_bars']=bars
        missing=[]
        total=Decimal(0)
        for stock in state['stocks']:
            bar=latest.get((stock['exchange'],stock['code']))
            value=Decimal(bar['close'])*stock['quantity'] if bar else None
            stock.update(price_date=bar['date'] if bar else None,close=bar['close'] if bar else None,market_value=money(value) if value is not None else None)
            if stock['quantity']:
                if value is None: missing.append(dict(exchange=stock['exchange'],code=stock['code'],name=stock['name'],quantity=stock['quantity']))
                else: total+=value
        state['holdings'].sort(key=lambda s: (
            s['market_value'] is None, -Decimal(s['market_value'] or '0'), s['exchange'], s['code']))
        state.update(valuation_date=cutoff,valuation_complete=not missing,unvalued_holdings=missing,known_market_value=money(total),market_value=None if missing else money(total),total_assets=None if missing else money(Decimal(state['cash'])+total+Decimal(state.get('repo_occupied','0'))))
        watch={(s['exchange'],s['code']):s for s in state['stocks'] if not s['quantity'] and any(c.get('closed_at') for c in s['cycles'])}
        held={(s['exchange'],s['code']) for s in state['holdings']}
        for exchange,code,name in connection.execute('SELECT exchange,code,name FROM stock_watchlist ORDER BY exchange,code'):
            if (exchange,code) not in held: watch.setdefault((exchange,code),dict(exchange=exchange,code=code,name=name,quantity=0))
        state['watchlist']=list(watch.values())

        for record in state['records']:
            if record['kind'] in ('buy', 'bonus_shares'):
                quantity = record.get('remaining_quantity', 0)
                quote = latest.get((record['exchange'], record['code']))
                record['unrealized'] = (money(Decimal(quote['close']) * quantity - Decimal(record.get('remaining_cost_exact', record['remaining_cost'])))
                    if quote else ('0.00' if not quantity else None))
                record['price_date'] = quote['date'] if quote else None
