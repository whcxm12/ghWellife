"""Authenticated same-origin stock HTTP adapter."""
from urllib.parse import parse_qs, urlsplit
import json
from .stock_review import review
from .stock_decisions import save_decision
from .stock_risk import preview as purchase_preview, record_trade

class StockHTTPMixin:
    def handle_stock_get(self, path, include_body):
        if path not in (self.base_path + 'api/stock', self.base_path + 'api/stock/template', self.base_path + 'api/stock/history', self.base_path + 'api/stock/profit', self.base_path + 'api/stock/export-view', self.base_path + 'api/stock/review'):
            return False
        if not self.is_signed_in():
            self.send_json({'error': '请先登录。'}, 401, include_body=include_body)
        else:
            if path.endswith('/review'):
                try:
                    opts = json.loads(self.headers.get('X-Review-Options','{}'))
                    report = review(self.stock_module.ledger, opts, self.dashboard_now().date().isoformat())
                except (ValueError, RecursionError):
                    self.send_json({'error':'复盘条件无效，请核对日期和筛选范围。'},400,include_body=include_body)
                else:
                    self.send_json(report, include_body=include_body)
            elif path.endswith('/history'):
                self.send_json(self.stock_module.ledger.history(), include_body=include_body, allow_gzip=True)
            elif path.endswith('/template'):
                body=self.stock_module.ledger.workbook_template()
                self.send_response(200)
                self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                self.send_header('Content-Disposition','attachment; filename="mywellife-stock.xlsx"')
                self.send_header('Content-Length',str(len(body)))
                self.send_header('Cache-Control','no-store')
                self.send_security_headers()
                self.end_headers()
                if include_body: self.wfile.write(body)
            else:
                try:
                    query=parse_qs(urlsplit(self.path).query)
                    if path.endswith('/export-view'):
                        preview = query.pop('preview', None)
                        if preview not in (None, ['summary']):
                            raise ValueError('请选择有效的导出预览方式。')
                        result = self.stock_module.ledger.export_view(
                            {k:v[0] for k,v in query.items()}, summary=preview == ['summary'])
                    elif path.endswith('/profit'):
                        result = self.stock_module.ledger.period_profit(
                            query.get('period', ['month'])[0], query.get('anchor', [None])[0] or self.dashboard_now().date().isoformat(),
                            start=query.get('start', [None])[0], end=query.get('end', [None])[0])
                    else:
                        view = self.headers.get('X-Stock-View', 'full')
                        result = self.stock_module.ledger.snapshot(query.get('cutoff', [None])[0], view=view)
                        if view != 'full':
                            # UI rows do not need the original workbook cells.
                            for row in result['records'] + result['repos']:
                                row.pop('source', None)
                    audit = path.endswith('/stock') and self.headers.get('X-Stock-View') == 'audit'
                    self.send_json(result, include_body=include_body, allow_gzip=audit)
                except ValueError as error: self.send_json({'error':str(error)},400,include_body=include_body)
        return True

    def handle_stock_post(self, path):
        action=path.removeprefix(self.base_path + 'api/stock/')
        if action not in ('record','preview','confirm','watch','workbook-preview','workbook-confirm','history','export','decision','purchase-check'):
            return False
        if not self.is_signed_in():
            self.send_json({'error': '请先登录。'}, 401)
            return True
        if action in ('preview','workbook-preview'):
            if not self.require_api_csrf({'csrf_token':self.headers.get('X-CSRF-Token','')}): return True
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=4*1024*1024: raise ValueError('工作簿不得超过4MB。')
                method=self.stock_module.ledger.preview_workbook if action=='workbook-preview' else self.stock_module.ledger.preview_daily_bars
                self.send_json(method(self.rfile.read(size)))
            except ValueError as error: self.send_json({'error':str(error)},400)
            return True
        data = self.read_json()
        if data is None or not self.require_api_csrf(data):
            return True
        try:
            ledger = self.stock_module.ledger
            if action == 'purchase-check':
                self.send_json(purchase_preview(ledger,data))
                return True
            if action == 'decision':
                rid = save_decision(ledger, data)
                self.send_json({'saved': True, 'record_id': rid})
                return True
            if action == 'export':
                body=ledger.export_workbook(data.get('filters'),actor='owner',platform='web')
                self.send_response(200)
                self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                self.send_header('Content-Disposition','attachment; filename="mywellife-stock-export.xlsx"')
                self.send_header('Content-Length',str(len(body)))
                self.send_header('Cache-Control','no-store')
                self.send_security_headers()
                self.end_headers()
                self.wfile.write(body)
                return True
            if action == 'workbook-confirm':
                self.send_json(ledger.confirm_workbook(data.get('token'),data.get('rows'),actor='owner',platform='web'))
                return True
            if action == 'history':
                operation=data.get('operation')
                if operation not in ('correct','void','restore'): raise ValueError('历史操作无效。')
                kind=data.get('object_type')
                if kind not in ('stock_record','daily_bar'): raise ValueError('历史对象无效。')
                target=(data.get('record_id'),) if kind=='stock_record' else (data.get('exchange'),data.get('code'),data.get('day'))
                method=getattr(ledger,operation+('_record' if kind=='stock_record' else '_daily_bar'))
                if operation=='correct': target=(*target,data.get('changes'))
                self.send_json(method(*target,reason=data.get('reason'),actor='owner',platform='web'))
                return True
            if action == 'confirm':
                self.send_json(ledger.confirm_daily_bars(data.get('token'),data.get('rows'),actor='owner',platform='web'))
                return True
            if action == 'watch':
                ledger.add_watchlist(data.get('exchange'),data.get('code'),data.get('name',''),actor='owner',platform='web')
                self.send_json({'saved':True})
                return True
            common = dict(occurred_at=data.get('occurred_at'), actor='owner', platform='web', note=data.get('note', ''))
            common['same_time_order_confirmed'] = data.get('same_time_order_confirmed') is True
            if data.get('kind') in ('buy', 'sell'):
                def create_trade():
                    return (ledger.add_buy if data['kind'] == 'buy' else ledger.add_sell)(
                               exchange=data.get('exchange'), code=data.get('code'), name=data.get('name', ''),
                               quantity=data.get('quantity'), price=data.get('price'), fee=data.get('fee'),
                               reason=data.get('reason'), broker_id=data.get('broker_id', ''), **common)
                rid = record_trade(ledger, data, create_trade)
                self.send_json({'saved': True, 'record_id': rid})
                return True
            elif data.get('kind') == 'repo':
                ledger.add_repo(code=data.get('code'), term_days=data.get('term_days'),
                    principal=data.get('principal'), fee=data.get('fee'), reason=data.get('reason'),
                    confirmation_id=data.get('confirmation_id'), broker_id=data.get('broker_id',''), **common)
            elif data.get('kind') == 'repo_return':
                ledger.settle_repo(repo_id=data.get('repo_id'), amount=data.get('amount'),
                    interest=data.get('interest'), confirmation_id=data.get('confirmation_id'), **common)
            elif data.get('kind') in ('dividend', 'dividend_tax', 'bonus_shares'):
                method = {'dividend': ledger.add_dividend, 'dividend_tax': ledger.add_dividend_tax, 'bonus_shares': ledger.add_bonus_shares}[data['kind']]
                method(exchange=data.get('exchange'), code=data.get('code'), name=data.get('name', ''),
                       amount=data.get('amount'), quantity=data.get('quantity'), record_date=data.get('record_date') or None,
                       cycle_id=data.get('cycle_id'), allocations=data.get('allocations'), broker_id=data.get('broker_id', ''), **common)
            else:
                ledger.add_funding(data.get('kind'), data.get('amount'), **common)
            self.send_json({'saved': True})
        except ValueError as error:
            self.send_json({'error': str(error)}, 400)
        return True
