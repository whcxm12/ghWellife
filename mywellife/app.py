from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
from html import escape
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
import re
import secrets
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit

from .dashboard_pages import DashboardPagesMixin
from .frontend import FrontendHandlerMixin
from .task_api import TaskAPIHandlerMixin
from .task_pages import TaskPagesHandlerMixin
from .goal_pages import GoalPagesMixin
from .stock import StockModule
from .stock_http import StockHTTPMixin
from .feishu import FeishuHandlerMixin, FeishuQuery

from .ai import (
    AIModelError,
    generate_daily_summary,
    generate_goal_draft,
    generate_summary_draft,
    invoke_module_model,
)
from .task_management import (
    GOAL_KIND_LABELS,
    PROJECT_STATUS_LABELS,
    QUADRANT_LABELS,
    STATUS_LABELS,
    TaskManagement,
)

DEFAULT_BASE_PATH = "/mywellife/"
SESSION_COOKIE = "mywellife_session"
CSRF_COOKIE = "mywellife_csrf"
SESSION_LIFETIME = 8 * 60 * 60
PASSWORD_ITERATIONS = 310000
BEIJING_TIMEZONE = timezone(timedelta(hours=8))
BOOTSTRAP_PATH = "static/vendor/bootstrap-5.3.9"
STATIC_RESOURCES = {
    "static/favicon.ico": "image/vnd.microsoft.icon",
    "static/favicon.svg": "image/svg+xml",
    "static/app.css": "text/css; charset=utf-8",
    f"{BOOTSTRAP_PATH}/bootstrap.min.css": "text/css; charset=utf-8",
    f"{BOOTSTRAP_PATH}/bootstrap.csp.min.css": "text/css; charset=utf-8",
    f"{BOOTSTRAP_PATH}/bootstrap.bundle.min.js": "text/javascript; charset=utf-8",
    f"{BOOTSTRAP_PATH}/LICENSE": "text/plain; charset=utf-8",
}
STATIC_RESOURCES.update({
    f"{BOOTSTRAP_PATH}/icons/icon-{index:02}.svg": "image/svg+xml"
    for index in range(1, 20)
})
FRONTEND_RESOURCES = {
    "static/favicon.ico": STATIC_RESOURCES["static/favicon.ico"],
    "static/favicon.svg": STATIC_RESOURCES["static/favicon.svg"],
    "static/frontend-result.css": "text/css; charset=utf-8",
}
TEMPLATE_FIELD = re.compile(r"{{([a-z_]+)}}")


def run_scheduled_jobs(task_management, now=None):
    current_time = now or datetime.now(BEIJING_TIMEZONE)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=BEIJING_TIMEZONE)
    current_time = current_time.astimezone(BEIJING_TIMEZONE)
    task_management.settle_goals(current_time)
    task_management.resume_scheduled(current_time)
    task_management.generate_maintenance_tasks(current_time)
    task_management.generate_daily_plan(current_time)
    summary_date = task_management.get_due_daily_summary_date(current_time)
    if summary_date is not None:
        generate_daily_summary(task_management, summary_date, current_time)


def normalize_base_path(value):
    value = "/" + value.strip("/")
    return value if value.endswith("/") else value + "/"


class Account:
    def __init__(self, username, password):
        if not username or not password:
            raise ValueError("The deployment account requires a username and password")
        self.username = username
        self.salt = secrets.token_bytes(16)
        self.password_hash = self.hash_password(password)

    def hash_password(self, password):
        return hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            self.salt,
            PASSWORD_ITERATIONS,
        )

    def matches(self, username, password):
        username_matches = hmac.compare_digest(
            self.username.encode("utf-8"), username.encode("utf-8")
        )
        password_matches = hmac.compare_digest(
            self.password_hash, self.hash_password(password)
        )
        return username_matches and password_matches


class SessionStore:
    def __init__(self):
        self.sessions = {}
        self.lock = threading.Lock()

    def create(self):
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions[token] = time.monotonic() + SESSION_LIFETIME
        return token

    def remove(self, token):
        with self.lock:
            self.sessions.pop(token, None)

    def contains(self, token):
        if not token:
            return False
        with self.lock:
            expires_at = self.sessions.get(token)
            if expires_at is None:
                return False
            if expires_at <= time.monotonic():
                del self.sessions[token]
                return False
            return True


