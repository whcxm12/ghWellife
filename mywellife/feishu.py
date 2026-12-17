"""Trusted OpenClaw bridge boundary; this is not a native Feishu webhook."""
from dataclasses import dataclass, field
from contextlib import closing
import hmac
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from copy import deepcopy
from .audit import audit_context
from .task_management import StaleTaskError
from .feishu_tasks import FeishuTasks
from .feishu_export import QueryPlanError
from .stock_transactions import StockCommandConflict
from .feishu_stock import StockInputRequired


class CommandModuleNotReady(Exception):
    pass


@dataclass(frozen=True)
class FeishuConfig:
    bridge_token: str = field(repr=False)
    sender_id: str
    chat_id: str

    def __post_init__(self):
        if (not all(isinstance(value, str) for value in (self.bridge_token, self.sender_id, self.chat_id))
                or len(self.bridge_token) < 32 or not self.sender_id or not self.chat_id):
            raise ValueError('Feishu requires a strong bridge token and pinned sender/chat')

    @classmethod
    def from_environment(cls):
        values = [os.environ.get('MYWELLIFE_FEISHU_' + key, '') for key in
                  ('BRIDGE_TOKEN', 'SENDER_ID', 'CHAT_ID')]
        return cls(*values) if any(values) else None


class FeishuQuery:
    """Read-only business adapter with durable, content-free request receipts."""

    def __init__(self, task_management, config, business_modules=(), now=None):
        self.tasks = task_management
        self.config = config
        self.business_modules = (task_management, *(m for m in business_modules if m is not task_management))
        self.now = now
        from .acceptance import AcceptanceModule
        self.acceptance = next((m for m in business_modules if isinstance(m, AcceptanceModule)), None)
        from .stock import StockModule
        self.stock = next((m.ledger for m in business_modules if isinstance(m, StockModule)), None)
        self.path = Path(str(task_management.data_file) + '.feishu.sqlite3')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS requests (reference TEXT PRIMARY KEY, fingerprint TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, reference TEXT, outcome TEXT NOT NULL, duplicate INTEGER NOT NULL, at TEXT DEFAULT CURRENT_TIMESTAMP)')
        from .feishu_export import ExportCommands
        self.exports = ExportCommands(self.tasks, self.acceptance, self.stock, self.path, config)

    def query(self, data):
        request_id = data.get('request_id')
        if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', request_id):
            return 400, {'error': 'invalid_request_id', 'message': '请由桥接器提供有效消息标识。'}
        reference = hashlib.sha256(request_id.encode()).hexdigest()
        fingerprint = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        with self.lock, closing(sqlite3.connect(self.path)) as db, db:
            previous = db.execute('SELECT fingerprint FROM requests WHERE reference=?', (reference,)).fetchone()
            duplicate = previous is not None
            config = self.config
            # Sender and conversation checks precede every business read, including retries.
            if (data.get('sender_id') != config.sender_id or data.get('chat_id') != config.chat_id
                    or data.get('chat_type') != 'p2p'):
                status, result = 403, {'error': 'bound_dm_required', 'message': '请使用已绑定账号的指定私聊。'}
            elif previous and previous[0] != fingerprint:
                status, result = 409, {'error': 'request_conflict', 'message': '消息标识已用于其他请求，请使用新标识。'}
            else:
                db.execute('INSERT OR IGNORE INTO requests VALUES (?,?)', (reference, fingerprint))
                try:
                    status, result = self.lookup(data)
                except Exception:
                    # No exception text, task content or credentials cross this boundary.
                    status, result = 503, {'error': 'query_unavailable', 'message': '查询失败，请凭消息标识重试。'}
            outcome = result.get('outcome', result.get('error'))
            db.execute('INSERT INTO events(reference,outcome,duplicate) VALUES (?,?,?)',
                       (reference, outcome, int(duplicate)))
        return status, dict(result, request_id=request_id, duplicate=duplicate)

    def lookup(self, data):
        text = data.get('text', '')
        match = re.fullmatch(r'(?:请)?(?:帮我)?(?:查询|查看|查找)任务\s+(.+)', text.strip()) if isinstance(text, str) and len(text) <= 512 else None
        if (set(data) != {'request_id', 'sender_id', 'chat_id', 'chat_type', 'text'} or not match):
            return 400, {'error': 'query_required', 'message': '请发送：查询任务 标题，或 查看任务 #标识。'}
        query = match[1].strip()
        with self.tasks.lock:
            tasks = self.tasks.list_tasks()
            if re.fullmatch(r'#[1-9][0-9]*', query):
                tasks = [task for task in tasks if str(task['id']) == query[1:]]
            else:
                tasks = [task for task in tasks if query in task['title']]
            result = [{key: task[key] for key in ('id', 'title', 'status')} for task in tasks]
        outcome = 'found' if len(result) == 1 else 'ambiguous' if result else 'not_found'
        message = {'found': '已查询当前任务。', 'ambiguous': '匹配多条，请用 查看任务 #标识 指定一条。',
                   'not_found': '未找到任务，请检查标题或使用 查看任务 #标识。'}[outcome]
        return 200, {'tasks': result[:20], 'outcome': outcome, 'message': message}

    def command_service(self, action):
        if action.startswith('import.'):
            if self.stock is None: raise CommandModuleNotReady()
            from .feishu_import import WorkbookCommands, binding_for
            return WorkbookCommands(self.stock, binding_for(self.config))
        if action.startswith('exports.'):
            return self.exports
        if action.startswith('stock.'):
            if self.stock is None:
                raise CommandModuleNotReady()
            from .feishu_stock import StockCommands
            return StockCommands(self.stock)
        if action.startswith(('models.', 'acceptance.')):
            from .feishu_models import ModelCommands
            if action.startswith('acceptance.') and self.acceptance is None:
                raise CommandModuleNotReady()
            return ModelCommands(self.tasks, self.acceptance)
        # Goal ticket plugs its explicit allowlisted service into this boundary.
        if action.startswith(('goals.', 'summary.')):
            try:
                from .feishu_goals import GoalCommands
            except ModuleNotFoundError as error:
                if error.name != 'mywellife.feishu_goals': raise
                raise CommandModuleNotReady() from None
            return GoalCommands(self.tasks)
        return FeishuTasks(self.tasks,self.business_modules)

    def command_version(self):
        state = {k: v for k, v in self.tasks.data.items() if k != 'feishu_commands'}
        return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()

    def command(self, data):
        request_id = data.get('request_id')
        if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', request_id):
            return 400, {'error': 'invalid_request_id'}
        config = self.config
        if (data.get('sender_id') != config.sender_id or data.get('chat_id') != config.chat_id or data.get('chat_type') != 'p2p'):
            return 403, {'error': 'bound_dm_required'}
        envelope = {'request_id', 'sender_id', 'chat_id', 'chat_type'}
        confirmation = 'confirm' in data
        if set(data) != envelope | ({'confirm'} if confirmation else {'action', 'payload'}):
            return 400, {'error': 'invalid_fields'}
        if confirmation and (not isinstance(data['confirm'], str) or len(data['confirm']) != 32):
            return 400, {'error': 'invalid_confirmation'}
        if not confirmation and (not isinstance(data['action'], str) or not isinstance(data['payload'], dict)):
            return 400, {'error': 'invalid_fields'}
        reference = hashlib.sha256(request_id.encode()).hexdigest()
        fingerprint = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        binding = hashlib.sha256((config.sender_id + '\0' + config.chat_id).encode()).hexdigest()
        tm = self.tasks
        now = (self.now or datetime.now(timezone(timedelta(hours=8)))).astimezone(timezone(timedelta(hours=8)))
        try:
            with self.lock, tm.business_transaction(), audit_context(actor='bound-owner', platform='feishu', source_reference=request_id):
                state = tm.data.setdefault('feishu_commands', {'requests': {}, 'previews': {}})
                previous = state['requests'].get(reference)
                if previous:
                    if previous['fingerprint'] != fingerprint: return 409, {'error': 'request_conflict'}
                    if confirmation or not data['action'].endswith('.query'):
                        return 200, dict(deepcopy(previous['response']), duplicate=True, request_id=request_id)
                if confirmation:
                    preview = state['previews'].get(data['confirm'])
                    if not preview or preview['binding'] != binding: return 404, {'error': 'preview_not_found'}
                    if 'result' in preview:
                        response = {'result': deepcopy(preview['result']), 'outcome': 'saved'}
                    else:
                        stock_action = preview['action'].startswith(('stock.', 'import.'))
                        valid_date = now.isoformat() <= preview['expires'] and now.date().isoformat() == preview['date']
                        if not stock_action and (not valid_date or preview['version'] != self.command_version()):
                            return 409, {'error': 'stale_preview', 'message': '数据或日期已变化，请重新预览。'}
                        service = self.command_service(preview['action'])
                        if stock_action:
                            result = service.dispatch(preview['action'], deepcopy(preview['payload']), now,
                                operation_id=data['confirm'], binding=binding,
                                expected_version=preview['stock_version'], valid=valid_date)
                        elif preview['action'] == 'acceptance.run':
                            result = service.dispatch(preview['action'], deepcopy(preview['payload']), now, operation_id=data['confirm'])
                        else:
                            result = service.dispatch(preview['action'], deepcopy(preview['payload']), now)
                        preview['result'] = deepcopy(result)
                        response = {'result': result, 'outcome': 'saved'}
                else:
                    action, payload = data['action'], data['payload']
                    service = self.command_service(action)
                    service.validate(action, payload)
                    if action.endswith('.query'):
                        result = (service.query(action, payload, now, source_reference=request_id)
                                  if action == 'exports.query' else service.query(action, payload, now))
                        response = {'result': result, 'outcome': 'found'}
                    elif service.needs_confirmation(action, payload, now):
                        public = service.preview(action, payload, now)
                        token = uuid4().hex
                        state['previews'][token] = {'binding': binding, 'version': self.command_version(),
                            'expires': (now + timedelta(minutes=10)).isoformat(), 'date': now.date().isoformat(),
                            'action': action, 'payload': deepcopy(payload)}
                        if action.startswith(('stock.', 'import.')):
                            state['previews'][token]['stock_version'] = public['stock_version']
                        response = {'preview': public, 'preview_id': token, 'outcome': 'confirmation_required'}
                    else:
                        if action.startswith(('stock.', 'import.')):
                            result = service.dispatch(action, payload, now, operation_id='message:' + request_id,
                                binding=binding, expected_version=payload.get('version'))
                        elif action == 'exports.generate':
                            result = service.dispatch(action, payload, now, source_reference=request_id)
                        else:
                            result = service.dispatch(action, payload, now)
                        response = {'result': result, 'outcome': 'saved'}
                # Query retries read live data; retain only their receipt, not another
                # persisted copy of potentially large cross-module business tables.
                receipt = {'outcome':response['outcome']} if not confirmation and data['action'].startswith('exports.') and data['action'].endswith('.query') else deepcopy(response)
                state['requests'][reference] = {'fingerprint': fingerprint, 'response': receipt}
                return 200, dict(response, duplicate=previous is not None, request_id=request_id)
        except QueryPlanError as error:
            if not confirmation and data['action'].startswith('exports.'):
                self.exports.record_event(request_id,now,[],[],'rejected',None)
            return 400, {'error': 'query_plan_required', 'message': str(error)}
        except StockInputRequired as error:
            return 400, {'error': 'fields_required', 'fields': error.fields, 'message': '请补齐列出的业务字段后重新提交。'}
        except StockCommandConflict as error:
            return 409, {'error': str(error)}
        except StaleTaskError:
            return 409, {'error': 'stale_version'}
        except CommandModuleNotReady:
            return 503, {'error': 'module_not_ready', 'message': '此模块尚未接入，请稍后重试。'}
        except KeyError:
            return 404, {'error': 'not_found'}
        except (ValueError, TypeError, UnicodeError, OverflowError) as error:
            return 400, {'error': 'invalid_fields', **({'message': str(error)} if not confirmation and data.get('action', '').startswith('import.') else {})}
        except Exception:
            return 503, {'error': 'command_unavailable', 'message': '操作失败，请使用同一消息标识重试。'}


