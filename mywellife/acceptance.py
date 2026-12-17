from html import escape
import json
from pathlib import Path
import threading
from copy import deepcopy
import hashlib
from .audit import make_event

AI_PURPOSE = "module_integration_check"
AI_SYSTEM_PROMPT = (
    "你是业务模块接入验收助手。只根据提供的验收数据确认框架模型调用成功，"
    "输出不超过 50 字的纯文本，不输出 JSON，不补充业务事实。"
)


class AcceptanceModule:
    def __init__(self, data_file=None):
        source_file = (
            Path(data_file)
            if data_file
            else Path.cwd() / "data" / "mywellife.json"
        )
        self.data_file = source_file.with_suffix(".acceptance.json")
        self.lock = threading.RLock()
        self.data = {"checks": [], "next_check_id": 1}
        if self.data_file.exists():
            self.data = json.loads(self.data_file.read_text(encoding="utf-8"))
            self.data.setdefault("checks", [])
            self.data.setdefault("next_check_id", 1)
        self.data.setdefault('audit_events', [])
        self.data.setdefault('operations', {})

    def get_frontend_page(self, path, now):
        if path != 'acceptance/': return None
        return {'title': '最小验收模块', 'sections': [
            {'title': '成功记录', 'summary': f'实际模型调用：已保存 {len(self.data["checks"])} 条成功记录',
             'items': [{'title': record['model_name'], 'emphasis': record['recorded_at'], 'link_label': '', 'detail_path': '',
                        'status': '调用成功 · ' + record['response']} for record in reversed(self.list_successful_checks())]},
            {'title':'验收改动日志', 'items':[{'title':event['operation'], 'emphasis':event['at'],
                'status':event['platform'], 'link_label':'', 'detail_path':''} for event in reversed(self.list_audit_events())]}],
            'actions': [{'key': 'ai-check', 'label': '调用模型并保存验收记录', 'model_selection': True,
                         'description': '仅发送 purpose=module_integration_check；check=login_navigation_dashboard_ai，不发送任务、目标、备注或附件。'}]}

    def handle_frontend_action(self, path, action, model_id, invoke_model, recorded_at):
        if path != 'acceptance/' or action != 'ai-check': raise ValueError()
        self.run_ai_check(invoke_model, model_id, recorded_at)

    def get_page(self, path, base_path, ai_model_options, csrf_token):
        if path != f"{base_path}acceptance/":
            return None
        return {
            "title": "最小验收模块",
            "template": "static/acceptance.html",
            "navigation": "acceptance",
            "replacements": {
                "acceptance_ai_status": (
                    f"实际模型调用：已保存 {len(self.data['checks'])} 条成功记录"
                    if self.data["checks"]
                    else "实际模型调用：待验证"
                ),
                "acceptance_ai_content": self.render_ai_content(
                    base_path, ai_model_options, csrf_token
                )
            },
        }

    def handle_post(self, path, base_path, form, invoke_model, recorded_at):
        if path != f"{base_path}acceptance/ai/":
            return None
        self.run_ai_check(invoke_model, form.get("model_id", ""), recorded_at)
        return "acceptance/"

    def render_ai_content(self, base_path, ai_model_options, csrf_token):
        records = self.list_successful_checks()
        if records:
            record_items = "".join(
                "<li>"
                "<strong>调用成功</strong>"
                f'<span class="w-100 text-break">模型：{escape(record["model_name"])}</span>'
                f'<span class="w-100 text-break">响应：{escape(record["response"])}</span>'
                f'<span class="w-100 text-break">数据范围：{escape("；".join(f"{key}={value}" for key, value in record["data_scope"].items()))}</span>'
                f'<time datetime="{escape(record["recorded_at"], quote=True)}">{escape(record["recorded_at"])}</time>'
                "</li>"
                for record in reversed(records)
            )
            record_content = f'<ul class="task-list">{record_items}</ul>'
        else:
            record_content = "<p>尚未保存模型调用成功记录。</p>"
        return (
            '<section class="card secondary-panel p-3 mb-3" aria-labelledby="acceptance-ai-title">'
            '<h2 id="acceptance-ai-title">实际模型调用</h2>'
            "<p>仅发送验收用途和检查标识，不发送任务、目标、备注或附件。</p>"
            f'<form action="{base_path}acceptance/ai/" method="post" aria-labelledby="acceptance-ai-title">'
            f'<input type="hidden" name="csrf_token" value="{csrf_token}">'
            '<div class="field"><label for="acceptance-model">本次使用的模型</label>'
            '<select class="form-select" id="acceptance-model" name="model_id" required>'
            f"{ai_model_options}</select></div>"
            '<button class="btn btn-primary" type="submit">调用模型并保存验收记录</button></form></section>'
            '<section class="card secondary-panel p-3 mb-3" aria-labelledby="acceptance-records-title">'
            '<h2 id="acceptance-records-title">成功记录</h2>'
            f"{record_content}</section>"
        )

    def get_navigation_items(self):
        return ({"key": "acceptance", "label": "最小验收模块", "path": "acceptance/"},)

    def get_dashboard_sections(self, now):
        return (
            {
                "title": "最小验收模块",
                "items": [
                    {
                        "title": "登录、导航、统计和 AI 接入验收",
                        "detail_path": "acceptance/",
                        "link_label": "打开验收模块",
                        "status": (
                            f"AI 调用成功 {len(self.data['checks'])} 次"
                            if self.data["checks"]
                            else "框架接入已就绪"
                        ),
                    }
                ],
            },
        )

    def list_successful_checks(self):
        with self.lock:
            return tuple(deepcopy(self.data["checks"]))

    def list_audit_events(self):
        with self.lock:
            return deepcopy(self.data['audit_events'])

    def run_ai_check(self, invoke_model, model_id, recorded_at, operation_id=None):
        data_scope = {"check": "login_navigation_dashboard_ai"}
        with self.lock:
            reference = hashlib.sha256(operation_id.encode()).hexdigest() if operation_id else None
            if reference in self.data['operations']:
                previous = self.data['operations'][reference]
                if previous['model_id'] != int(model_id): raise ValueError('验收操作标识已用于其他模型。')
                return deepcopy(next(r for r in self.data['checks'] if r['id'] == previous['check_id']))
            try:
                result = invoke_model(AI_PURPOSE, AI_SYSTEM_PROMPT, data_scope, model_id)
            except Exception:
                before = deepcopy(self.data)
                self.data['audit_events'].append(make_event('acceptance', 'model', str(model_id), 'failed', ['model_id']))
                try:
                    self.save()
                except BaseException:
                    self.data = before
                    raise
                raise
            before = deepcopy(self.data)
            record = {
                "id": self.data["next_check_id"],
                "status": "success",
                "model_id": result["model_id"],
                "model_name": result["model_name"],
                "response": result["content"],
                "data_scope": {
                    "purpose": AI_PURPOSE,
                    **data_scope,
                },
                "recorded_at": recorded_at,
            }
            self.data["next_check_id"] += 1
            self.data["checks"].append(record)
            self.data['audit_events'].append(make_event('acceptance','check',record['id'],'run',['status','model_id','response','data_scope']))
            if reference:
                self.data['operations'][reference] = {'model_id':int(model_id), 'check_id':record['id']}
            try:
                self.save()
            except BaseException:
                self.data = before
                raise
            return deepcopy(record)

    def save(self):
        self.data_file.parent.mkdir(parents=True, exist_ok=True)
        temporary_file = self.data_file.with_suffix(self.data_file.suffix + ".tmp")
        temporary_file.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temporary_file.replace(self.data_file)