class AppRequestHandler(StockHTTPMixin, FeishuHandlerMixin, DashboardPagesMixin, GoalPagesMixin, FrontendHandlerMixin, TaskAPIHandlerMixin, TaskPagesHandlerMixin, BaseHTTPRequestHandler):
    base_path = DEFAULT_BASE_PATH
    account = None
    sessions = None
    task_management = None
    business_modules = ()
    secure_cookie = False
    now = None

    def log_request(self, code='-', size='-'):
        # Request targets can contain private search terms and temporary identifiers.
        method = self.command if self.command in ('GET', 'HEAD', 'POST', 'OPTIONS') else 'OTHER'
        status = int(code) if isinstance(code, int) else '-'
        sys.stderr.write(f'[{self.log_date_time_string()}] {method} {status}\n')

    def log_message(self, format, *args):
        # BaseHTTPRequestHandler also logs malformed request lines verbatim.
        sys.stderr.write(f'[{self.log_date_time_string()}] HTTP diagnostic\n')

    def do_GET(self):
        self.respond(include_body=True)

    def do_HEAD(self):
        self.respond(include_body=False)

    def do_POST(self):
        path = urlsplit(self.path).path
        if self.dispatch_api_post(path):
            return
        if path.startswith(self.base_path + "api/"):
            self.send_json({"error": "接口不存在。"}, 404)
            return
        target = self.old_form_destination(path)
        if target is None:
            self.send_frontend_result(404, True)
        else:
            self.send_frontend_result(410, True, target)

    def dispatch_api_post(self, path):
        return (
            self.handle_stock_post(path)
            or self.handle_feishu_post(path)
            or self.handle_dashboard_pages_post(path)
            or self.handle_frontend_post(path)
            or self.handle_task_api_post(path)
            or self.handle_task_pages_post(path)
            or self.handle_goal_pages_post(path)
        )

    def legacy_post(self):
        path = urlsplit(self.path).path
        if self.dispatch_api_post(path):
            return
        if path == f"{self.base_path}login/":
            self.handle_login()
            return
        if not self.is_signed_in():
            self.send_error(403)
            return

        form = self.read_form()
        if form is None or not self.has_valid_csrf(form):
            if form is not None:
                self.send_error(403)
            return

        for module in self.business_modules:
            handle_post = getattr(module, "handle_post", None)
            if handle_post is None:
                continue
            try:
                redirect_path = handle_post(
                    path,
                    self.base_path,
                    form,
                    self.invoke_module_ai,
                    (self.now or datetime.now(BEIJING_TIMEZONE)).isoformat(),
                )
            except AIModelError:
                self.send_error(502)
                return
            if redirect_path is not None:
                self.redirect(f"{self.base_path}{redirect_path}")
                return

        if path == f"{self.base_path}ideas/":
            try:
                self.task_management.create_idea(form.get("text", ""))
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}tasks/")
            return

        if path == f"{self.base_path}settings/ai/":
            try:
                self.task_management.save_ai_model(
                    form.get("name", ""),
                    form.get("base_url", ""),
                    form.get("api_key", ""),
                    form.get("model", ""),
                    form.get("auto_summary_allowed") == "true",
                )
            except ValueError:
                self.send_ai_settings_page(True, error="配置未保存：请检查必填项、接口地址及大于零的调用顺序。密钥不会回显，请重新填写新增密钥；已有密钥留空保持不变。", status=400)
                return
            self.redirect(f"{self.base_path}settings/ai/")
            return

        ai_settings_prefix = f"{self.base_path}settings/ai/"
        if path.startswith(ai_settings_prefix) and path.endswith("/"):
            try:
                model_id = int(path[len(ai_settings_prefix) : -1])
                self.task_management.update_ai_model(
                    model_id,
                    form.get("name", ""),
                    form.get("base_url", ""),
                    form.get("api_key", ""),
                    form.get("model", ""),
                    form.get("auto_summary_allowed") == "true",
                    form.get("sort_order", ""),
                )
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_ai_settings_page(True, error="配置未保存：请检查必填项、接口地址及大于零的调用顺序。密钥不会回显，请重新填写新增密钥；已有密钥留空保持不变。", status=400)
                return
            self.redirect(f"{self.base_path}settings/ai/")
            return

        daily_plan_task_prefix = f"{self.base_path}daily-plan/tasks/"
        for action in ("add", "remove", "complete", "undo"):
            suffix = f"/{action}/"
            if path.startswith(daily_plan_task_prefix) and path.endswith(suffix):
                now = self.now or datetime.now(BEIJING_TIMEZONE)
                plan_date = now.astimezone(BEIJING_TIMEZONE).date().isoformat()
                try:
                    task_id = int(path[len(daily_plan_task_prefix) : -len(suffix)])
                    if form.get('plan_date') != plan_date:
                        raise ValueError('Stale plan date')
                    if action in ('complete', 'undo'):
                        task = self.task_management.get_task(task_id)
                        rule = self.task_management.get_maintenance_rule(task['maintenance_rule_id']) if task.get('maintenance_rule_id') else None
                        if action == 'complete' and rule and rule['frequency'] == 'completion_based' and form.get('confirmed') != 'yes':
                            version = form.get('version', '')
                            if version != self.task_management.daily_plan_task_version(task_id):
                                raise ValueError('Stale task')
                            next_due = (now.astimezone(BEIJING_TIMEZONE).date() + timedelta(days=rule['interval_days'])).isoformat()
                            self.send_app_page(True, '确认维护任务完成', 'static/daily_plan_confirm.html', 'daily_plan', {
                                'task_title': escape(task['title']), 'task_id': task_id,
                                'plan_date': plan_date, 'version': escape(version),
                                'interval': rule['interval_days'], 'next_due': next_due,
                            })
                            return
                    self.task_management.act_on_daily_plan_task(
                        form.get('plan_date', ''), task_id, action,
                        form.get('version', ''), now.astimezone(BEIJING_TIMEZONE),
                    )
                except KeyError:
                    self.send_error(404)
                    return
                except ValueError:
                    self.send_daily_plan_page(
                        True, now, plan_date, status=400,
                        error="今日计划已变化，无法执行该操作。请查看当前任务列表。",
                    )
                    return
                self.redirect(f"{self.base_path}daily-plan/")
                return

        if path == f"{self.base_path}daily-plan/settings/":
            try:
                self.task_management.save_daily_plan_settings(
                    form.get("daily_plan_limit", ""),
                    form.get("big_rock_limit", ""),
                    form.get("generation_time", ""),
                )
            except ValueError:
                now = self.now or datetime.now(BEIJING_TIMEZONE)
                plan_date = now.astimezone(BEIJING_TIMEZONE).date().isoformat()
                self.send_daily_plan_page(
                    True, now, plan_date, status=400,
                    error="请输入有效的生成时点。每日件数至少为 1，大石头件数应在 0 和每日件数之间。",
                    settings_form=form,
                )
                return
            self.redirect(f"{self.base_path}daily-plan/")
            return

        if path == f"{self.base_path}settings/urgency-threshold/":
            try:
                self.task_management.set_urgency_threshold(
                    form.get("urgency_threshold_hours", "")
                )
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}tasks/")
            return

        if path == f"{self.base_path}maintenance-rules/completion-based/":
            try:
                self.task_management.create_completion_maintenance_rule(
                    form.get("title", ""),
                    form.get("first_due_date", ""),
                    form.get("interval_days", ""),
                    form.get("lead_days", ""),
                )
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}tasks/")
            return

        if path == f"{self.base_path}maintenance-rules/":
            try:
                self.task_management.create_maintenance_rule(
                    form.get("title", ""),
                    form.get("day_of_month", ""),
                    form.get("lead_days", ""),
                )
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}tasks/")
            return

        maintenance_prefix = f"{self.base_path}maintenance-rules/"
        if path.startswith(maintenance_prefix) and path.endswith("/settings/"):
            try:
                rule_id = int(path[len(maintenance_prefix) : -len("/settings/")])
                self.task_management.update_maintenance_rule(
                    rule_id,
                    form.get("title", ""),
                    form.get("lead_days", ""),
                    day_of_month=form.get("day_of_month"),
                    first_due_date=form.get("first_due_date"),
                    interval_days=form.get("interval_days"),
                )
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}maintenance-rules/{rule_id}/")
            return

        if path.startswith(maintenance_prefix) and path.endswith("/pause/"):
            try:
                rule_id = int(path[len(maintenance_prefix) : -len("/pause/")])
                self.task_management.pause_completion_maintenance_rule(rule_id)
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}maintenance-rules/{rule_id}/")
            return

        if path.startswith(maintenance_prefix) and path.endswith("/next-due-date/"):
            try:
                rule_id = int(path[len(maintenance_prefix) : -len("/next-due-date/")])
                self.task_management.set_completion_maintenance_next_due_date(
                    rule_id, form.get("next_due_date", "")
                )
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}maintenance-rules/{rule_id}/")
            return

        project_prefix = f"{self.base_path}projects/"
        if path.startswith(project_prefix) and path.endswith("/reopen/"):
            try:
                project_id = int(path[len(project_prefix) : -len("/reopen/")])
                self.task_management.reopen_project(project_id)
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}projects/{project_id}/")
            return

        if path.startswith(project_prefix) and path.endswith("/complete/"):
            try:
                project_id = int(path[len(project_prefix) : -len("/complete/")])
                self.task_management.complete_project(
                    project_id, form.get("expected_outcome_achieved") == "true",
                    (self.now or datetime.now(BEIJING_TIMEZONE)).isoformat(),
                )
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}projects/{project_id}/")
            return

        if path.startswith(project_prefix) and path.endswith("/tasks/"):
            try:
                project_id = int(path[len(project_prefix) : -len("/tasks/")])
                self.task_management.create_project_task(
                    project_id,
                    form.get("title", ""),
                    (self.now or datetime.now(BEIJING_TIMEZONE)).isoformat(),
                )
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}projects/{project_id}/")
            return

        goal_prefix = f"{self.base_path}goals/"
        if path == f"{goal_prefix}draft/":
            try:
                generate_goal_draft(
                    self.task_management,
                    form.get("period_type", ""),
                    form.get("draft_period", ""),
                    form.get("guidance", ""),
                    form.get("include_notes") == "true",
                    form.get("notes", ""),
                    form.get("include_attachments") == "true",
                    form.get("attachment_text", ""),
                    form.get("model_id", ""),
                )
            except (ValueError, KeyError):
                self.send_error(400)
                return
            except AIModelError:
                self.send_error(502)
                return
            self.redirect(f"{goal_prefix}draft/")
            return

        if path == f"{goal_prefix}draft/confirm/":
            try:
                goal = self.task_management.confirm_goal_draft(
                    (self.now or datetime.now(BEIJING_TIMEZONE)).isoformat()
                )
            except (ValueError, KeyError):
                self.send_error(400)
                return
            self.redirect(f"{goal_prefix}{goal['id']}/")
            return

        if path.startswith(goal_prefix) and path.endswith("/tasks/"):
            try:
                goal_id = int(path[len(goal_prefix) : -len("/tasks/")])
                task_id = int(form.get("task_id", ""))
                self.task_management.add_task_to_goal(goal_id, task_id)
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}goals/{goal_id}/")
            return

        if path.startswith(goal_prefix) and path.endswith("/progress/"):
            try:
                goal_id = int(path[len(goal_prefix) : -len("/progress/")])
                self.task_management.save_goal_progress(
                    goal_id,
                    form.get("actual_value", ""),
                    form.get("achieved") == "true",
                    (self.now or datetime.now(BEIJING_TIMEZONE)).isoformat(),
                )
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}goals/{goal_id}/")
            return

        if path in (f"{self.base_path}goals/week/", f"{self.base_path}goals/month/"):
            period_type = "week" if path.endswith("/week/") else "month"
            try:
                goal = self.task_management.create_goal(
                    period_type,
                    form.get("period", ""),
                    form.get("title", ""),
                    form.get("completion_criterion", ""),
                    form.get("kind", ""),
                    form.get("target_value", ""),
                    form.get("monthly_goal_id", ""),
                )
            except (ValueError, KeyError):
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}goals/{goal['id']}/")
            return

        summary_prefix = f"{self.base_path}summaries/"
        if path == f"{summary_prefix}settings/":
            try:
                self.task_management.save_daily_summary_generation_time(
                    form.get("generation_time", "")
                )
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{summary_prefix}")
            return

        if path.startswith(summary_prefix) and path.endswith("/draft/"):
            summary_date = path[len(summary_prefix) : -len("/draft/")]
            try:
                date.fromisoformat(summary_date)
                draft_content, draft_model_name = generate_summary_draft(
                    self.task_management, summary_date, form.get("model_id", "")
                )
            except (ValueError, KeyError):
                self.send_error(400)
                return
            except AIModelError:
                self.send_error(502)
                return
            self.send_summary_page(
                True, summary_date, draft_content, draft_model_name
            )
            return

        if path.startswith(summary_prefix) and path.endswith("/"):
            summary_date = path[len(summary_prefix) : -1]
            try:
                date.fromisoformat(summary_date)
                self.task_management.save_summary(
                    summary_date, form.get("content", "")
                )
            except ValueError:
                try:
                    date.fromisoformat(summary_date)
                except ValueError:
                    self.send_error(400)
                    return
                self.send_summary_page(
                    True, summary_date, submitted_content=form.get("content", ""),
                    error="总结最多 2000 字，请精简后保存。", status=400,
                )
                return
            self.redirect(path)
            return

        task_prefix = f"{self.base_path}tasks/"
        if path.startswith(task_prefix) and path.endswith("/delete/"):
            try:
                task_id = int(path[len(task_prefix) : -len("/delete/")])
                self.task_management.delete_task(
                    task_id,
                    (self.now or datetime.now(BEIJING_TIMEZONE)).isoformat(),
                )
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}tasks/")
            return

        if path.startswith(task_prefix) and path.endswith("/restore/"):
            try:
                task_id = int(path[len(task_prefix) : -len("/restore/")])
                self.task_management.restore_task(task_id)
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}tasks/{task_id}/")
            return

        if path.startswith(task_prefix) and path.endswith("/next-action/"):
            try:
                task_id = int(path[len(task_prefix) : -len("/next-action/")])
                self.task_management.save_task_next_action(
                    task_id, form.get("next_action", "")
                )
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}tasks/{task_id}/")
            return

        if path.startswith(task_prefix) and path.endswith("/priority-override/"):
            try:
                task_id = int(path[len(task_prefix) : -len("/priority-override/")])
                self.task_management.save_task_priority_override(
                    task_id, form.get("priority_override", "")
                )
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}tasks/{task_id}/")
            return

        if path.startswith(task_prefix) and path.endswith("/priority-inputs/"):
            try:
                task_id = int(path[len(task_prefix) : -len("/priority-inputs/")])
                self.task_management.save_task_priority_inputs(
                    task_id,
                    form.get("value_basis", ""),
                    form.get("immediate_response") == "true",
                )
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}tasks/{task_id}/")
            return

        if path.startswith(task_prefix) and path.endswith("/planned-date/"):
            try:
                task_id = int(path[len(task_prefix) : -len("/planned-date/")])
                self.task_management.set_task_planned_date(
                    task_id, form.get("planned_date", "")
                )
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}tasks/{task_id}/")
            return

        if path.startswith(task_prefix) and path.endswith("/due-at/"):
            try:
                task_id = int(path[len(task_prefix) : -len("/due-at/")])
                self.task_management.set_task_due_at(task_id, form.get("due_at", ""))
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}tasks/{task_id}/")
            return

        if path.startswith(task_prefix) and path.endswith("/status/"):
            try:
                task_id = int(path[len(task_prefix) : -len("/status/")])
                self.task_management.set_task_status(
                    task_id,
                    form.get("status", ""),
                    (self.now or datetime.now(BEIJING_TIMEZONE)).isoformat(),
                )
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}tasks/{task_id}/")
            return

        idea_prefix = f"{self.base_path}ideas/"
        if path.startswith(idea_prefix) and path.endswith("/create-project/"):
            try:
                idea_id = int(path[len(idea_prefix) : -len("/create-project/")])
                project = self.task_management.create_project_from_idea(
                    idea_id,
                    form.get("title", ""),
                    form.get("purpose", ""),
                    form.get("expected_outcome", ""),
                )
            except KeyError:
                self.send_error(404)
                return
            except ValueError:
                self.send_error(400)
                return
            self.redirect(f"{self.base_path}projects/{project['id']}/")
            return

        if path.startswith(idea_prefix) and path.endswith("/create-task/"):
            try:
                idea_id = int(path[len(idea_prefix) : -len("/create-task/")])
                task = self.task_management.create_task_from_idea(
                    idea_id, (self.now or datetime.now(BEIJING_TIMEZONE)).isoformat()
                )
            except (ValueError, KeyError):
                self.send_error(404)
                return
            self.redirect(f"{self.base_path}tasks/{task['id']}/")
            return

        self.send_error(404)

    def handle_login(self):
        form = self.read_form()
        if form is None:
            return
        if not self.has_valid_csrf(form):
            self.send_error(403)
            return

        if self.account.matches(form.get("username", ""), form.get("password", "")):
            session_token = self.sessions.create()
            csrf_token = secrets.token_urlsafe(32)
            self.redirect(
                f"{self.base_path}daily-plan/",
                cookies=[
                    self.make_cookie(SESSION_COOKIE, session_token, SESSION_LIFETIME),
                    self.make_cookie(CSRF_COOKIE, csrf_token, SESSION_LIFETIME),
                ],
            )
            return

        self.send_login(include_body=True, status=401, error="账户名或密码不正确，请重试。")

    def has_valid_csrf(self, form):
        cookie_token = self.get_cookie(CSRF_COOKIE)
        form_token = form.get("csrf_token", "")
        return bool(cookie_token) and hmac.compare_digest(cookie_token, form_token)

    def read_form(self):
        content_length = int(self.headers.get("Content-Length", "0"))
        if content_length <= 0 or content_length > 4096:
            self.send_error(400)
            return None
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            self.send_error(415)
            return None
        values = parse_qs(
            self.rfile.read(content_length).decode("utf-8"),
            keep_blank_values=True,
            max_num_fields=10,
        )
        return {name: value[0] for name, value in values.items()}

    def get_cookie(self, name):
        cookies = SimpleCookie(self.headers.get("Cookie", ""))
        morsel = cookies.get(name)
        return morsel.value if morsel else None

    def is_signed_in(self):
        return self.sessions.contains(self.get_cookie(SESSION_COOKIE))

    def respond(self, include_body):
        path = urlsplit(self.path).path
        if self.dispatch_api_get(path, include_body) or self.handle_frontend_get(path, include_body):
            return
        if path.startswith(self.base_path + "api/"):
            self.send_json({"error": "接口不存在。"}, 404, include_body=include_body)
            return
        resource = "static/favicon.ico" if path == "/favicon.ico" else path.removeprefix(self.base_path)
        if resource in FRONTEND_RESOURCES and (path == "/favicon.ico" or path.startswith(self.base_path)):
            self.send_resource(resource, FRONTEND_RESOURCES[resource], include_body)
            return
        target = self.old_page_destination(path)
        if target is not None:
            self.redirect(self.frontend_page_destination(target))
            return
        self.send_frontend_result(404, include_body)

    def dispatch_api_get(self, path, include_body):
        return (
            self.handle_stock_get(path, include_body)
            or self.handle_dashboard_pages_get(path, include_body)
            or self.handle_task_api_get(path, include_body)
            or self.handle_task_pages_get(path, include_body)
            or self.handle_goal_pages_get(path, include_body)
        )

    def legacy_respond(self, include_body):
        path = urlsplit(self.path).path
        if self.handle_dashboard_pages_get(path, include_body) or self.handle_frontend_get(path, include_body) or self.handle_task_api_get(path, include_body) or self.handle_task_pages_get(path, include_body) or self.handle_goal_pages_get(path, include_body):
            return
        if path == "/favicon.ico":
            self.send_resource("static/favicon.ico", STATIC_RESOURCES["static/favicon.ico"], include_body)
            return
        if path == self.base_path.rstrip("/"):
            self.redirect(self.base_path)
            return

        resource = path.removeprefix(self.base_path)
        if path.startswith(self.base_path) and resource in STATIC_RESOURCES:
            self.send_resource(resource, STATIC_RESOURCES[resource], include_body)
            return

        signed_in = self.is_signed_in()
        if path == f"{self.base_path}login/":
            if signed_in:
                self.redirect(f"{self.base_path}daily-plan/")
            else:
                self.send_login(include_body)
            return

        for module in self.business_modules:
            get_page = getattr(module, "get_page", None)
            if get_page is None:
                continue
            page = get_page(
                path,
                self.base_path,
                self.render_ai_model_options(),
                self.get_cookie(CSRF_COOKIE) or "",
            )
            if page is None:
                continue
            if not signed_in:
                self.redirect(f"{self.base_path}login/")
                return
            self.send_app_page(
                include_body,
                page["title"],
                page["template"],
                page["navigation"],
                replacements=page["replacements"],
            )
            return

        if path == f"{self.base_path}settings/ai/":
            if not signed_in:
                self.redirect(f"{self.base_path}login/")
                return
            self.send_ai_settings_page(include_body)
            return

        if path == f"{self.base_path}daily-plan/":
            if not signed_in:
                self.redirect(f"{self.base_path}login/")
                return
            now = self.now or datetime.now(BEIJING_TIMEZONE)
            now = now.astimezone(BEIJING_TIMEZONE)
            today = now.date().isoformat()
            query = parse_qs(urlsplit(self.path).query)
            plan_date = query.get("date", [today])[0]
            try:
                parsed_date = date.fromisoformat(plan_date)
                if parsed_date.isoformat() != plan_date:
                    raise ValueError("Invalid daily plan date")
            except ValueError:
                self.send_error(400)
                return
            self.send_daily_plan_page(include_body, now, plan_date)
            return

        if path == f"{self.base_path}tasks/":
            if signed_in:
                ideas = self.render_ideas()
                self.send_app_page(
                    include_body,
                    "任务管理",
                    "static/tasks.html",
                    "tasks",
                    replacements={
                        "ideas": ideas,
                        "tasks": self.render_tasks(),
                        "projects": self.render_projects(),
                        "maintenance_rules": self.render_maintenance_rules(),
                        "urgency_threshold_hours": str(
                            self.task_management.get_urgency_threshold()
                        ),
                        "due_tasks": self.render_due_tasks(),
                        "overdue_tasks": self.render_due_tasks(overdue_only=True),
                        "schedule_conflicts": self.render_schedule_conflicts(),
                        "recycle_bin": self.render_recycle_bin(),
                    },
                )
            else:
                self.redirect(f"{self.base_path}login/")
            return

        idea_prefix = f"{self.base_path}ideas/"
        if path.startswith(idea_prefix) and path.endswith("/new-project/"):
            if not signed_in:
                self.redirect(f"{self.base_path}login/")
                return
            try:
                idea_id = int(path[len(idea_prefix) : -len("/new-project/")])
                idea = self.task_management.get_idea(idea_id)
            except (ValueError, KeyError):
                self.send_error(404)
                return
            self.send_app_page(
                include_body,
                "从想法创建项目",
                "static/project_new.html",
                "tasks",
                replacements={
                    "idea_id": str(idea["id"]),
                    "idea_text": escape(idea["text"]),
                    "title": escape(idea["text"], quote=True),
                },
            )
            return

        project_prefix = f"{self.base_path}projects/"
        if path.startswith(project_prefix) and path.endswith("/"):
            if not signed_in:
                self.redirect(f"{self.base_path}login/")
                return
            try:
                project_id = int(path[len(project_prefix) : -1])
                project = self.task_management.get_project(project_id)
                idea = self.task_management.get_idea(project["source_idea_id"])
            except (ValueError, KeyError):
                self.send_error(404)
                return
            tasks = self.task_management.list_project_tasks(project["id"])
            completed_task_count, task_count = (
                self.task_management.get_project_task_counts(project["id"])
            )
            self.send_app_page(
                include_body,
                escape(project["title"]),
                "static/project_detail.html",
                "tasks",
                replacements={
                    "project_id": str(project["id"]),
                    "source_idea": escape(idea["text"]),
                    "purpose": escape(project["purpose"]),
                    "expected_outcome": escape(project["expected_outcome"]),
                    "project_status": PROJECT_STATUS_LABELS[project["status"]],
                    "completed_task_count": str(completed_task_count),
                    "task_count": str(task_count),
                    "project_tasks": self.render_project_tasks(tasks),
                },
            )
            return

        maintenance_prefix = f"{self.base_path}maintenance-rules/"
        if path.startswith(maintenance_prefix) and path.endswith("/"):
            if not signed_in:
                self.redirect(f"{self.base_path}login/")
                return
            try:
                rule_id = int(path[len(maintenance_prefix) : -1])
                rule = self.task_management.get_maintenance_rule(rule_id)
            except (ValueError, KeyError):
                self.send_error(404)
                return
            tasks = self.task_management.list_maintenance_tasks(rule_id)
            self.send_app_page(
                include_body,
                escape(rule["title"]),
                "static/maintenance_rule_detail.html",
                "tasks",
                replacements={
                    "title": escape(rule["title"]),
                    "schedule_label": (
                        "完成后计周期"
                        if rule.get("frequency") == "completion_based"
                        else "固定日历周期"
                    ),
                    "calendar_rule": (
                        f'首次到期：{rule["first_due_date"]}；完成后间隔 {rule["interval_days"]} 天'
                        if rule.get("frequency") == "completion_based"
                        else f'每周 {rule["weekdays"]}' if rule.get("frequency") == "weekly"
                        else self.calendar_label(rule)
                    ),
                    "lead_days": str(rule["lead_days"]),
                    "rule_settings": self.render_maintenance_rule_settings(rule),
                    "completion_rule_controls": self.render_completion_rule_controls(
                        rule
                    ),
                    "maintenance_tasks": self.render_maintenance_tasks(tasks),
                },
            )
            return

        task_prefix = f"{self.base_path}tasks/"
        if path.startswith(task_prefix) and path.endswith("/"):
            if not signed_in:
                self.redirect(f"{self.base_path}login/")
                return
            try:
                task_id = int(path[len(task_prefix) : -1])
                task = self.task_management.get_task(task_id)
                idea = (
                    self.task_management.get_idea(task["source_idea_id"])
                    if task.get("source_idea_id") is not None
                    else None
                )
                maintenance_rule = (
                    self.task_management.get_maintenance_rule(
                        task["maintenance_rule_id"]
                    )
                    if task.get("maintenance_rule_id") is not None
                    else None
                )
            except (ValueError, KeyError):
                self.send_error(404)
                return
            now = self.now or datetime.now(BEIJING_TIMEZONE)
            if now.tzinfo is not None:
                now = now.astimezone(BEIJING_TIMEZONE)
            priority = self.task_management.get_task_priority(task, now)
            source_context = ""
            if idea is not None:
                source_context = f'<p>来源想法：<span>{escape(idea["text"])}</span></p>'
            elif maintenance_rule is not None:
                schedule = (
                    f'首次到期 {maintenance_rule["first_due_date"]}，'
                    f'完成后间隔 {maintenance_rule["interval_days"]} 天'
                    if maintenance_rule.get("frequency") == "completion_based"
                    else f'每周 {maintenance_rule["weekdays"]}' if maintenance_rule.get("frequency") == "weekly"
                    else self.calendar_label(maintenance_rule)
                )
                source_context = (
                    "<p>维护规则："
                    f'<a href="{self.base_path}maintenance-rules/{maintenance_rule["id"]}/">'
                    f'{escape(maintenance_rule["title"])}</a>'
                    f'（{schedule}，提前 {maintenance_rule["lead_days"]} 天）</p>'
                )
            self.send_app_page(
                include_body,
                escape(task["title"]),
                "static/task_detail.html",
                "tasks",
                replacements={
                    "title": escape(task["title"]),
                    "task_id": str(task["id"]),
                    "status": STATUS_LABELS[task["status"]],
                    "status_options": self.render_status_options(task),
                    "priority_label": priority["label"],
                    "priority_reasons": self.render_priority_reasons(priority),
                    "priority_override_options": self.render_priority_override_options(
                        task
                    ),
                    "value_basis": escape(task.get("value_basis", "")),
                    "next_action": escape(task.get("next_action", "")),
                    "immediate_checked": (
                        " checked" if task.get("immediate_response") else ""
                    ),
                    "planned_date": escape(task.get("planned_date", ""), quote=True),
                    "due_at": escape(task.get("due_at", ""), quote=True),
                    "schedule_conflict": (
                        '<p class="form-error" role="alert">计划执行日晚于到期时间，请调整日期。</p>'
                        if self.task_management.has_schedule_conflict(task)
                        else ""
                    ),
                    "source_context": source_context,
                },
            )
            return

        if path == f"{self.base_path}goals/":
            if not signed_in:
                self.redirect(f"{self.base_path}login/")
                return
            now = self.now or datetime.now(BEIJING_TIMEZONE)
            self.send_app_page(
                include_body,
                "目标管理",
                "static/goals.html",
                "goals",
                replacements={
                    **self.task_management.get_goal_period_context(now),
                    "weekly_goals": self.render_goal_list("week"),
                    "monthly_goals": self.render_goal_list("month"),
                    "monthly_goal_options": self.render_monthly_goal_options(),
                    "ai_model_status": (
                        "已配置模型，可生成草稿。"
                        if self.task_management.get_ai_model()
                        else "请先在模型设置中保存一个模型配置。"
                    ),
                    "ai_model_options": self.render_ai_model_options(),
                },
            )
            return

        goal_prefix = f"{self.base_path}goals/"
        if path == f"{goal_prefix}draft/":
            if not signed_in:
                self.redirect(f"{self.base_path}login/")
                return
            draft = self.task_management.get_goal_draft()
            if draft is None:
                self.send_error(404)
                return
            if draft.get("status") == "confirmed":
                self.redirect(f"{goal_prefix}{draft['goal_id']}/")
                return
            self.send_app_page(
                include_body,
                "目标草稿",
                "static/goal_draft.html",
                "goals",
                replacements={
                    "model_name": escape(draft["model_name"]),
                    "period_type": "周目标" if draft["period_type"] == "week" else "月目标",
                    "period": escape(draft["period"]),
                    "title": escape(draft["title"]),
                    "completion_criterion": escape(draft["completion_criterion"]),
                    "kind": GOAL_KIND_LABELS[draft["kind"]],
                    "target_value": escape(draft["target_value"] or "不适用"),
                    "proposed_actions": self.render_goal_draft_actions(draft),
                },
            )
            return

        if path.startswith(goal_prefix) and path.endswith("/"):
            if not signed_in:
                self.redirect(f"{self.base_path}login/")
                return
            try:
                goal_id = int(path[len(goal_prefix) : -1])
                goal = self.task_management.get_goal(goal_id)
            except (ValueError, KeyError):
                self.send_error(404)
                return
            monthly_goal_row = ""
            if goal["period_type"] == "week":
                monthly_goal = "未关联月目标"
                if goal["monthly_goal_id"] is not None:
                    linked_goal = self.task_management.get_goal(goal["monthly_goal_id"])
                    monthly_goal = (
                        f'<a href="{self.base_path}goals/{linked_goal["id"]}/">'
                        f'{escape(linked_goal["title"])}</a>'
                    )
                monthly_goal_row = f"<p>关联月目标：{monthly_goal}</p>"
            self.send_app_page(
                include_body,
                escape(goal["title"]),
                "static/goal_detail.html",
                "goals",
                replacements={
                    "goal_id": str(goal["id"]),
                    "period_type": {"year":"年", "quarter":"季", "month":"月", "week":"周", "day":"日"}[goal["period_type"]] + "目标",
                    "period": escape(goal["period"]),
                    "completion_criterion": escape(goal["completion_criterion"]),
                    "kind": GOAL_KIND_LABELS[goal["kind"]],
                    "target_value": escape(goal["target_value"] or "不适用"),
                    "progress_summary": self.render_goal_progress_summary(goal),
                    "progress_form": self.render_goal_progress_form(goal),
                    "goal_tasks": self.render_goal_tasks(goal),
                    "task_options": self.render_task_options(),
                    "monthly_goal_row": monthly_goal_row,
                },
            )
            return

        summary_prefix = f"{self.base_path}summaries/"
        if path == summary_prefix:
            if not signed_in:
                self.redirect(f"{self.base_path}login/")
                return
            requested_date = parse_qs(urlsplit(self.path).query).get("date", [""])[0]
            try:
                selected_date = (
                    date.fromisoformat(requested_date)
                    if requested_date
                    else (
                        self.now.date()
                        if self.now is not None
                        else datetime.now(BEIJING_TIMEZONE).date()
                    )
                )
            except ValueError:
                self.send_error(404)
                return
            self.redirect(f"{summary_prefix}{selected_date.isoformat()}/")
            return

        if path.startswith(summary_prefix) and path.endswith("/"):
            if not signed_in:
                self.redirect(f"{self.base_path}login/")
                return
            summary_date = path[len(summary_prefix) : -1]
            try:
                date.fromisoformat(summary_date)
            except ValueError:
                self.send_error(404)
                return
            self.send_summary_page(include_body, summary_date)
            return

        if path == self.base_path:
            if signed_in:
                now = self.now or datetime.now(BEIJING_TIMEZONE)
                sections = []
                for module in self.business_modules:
                    sections.extend(module.get_dashboard_sections(now))
                self.send_app_page(
                    include_body,
                    "统计页",
                    "static/dashboard.html",
                    "dashboard",
                    replacements={
                        "dashboard_content": self.render_dashboard_sections(sections)
                    },
                )
            else:
                self.redirect(f"{self.base_path}login/")
            return

        self.send_error(404)

    def send_summary_page(
        self, include_body, summary_date, draft_content=None, draft_model_name=None,
        *, submitted_content=None, error="", status=200,
    ):
        draft_status = ""
        if draft_content is not None:
            draft_status = (
                f'<p>由模型 {escape(draft_model_name)} 生成的草稿尚未保存；'
                "本人保存后才采用。</p>"
            )
        summary_state = self.task_management.get_summary_state(summary_date)
        content = (
            self.task_management.get_summary(summary_date)
            if draft_content is None
            else draft_content
        )
        if submitted_content is not None:
            content = submitted_content
        self.send_app_page(
            include_body,
            f"每日总结 {summary_date}",
            "static/summary.html",
            "summaries",
            replacements={
                "date": summary_date,
                "generation_time": self.task_management.get_daily_summary_generation_time(),
                "summary_status": self.render_summary_status(
                    summary_date, summary_state
                ),
                "draft_status": draft_status,
                "ai_model_options": self.render_ai_model_options(),
                "summary_content": escape(content),
                "summary_error": escape(error),
            },
            status=status,
        )

    def invoke_module_ai(self, purpose, system_prompt, data, model_id):
        return invoke_module_model(
            self.task_management, purpose, system_prompt, data, model_id
        )

    def render_module_navigation(self, current_navigation):
        items = [{"key": "dashboard", "label": "统计页", "path": ""}]
        for module in self.business_modules:
            get_navigation_items = getattr(module, "get_navigation_items", None)
            if get_navigation_items is not None:
                items.extend(get_navigation_items())
        items.append({"key": "settings", "label": "模型设置", "path": "settings/ai/"})
        return "".join(
            self.render_navigation_item(item, current_navigation) for item in items
        )

    def render_navigation_item(self, item, current_navigation):
        children = item.get("children", ())
        label = escape(item["label"])
        if any(child["key"] == current_navigation for child in children):
            links = "".join(
                self.render_navigation_item(child, current_navigation) for child in children
            )
            return (
                f'<li><span class="nav-link active module-label">{label}</span>'
                f'<ul class="list-unstyled module-sections">{links}</ul></li>'
            )
        current = ' aria-current="page"' if current_navigation == item["key"] else ""
        return (
            f'<li><a class="nav-link" href="{self.base_path}{escape(item["path"], quote=True)}"'
            f'{current}>{label}</a></li>'
        )

    def render_dashboard_sections(self, sections):
        rendered_sections = []
        for index, section in enumerate(sections):
            heading_id = f"dashboard-section-{index}"
            items = "".join(
                "<li>"
                f'<span>{escape(item["title"])}</span>'
                f'<a href="{self.base_path}{escape(item["detail_path"], quote=True)}">'
                f'{escape(item["link_label"])}</a>'
                + (
                    f'<span>{escape(item["status"])}</span>'
                    if item.get("status")
                    else ""
                )
                + (
                    f'<strong>{escape(item["emphasis"])}</strong>'
                    if item.get("emphasis")
                    else ""
                )
                + "</li>"
                for item in section["items"]
            )
            summary = (
                f'<p>{escape(section["summary"])}</p>'
                if section.get("summary")
                else ""
            )
            rendered_sections.append(
                f'<section class="card secondary-panel p-3 mb-3" aria-labelledby="{heading_id}">'
                f'<h2 id="{heading_id}">{escape(section["title"])}</h2>'
                f'{summary}<ul class="task-list">{items}</ul></section>'
            )
        return "".join(rendered_sections)

    def render_ai_model_options(self):
        return "".join(
            f'<option value="{configuration["id"]}">{escape(configuration["name"])}</option>'
            for configuration in self.task_management.list_ai_models()
        )

    def send_ai_settings_page(self, include_body, *, error="", status=200):
        models = self.task_management.list_ai_models()
        self.send_app_page(
            include_body, "模型设置", "static/ai_settings.html", "settings",
            replacements={
                "model_status": f"已保存 {len(models)} 个模型配置。" if models else "尚未保存模型配置。",
                "model_name": "", "model_base_url": "", "model_id": "",
                "settings_error": f'<p class="alert alert-danger" role="alert">{escape(error)}</p>' if error else "",
                "model_sections": self.render_ai_model_settings(models),
            },
            status=status,
        )

    def render_ai_model_settings(self, models):
        sections = []
        for configuration in models:
            model_id = configuration["id"]
            permission = (
                "已获准自动总结"
                if configuration["auto_summary_allowed"]
                else "未获准自动总结"
            )
            checked = " checked" if configuration["auto_summary_allowed"] else ""
            sections.append(
                f'<section class="card secondary-panel p-3 mb-3" aria-labelledby="saved-model-{model_id}-title">'
                f'<h2 id="saved-model-{model_id}-title">{escape(configuration["name"])}</h2>'
                f"<p>{permission}</p>"
                f'<form action="{self.base_path}settings/ai/{model_id}/" method="post" aria-labelledby="saved-model-{model_id}-title">'
                f'<input type="hidden" name="csrf_token" value="{self.get_cookie(CSRF_COOKIE) or ""}">'
                f'<div class="field"><label for="saved-name-{model_id}">配置名称（必填）</label>'
                f'<input class="form-control" id="saved-name-{model_id}" name="name" type="text" value="{escape(configuration["name"], quote=True)}" required></div>'
                f'<div class="field"><label for="saved-url-{model_id}">聊天补全接口地址（必填）</label>'
                f'<input class="form-control" id="saved-url-{model_id}" name="base_url" type="url" value="{escape(configuration["base_url"], quote=True)}" required></div>'
                f'<div class="field"><label for="saved-key-{model_id}">API 密钥（留空保持不变）</label>'
                f'<input class="form-control" id="saved-key-{model_id}" name="api_key" type="password" autocomplete="new-password"></div>'
                f'<div class="field"><label for="saved-model-{model_id}">模型标识（必填）</label>'
                f'<input class="form-control" id="saved-model-{model_id}" name="model" type="text" value="{escape(configuration["model"], quote=True)}" required></div>'
                f'<div class="field"><label for="saved-order-{model_id}">调用顺序（必填）</label>'
                f'<input class="form-control" id="saved-order-{model_id}" name="sort_order" type="number" min="1" value="{configuration["sort_order"]}" required></div>'
                f'<div class="choice"><input class="form-check-input" id="saved-auto-{model_id}" name="auto_summary_allowed" type="checkbox" value="true"{checked}>'
                f'<label for="saved-auto-{model_id}">获准用于自动总结</label></div>'
                '<button class="btn btn-primary" type="submit">保存此模型配置</button></form></section>'
            )
        return "".join(sections)

    def render_summary_status(self, summary_date, state):
        if state.get("status") == "pending":
            return '<p class="form-error" role="alert">总结待补：获准模型均不可用，可直接填写。</p>'
        if state.get("source") == "ai":
            return f'<p>由模型 {escape(state["model_name"])} 生成；人工保存后采用本人版本。</p>'
        if state.get("source") == "manual":
            return "<p>当前采用本人最后保存的版本。</p>"
        now = self.now or datetime.now(BEIJING_TIMEZONE)
        if self.task_management.is_before_daily_summary_generation(summary_date, now):
            return "<p>尚未到总结生成时点。</p>"
        return "<p>总结待补，可直接填写。</p>"

    def send_daily_plan_page(
        self, include_body, now, plan_date, *, status=200, error="", settings_form=None
    ):
        editable = plan_date == now.astimezone(BEIJING_TIMEZONE).date().isoformat()
        plan = self.task_management.get_daily_plan(plan_date, now=now)
        settings = ""
        header_action = ""
        if editable:
            saved = self.task_management.get_daily_plan_settings()
            submitted = settings_form or {}
            settings = self.render_template(
                "static/daily_plan_settings.html",
                base_path=self.base_path,
                csrf_token=escape(self.get_cookie(CSRF_COOKIE) or ""),
                settings_open=" open" if settings_form is not None else "",
                settings_error=escape(error if settings_form is not None else ""),
                daily_plan_limit=escape(str(submitted.get("daily_plan_limit", saved["daily_plan_limit"]))),
                big_rock_limit=escape(str(submitted.get("big_rock_limit", saved["big_rock_limit"]))),
                generation_time=escape(submitted.get("generation_time", saved["generation_time"])),
            )
        else:
            header_action = (
                f'<a class="btn btn-outline-primary" href="{self.base_path}daily-plan/">返回今日</a>'
            )
        if plan is not None:
            content = self.render_daily_plan(plan, plan_date, editable)
            if editable:
                header_action = (
                    '<a class="btn btn-primary" href="#daily-plan-candidates">从候选中安排</a>'
                )
        elif editable:
            content = '<p class="alert alert-light">今日计划尚未生成。到达生成时点后，应用会自动创建。</p>'
        else:
            content = '<p class="alert alert-light">所选日期暂无计划记录。</p>'
        self.send_app_page(
            include_body, "今日计划", "static/daily_plan.html", "daily_plan",
            replacements={
                "selected_date": plan_date,
                "history_open": " open" if not editable else "",
                "history_label": ' <span class="badge text-bg-secondary">历史只读</span>' if not editable else "",
                "header_action": header_action,
                "plan_error": escape(error if settings_form is None else ""),
                "daily_plan_content": content,
                "daily_plan_settings": settings,
            },
            status=status,
        )

    def render_daily_plan(self, plan, plan_date, editable):
        selected = [self.task_management.get_task(task_id) for task_id in plan["task_ids"]]
        candidates = [self.task_management.get_task(task_id) for task_id in plan["candidate_task_ids"]]
        pending = [task for task in selected if not editable or task["status"] != "done"]
        completed = [task for task in selected if editable and task["status"] == "done"]
        rock_ids = set(plan["big_rock_task_ids"])
        required_count = len(plan["required_task_ids"])
        action = "remove" if editable else None
        limit_message = ""
        if plan["over_limit"]:
            subject = f"必办事项 {required_count} 件" if required_count > plan["limit"] else "今日任务"
            limit_message = (
                '<p class="alert alert-warning mx-3 mb-0 mt-3" role="status">'
                f'{subject}已超过每日上限，今日任务已全部显示。</p>'
            )
        progress = ""
        finished = ""
        conflicts = ""
        if editable:
            count, total = len(completed), len(selected)
            progress = self.render_template(
                "static/daily_plan_progress.html", completed=count, total=total,
                progress_max=max(total, 1),
            )
            finished = self.render_plan_panel(
                "daily-plan-completed", "已完成", len(completed),
                self.render_daily_plan_tasks(completed, plan_date, rock_ids, action=action),
            )
            conflicts = self.render_plan_panel(
                "daily-plan-conflicts", "排期冲突", None,
                self.render_schedule_conflicts(),
            )
        limits = (
            '<p class="plan-limits">'
            f'每日上限：{plan["limit"]} 件<span aria-hidden="true"> · </span>'
            f'大石头上限：{plan["big_rock_limit"]} 件</p>'
        )
        return self.render_template(
            "static/daily_plan_board.html", progress=progress, finished=finished,
            pending=self.render_plan_panel(
                "daily-plan-tasks", "今日待办" if editable else "计划任务", len(pending),
                limits + limit_message + self.render_daily_plan_tasks(pending, plan_date, rock_ids, action=action),
            ),
            candidates=self.render_plan_panel(
                "daily-plan-candidates", "候选任务", len(candidates),
                self.render_daily_plan_tasks(
                    candidates, plan_date, (), action="add" if editable else None,
                    manually_removed_task_ids=set(plan["manually_removed_task_ids"]),
                    empty_message="暂无候选任务。",
                ),
            ),
            conflicts=conflicts,
        )

    def render_plan_panel(self, panel_id, title, count, content):
        return self.render_template(
            "static/plan_panel.html", panel_id=panel_id, title=title,
            count=f'<span class="panel-count">{count} 项</span>' if count is not None else "",
            content=content,
        )

    def render_daily_plan_tasks(
        self,
        tasks,
        plan_date,
        big_rock_task_ids,
        action=None,
        manually_removed_task_ids=(),
        empty_message="暂无任务。",
    ):
        if not tasks:
            return f'<p class="plan-empty">{empty_message}</p>'
        csrf_token = escape(self.get_cookie(CSRF_COOKIE) or "")
        items = []
        for task in tasks:
            task_id = task["id"]
            title = escape(task["title"])
            badges = []
            if task_id in big_rock_task_ids:
                badges.append('<span class="badge rock-badge">大石头</span>')
            if task_id in manually_removed_task_ids:
                badges.append('<span class="badge text-bg-warning">当日手动移出</span>')
            if action is not None:
                badges.append(f'<span class="task-status">{STATUS_LABELS[task["status"]]}</span>')
                if task.get("planned_date"):
                    badges.append(f'<span class="task-status">计划执行日 {escape(task["planned_date"])}</span>')
                if task.get("due_at"):
                    due_at = escape(task["due_at"].replace("T", " "))
                    badges.append(f'<span class="task-status">到期 {due_at}</span>')
            action_form = ""
            if action == "remove" or (
                action == "add" and not task.get("deleted_at")
                and self.task_management.is_task_eligible_for_daily_plan(task, plan_date)
            ):
                label = "移出今日计划" if action == "remove" else "加入今日计划"
                kind = "secondary" if action == "remove" else "primary"
                action_form = (
                    f'<form class="plan-task-action" action="{self.base_path}daily-plan/tasks/{task_id}/{action}/" method="post">'
                    f'<input type="hidden" name="csrf_token" value="{csrf_token}">'
                    f'<input type="hidden" name="plan_date" value="{plan_date}">'
                    f'<input type="hidden" name="version" value="{self.task_management.daily_plan_task_version(task_id)}">'
                    f'<button class="btn btn-sm btn-outline-{kind}" type="submit" aria-label="{label}：{title}">{label}</button>'
                    '</form>'
                )
            if action == 'remove':
                version = self.task_management.daily_plan_task_version(task_id)
                undo = task.get('daily_plan_undo', {})
                task_action = 'complete' if task['status'] in ('todo', 'in_progress') else (
                    'undo' if not task.get('maintenance_rule_id') and undo.get('date') == plan_date and undo.get('version') == version else None
                )
                if task_action:
                    label = '完成' if task_action == 'complete' else '撤销完成'
                    action_form += (
                        f'<form class="plan-task-action" action="{self.base_path}daily-plan/tasks/{task_id}/{task_action}/" method="post">'
                        f'<input type="hidden" name="csrf_token" value="{csrf_token}">'
                        f'<input type="hidden" name="plan_date" value="{plan_date}">'
                        f'<input type="hidden" name="version" value="{version}">'
                        f'<button class="btn btn-sm btn-primary" type="submit" aria-label="{label}：{title}">{label}</button></form>'
                    )
            items.append(
                '<li class="list-group-item plan-task">'
                '<div class="plan-task-copy">'
                f'<a class="task-title" href="{self.base_path}tasks/{task_id}/" aria-label="查看任务：{title}">{title}</a>'
                f'<div class="task-badges">{"".join(badges)}</div></div>{action_form}</li>'
            )
        return f'<ul class="list-group list-group-flush plan-list">{"".join(items)}</ul>'

    def render_ideas(self):
        ideas = self.task_management.list_ideas()
        if not ideas:
            return "<p>还没有记录想法。</p>"
        csrf_token = self.get_cookie(CSRF_COOKIE) or ""
        items = "".join(
            "<li>"
            f'<span class="d-block mb-2">{escape(idea["text"])}</span>'
            f'<a class="btn btn-outline-primary" href="{self.base_path}ideas/{idea["id"]}/new-project/">创建项目</a>'
            f'<form action="{self.base_path}ideas/{idea["id"]}/create-task/" method="post">'
            f'<input type="hidden" name="csrf_token" value="{csrf_token}">'
            '<button type="submit">创建任务</button>'
            "</form>"
            "</li>"
            for idea in reversed(ideas)
        )
        return f'<ul class="idea-list">{items}</ul>'

    def render_tasks(self):
        tasks = self.task_management.list_tasks()
        if not tasks:
            return "<p>还没有从想法创建任务。</p>"
        items = "".join(
            "<li>"
            f'<a href="{self.base_path}tasks/{task["id"]}/">查看任务：{escape(task["title"])}</a>'
            f'<span>{STATUS_LABELS[task["status"]]}</span>'
            + (
                f'<time datetime="{task["due_at"]}">到期：{task["due_at"].replace("T", " ")}</time>'
                if task.get("due_at")
                else ""
            )
            + "</li>"
            for task in reversed(tasks)
        )
        return f'<ul class="task-list">{items}</ul>'

    def render_maintenance_rules(self):
        rules = self.task_management.list_maintenance_rules()
        if not rules:
            return "<p>暂无维护规则。</p>"
        items = "".join(
            "<li>"
            f'<a href="{self.base_path}maintenance-rules/{rule["id"]}/">{escape(rule["title"])}</a>'
            + (
                f'<span>首次到期：{rule["first_due_date"]}</span>'
                f'<span>完成后间隔 {rule["interval_days"]} 天</span>'
                if rule.get("frequency") == "completion_based"
                else f'<span>每周 {rule["weekdays"]}</span>' if rule.get("frequency") == "weekly"
                else f'<span>{self.calendar_label(rule)}</span>'
            )
            + f'<span>提前 {rule["lead_days"]} 天</span>'
            "</li>"
            for rule in rules
        )
        return f'<ul class="task-list">{items}</ul>'

    @staticmethod
    def calendar_label(rule):
        if rule['frequency']=='daily':
            return '每天'
        if rule['frequency']=='yearly':
            return '每年 '+escape(rule['annual'])
        if rule['frequency']=='interval':
            return f'每 {int(rule["interval_days"])} 天'
        return '每月 '+'、'.join(str(int(d)) for d in (rule.get('month_days') or [rule["day_of_month"]]))+' 日'

    def render_maintenance_rule_settings(self, rule):
        if rule.get("frequency") not in ("monthly","completion_based") or rule.get('month_days'):
            return f'<a href="{self.base_path}app/maintenance-rules/{rule["id"]}/">编辑维护规则</a>'
        csrf_token = self.get_cookie(CSRF_COOKIE) or ""
        if rule.get("frequency") == "completion_based":
            specific_fields = (
                '<div class="field">'
                '<label for="rule-first-due-date">首次到期日</label>'
                f'<input id="rule-first-due-date" name="first_due_date" type="date" value="{rule["first_due_date"]}" required>'
                '</div>'
                '<div class="field">'
                '<label for="rule-interval-days">完成后间隔天数</label>'
                f'<input id="rule-interval-days" name="interval_days" type="number" min="1" value="{rule["interval_days"]}" required>'
                '</div>'
            )
        else:
            specific_fields = (
                '<div class="field">'
                '<label for="rule-day-of-month">每月日期</label>'
                f'<input id="rule-day-of-month" name="day_of_month" type="number" min="1" max="31" value="{rule["day_of_month"]}" required>'
                '</div>'
            )
        return (
            f'<form action="{self.base_path}maintenance-rules/{rule["id"]}/settings/" method="post">'
            f'<input type="hidden" name="csrf_token" value="{csrf_token}">'
            '<h3>修改维护规则（从下一次生成起生效）</h3>'
            '<div class="field">'
            '<label for="rule-title">维护事项</label>'
            f'<input id="rule-title" name="title" value="{escape(rule["title"], quote=True)}" required>'
            '</div>'
            f'{specific_fields}'
            '<div class="field">'
            '<label for="rule-lead-days">提前生成天数</label>'
            f'<input id="rule-lead-days" name="lead_days" type="number" min="0" value="{rule["lead_days"]}" required>'
            '</div>'
            '<button type="submit">保存维护规则修改</button>'
            '</form>'
        )

    def render_completion_rule_controls(self, rule):
        if rule.get("frequency") != "completion_based":
            return ""
        csrf_token = self.get_cookie(CSRF_COOKIE) or ""
        next_due_date = rule.get("next_due_date", "")
        paused_status = (
            "<p><strong>已暂缓生成后续维护任务。</strong></p>"
            if rule.get("paused")
            else ""
        )
        pause_form = (
            f'<form action="{self.base_path}maintenance-rules/{rule["id"]}/pause/" method="post">'
            f'<input type="hidden" name="csrf_token" value="{csrf_token}">'
            '<button type="submit">暂缓后续生成</button>'
            '</form>'
            if not rule.get("paused")
            else ""
        )
        return (
            paused_status
            + f'<form action="{self.base_path}maintenance-rules/{rule["id"]}/next-due-date/" method="post">'
            f'<input type="hidden" name="csrf_token" value="{csrf_token}">'
            '<div class="field">'
            '<label for="next-due-date">删除当次任务后的下一次到期日</label>'
            f'<input id="next-due-date" name="next_due_date" type="date" value="{next_due_date}" required>'
            '</div>'
            '<button type="submit">指定下次到期日并恢复生成</button>'
            '</form>'
            + pause_form
        )

    def render_maintenance_tasks(self, tasks):
        if not tasks:
            return "<p>尚未生成维护任务。</p>"
        items = "".join(
            "<li>"
            f'<a href="{self.base_path}tasks/{task["id"]}/">查看任务：{escape(task["title"])}</a>'
            f'<time datetime="{task["due_at"]}">到期：{task["due_at"].replace("T", " ")}</time>'
            f'<span>{STATUS_LABELS[task["status"]]}</span>'
            "</li>"
            for task in tasks
        )
        return f'<ul class="task-list">{items}</ul>'

    def render_projects(self):
        projects = self.task_management.list_projects()
        if not projects:
            return "<p>还没有从想法创建项目。</p>"
        items = "".join(
            "<li>"
            f'<a href="{self.base_path}projects/{project["id"]}/">查看项目：{escape(project["title"])}</a>'
            f'<span>{PROJECT_STATUS_LABELS[project["status"]]}</span>'
            "</li>"
            for project in reversed(projects)
        )
        return f'<ul class="task-list">{items}</ul>'

    def render_project_tasks(self, tasks):
        if not tasks:
            return "<p>暂无项目任务。</p>"
        items = "".join(
            "<li>"
            f'<a href="{self.base_path}tasks/{task["id"]}/">查看任务：{escape(task["title"])}</a>'
            f'<span>{STATUS_LABELS[task["status"]]}</span>'
            "</li>"
            for task in tasks
        )
        return f'<ul class="task-list">{items}</ul>'

    def render_goal_draft_actions(self, draft):
        items = [
            f"<li>创建任务：{escape(task['title'])}"
            f"{('；计划执行日：' + escape(task['planned_date'])) if task['planned_date'] else ''}"
            f"{('；到期时间：' + escape(task['due_at'])) if task['due_at'] else ''}</li>"
            for task in draft["proposed_tasks"]
        ]
        for change in draft["task_changes"]:
            changes = []
            if "status" in change:
                changes.append(f"执行状态改为{STATUS_LABELS[change['status']]}")
            if "planned_date" in change:
                changes.append(f"计划执行日改为{escape(change['planned_date'])}")
            if "due_at" in change:
                changes.append(f"到期时间改为{escape(change['due_at'])}")
            items.append(f"<li>任务 {change['task_id']}：{'；'.join(changes)}</li>")
        return f"<ul>{''.join(items)}</ul>" if items else "<p>无提议变更。</p>"

    def render_goal_tasks(self, goal):
        tasks = self.task_management.list_goal_tasks(goal["id"])
        if not tasks:
            return "<p>暂无关联任务。</p>"
        items = "".join(
            "<li>"
            f'<a href="{self.base_path}tasks/{task["id"]}/">查看任务：{escape(task["title"])}</a>'
            f'<span>{STATUS_LABELS[task["status"]]}</span>'
            "</li>"
            for task in tasks
        )
        return f'<ul class="task-list">{items}</ul>'

    def render_task_options(self):
        return "".join(
            f'<option value="{task["id"]}">{escape(task["title"])}</option>'
            for task in self.task_management.list_tasks()
        )

    def render_goal_progress_summary(self, goal):
        if goal["kind"] == "quantitative":
            actual_value = goal["actual_value"] or "未登记"
            return f"<p>实际值：{escape(actual_value)}</p>"
        achievement = "已达成" if goal["achieved"] else "未达成"
        return f"<p>完成情况：<strong>{achievement}</strong></p>"

    def render_goal_progress_form(self, goal):
        csrf_token = self.get_cookie(CSRF_COOKIE) or ""
        if goal["kind"] == "quantitative":
            control = (
                '<div class="field">'
                '<label for="actual-value">实际值（必填）</label>'
                f'<input id="actual-value" name="actual_value" type="number" step="any" value="{escape(goal["actual_value"], quote=True)}" required>'
                "</div>"
            )
        else:
            checked = " checked" if goal["achieved"] else ""
            control = (
                '<div class="choice">'
                f'<input id="goal-achieved" name="achieved" type="checkbox" value="true"{checked}>'
                '<label for="goal-achieved">确认已达成</label>'
                "</div>"
            )
        return (
            f'<form action="{self.base_path}goals/{goal["id"]}/progress/" method="post" aria-labelledby="progress-title">'
            f'<input type="hidden" name="csrf_token" value="{csrf_token}">'
            f"{control}"
            '<button type="submit">保存完成情况</button>'
            "</form>"
        )

    def render_goal_list(self, period_type):
        goals = [
            goal
            for goal in self.task_management.list_goals()
            if goal["period_type"] == period_type
        ]
        if not goals:
            return "<p>暂无目标。</p>"
        items = "".join(
            "<li>"
            f'<a href="{self.base_path}goals/{goal["id"]}/">查看目标：{escape(goal["title"])}</a>'
            f'<span>{escape(goal["period"])}</span>'
            "</li>"
            for goal in reversed(goals)
        )
        return f'<ul class="task-list">{items}</ul>'

    def render_monthly_goal_options(self):
        options = ['<option value="">不关联月目标</option>']
        options.extend(
            f'<option value="{goal["id"]}">{escape(goal["title"])}（{escape(goal["period"])}）</option>'
            for goal in self.task_management.list_goals()
            if goal["period_type"] == "month"
        )
        return "".join(options)

    def render_recycle_bin(self):
        tasks = self.task_management.list_deleted_tasks()
        if not tasks:
            return "<p>回收站为空。</p>"
        csrf_token = self.get_cookie(CSRF_COOKIE) or ""
        items = "".join(
            "<li>"
            f'<span>{escape(task["title"])}</span>'
            f'<span>{STATUS_LABELS[task["status"]]}</span>'
            + (
                f'<time datetime="{task["due_at"]}">到期：{task["due_at"].replace("T", " ")}</time>'
                if task.get("due_at")
                else ""
            )
            + (
                f'<a href="{self.base_path}maintenance-rules/{task["maintenance_rule_id"]}/">处理维护规则</a>'
                if task.get("maintenance_rule_id") is not None
                else ""
            )
            + f'<form action="{self.base_path}tasks/{task["id"]}/restore/" method="post">'
            f'<input type="hidden" name="csrf_token" value="{csrf_token}">'
            '<button type="submit">恢复任务</button>'
            "</form>"
            "</li>"
            for task in reversed(tasks)
        )
        return f'<ul class="task-list">{items}</ul>'

    def render_due_tasks(self, overdue_only=False):
        now = self.now or datetime.now(BEIJING_TIMEZONE)
        now = now.replace(tzinfo=None)
        tasks = self.task_management.list_due_tasks(now, overdue_only=overdue_only)
        if not tasks:
            return "<p>暂无逾期任务。</p>" if overdue_only else "<p>暂无到期任务。</p>"
        csrf_token = self.get_cookie(CSRF_COOKIE) or ""
        items = "".join(
            "<li>"
            f'<a href="{self.base_path}tasks/{task["id"]}/">查看任务：{escape(task["title"])}</a>'
            f'<time datetime="{task["due_at"]}">到期：{task["due_at"].replace("T", " ")}</time>'
            f'{"<strong>已逾期</strong>" if overdue_only else ""}'
            f'<form action="{self.base_path}tasks/{task["id"]}/delete/" method="post">'
            f'<input type="hidden" name="csrf_token" value="{csrf_token}">'
            '<button type="submit">删除任务</button>'
            "</form>"
            "</li>"
            for task in sorted(tasks, key=lambda item: item["due_at"])
        )
        return f'<ul class="task-list">{items}</ul>'

    def render_schedule_conflicts(self):
        tasks = self.task_management.list_schedule_conflicts()
        if not tasks:
            return "<p>暂无排期冲突。</p>"
        items = "".join(
            "<li>"
            f'<a href="{self.base_path}tasks/{task["id"]}/">查看任务：{escape(task["title"])}</a>'
            "<span>计划执行日晚于到期时间，请调整日期。</span>"
            "</li>"
            for task in tasks
        )
        return f'<ul class="task-list">{items}</ul>'

    def render_priority_override_options(self, task):
        selected_value = task.get("priority_override", "")
        options = [("", "跟随自动判定"), *QUADRANT_LABELS.items()]
        return "".join(
            f'<option value="{value}"{" selected" if selected_value == value else ""}>'
            f"{label}</option>"
            for value, label in options
        )

    def render_priority_reasons(self, priority):
        items = "".join(
            f"<li>{escape(reason)}</li>" for reason in priority["reasons"]
        )
        return f"<ul>{items}</ul>"

    def render_status_options(self, task):
        return "".join(
            f'<option value="{value}"{" selected" if task["status"] == value else ""}>'
            f"{label}</option>"
            for value, label in STATUS_LABELS.items()
        )

    def send_login(self, include_body, status=200, error=""):
        csrf_token = secrets.token_urlsafe(32)
        content = self.render_template(
            "static/login.html", base_path=self.base_path, csrf_token=csrf_token,
            error=escape(error),
        )
        self.send_html(
            self.render_document("登录", content),
            include_body,
            status=status,
            cookies=[self.make_cookie(CSRF_COOKIE, csrf_token)],
        )

    def send_app_page(
        self, include_body, title, content_filename, navigation, replacements=None,
        *, status=200,
    ):
        content = self.render_template(
            content_filename, base_path=self.base_path,
            csrf_token=escape(self.get_cookie(CSRF_COOKIE) or ""),
            **(replacements or {}),
        )
        page_class = "daily-plan-page" if navigation == "daily_plan" else "legacy-page"
        layout = self.render_template(
            "static/app.html", heading=escape(title), base_path=self.base_path,
            module_navigation=self.render_module_navigation(navigation),
            page_class=page_class,
            content=content,
        )
        self.send_html(self.render_document(title, layout), include_body, status=status)

    def render_document(self, title, content):
        return self.render_template(
            "static/document.html", title=escape(title), base_path=self.base_path,
            bootstrap_path=BOOTSTRAP_PATH, content=content,
        ).encode("utf-8")

    def render_template(self, filename, **values):
        return TEMPLATE_FIELD.sub(
            lambda match: str(values.get(match[1], match[0])), self.read_resource(filename)
        )

    def send_html(self, body, include_body, status=200, cookies=()):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for cookie in cookies:
            self.send_header("Set-Cookie", cookie)
        self.send_security_headers()
        self.end_headers()
        if include_body:
            self.wfile.write(body)

    def send_resource(self, filename, content_type, include_body):
        body = resources.files("mywellife").joinpath(filename).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_security_headers()
        self.end_headers()
        if include_body:
            self.wfile.write(body)

    def read_resource(self, filename):
        return resources.files("mywellife").joinpath(filename).read_text(encoding="utf-8")

    def make_cookie(self, name, value, max_age=SESSION_LIFETIME):
        parts = [
            f"{name}={value}",
            f"Path={self.base_path}",
            f"Max-Age={max_age}",
            "HttpOnly",
            "SameSite=Strict",
        ]
        if self.secure_cookie:
            parts.append("Secure")
        return "; ".join(parts)

    def redirect(self, location, cookies=()):
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        for cookie in cookies:
            self.send_header("Set-Cookie", cookie)
        self.send_security_headers()
        self.end_headers()

    def send_security_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )


def create_server(
    host="127.0.0.1",
    port=8000,
    base_path=DEFAULT_BASE_PATH,
    account=None,
    secure_cookie=False,
    data_file=None,
    now=None,
    business_modules=None,
    *,
    request_handler=AppRequestHandler,
    feishu_config=None,
):
    if account is None:
        raise ValueError("A deployment account is required")
    task_management = TaskManagement(data_file)
    stock_module = StockModule(data_file)
    handler = type(
        "MountedAppRequestHandler",
        (request_handler,),
        {
            "base_path": normalize_base_path(base_path),
            "account": account,
            "sessions": SessionStore(),
            "task_management": task_management,
            "business_modules": (task_management, stock_module, *(business_modules or ())),
            "stock_module": stock_module,
            "secure_cookie": secure_cookie,
            "now": now,
            "feishu_config": feishu_config,
            "feishu_query": FeishuQuery(task_management, feishu_config, (stock_module, *(business_modules or ())), now=now) if feishu_config else None,
        },
    )
    return ThreadingHTTPServer((host, port), handler)