class FeishuHandlerMixin:
    feishu_config = None

    def handle_feishu_post(self, path):
        if path not in (self.base_path + 'api/feishu/query', self.base_path + 'api/feishu/command', self.base_path + 'api/feishu/workbook', self.base_path + 'api/feishu/artifact'):
            return False
        config = self.feishu_config
        authorization = self.headers.get('Authorization', '')
        if config is None or not hmac.compare_digest(authorization.encode(),
                ('Bearer ' + config.bridge_token).encode()):
            self.send_json({'error': 'bridge_unauthenticated'}, 401)
            return True
        if path.endswith('/workbook'):
            # Identity metadata comes from the authenticated bridge, before any attachment read.
            metadata = {key: self.headers.get(header, '') for key, header in (
                ('request_id','X-Feishu-Message-Id'), ('sender_id','X-Feishu-Sender-Id'),
                ('chat_id','X-Feishu-Chat-Id'), ('chat_type','X-Feishu-Chat-Type'))}
            if (metadata['sender_id'] != config.sender_id or metadata['chat_id'] != config.chat_id or metadata['chat_type'] != 'p2p'):
                self.send_json({'error':'bound_dm_required'}, 403)
                return True
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', metadata['request_id']):
                self.send_json({'error':'invalid_request_id'}, 400)
                return True
            try:
                size = int(self.headers.get('Content-Length','0'))
                if not 0 < size <= 4*1024*1024: raise ValueError('文件须在4MB内。')
                if self.headers.get_content_type() != 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet':
                    self.send_json({'error':'xlsx_required'},415)
                    return True
                service = self.feishu_query.command_service('import.workbook')
                result = service.upload(self.rfile.read(size), metadata['request_id'])
                status = 200
            except StockCommandConflict as error:
                status, result = 409, {'error':str(error)}
            except ValueError as error:
                status, result = 400, {'error':'invalid_workbook','message':str(error)}
            except Exception:
                status, result = 503, {'error':'upload_unavailable'}
            self.send_json(result,status)
            return True
        data = self.read_json()
        if data is None:
            return True
        if path.endswith('/artifact'):
            expected = {'request_id','sender_id','chat_id','chat_type','artifact_id'}
            if (data.get('sender_id') != config.sender_id or data.get('chat_id') != config.chat_id or data.get('chat_type') != 'p2p'):
                self.send_json({'error':'bound_dm_required'},403)
            elif set(data) != expected or not isinstance(data.get('request_id'),str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',data['request_id']):
                self.send_json({'error':'invalid_fields'},400)
            else:
                try: status,body = self.feishu_query.exports.download(data['artifact_id'],data['request_id'])
                except sqlite3.Error: status,body = 503,None
                if status != 200: self.send_json({'error':'artifact_expired_or_unavailable'},status)
                else:
                    self.send_response(200)
                    self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                    self.send_header('Content-Disposition','attachment; filename="mywellife-export.xlsx"')
                    self.send_header('Cache-Control','no-store')
                    self.send_header('Content-Length',str(len(body)))
                    self.end_headers()
                    try: self.wfile.write(body)
                    except (BrokenPipeError,ConnectionResetError): pass
            return True
        try:
            status, result = (self.feishu_query.command(data) if path.endswith('/command') else self.feishu_query.query(data))
        except sqlite3.Error:
            status, result = 503, {'error': 'receipt_unavailable', 'message': '请求记录暂不可用，请稍后重试。'}
        self.send_json(result, status)
        return True
