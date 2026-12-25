from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
import secrets
import sys
import threading
import time
from urllib.parse import urlsplit

from .dashboard_pages import DashboardPagesMixin
from .frontend import FrontendHandlerMixin
from .task_api import TaskAPIHandlerMixin
from .task_pages import TaskPagesHandlerMixin
from .goal_pages import GoalPagesMixin
from .stock import StockModule
from .stock_http import StockHTTPMixin
from .feishu import FeishuHandlerMixin, FeishuQuery

from .ai import generate_daily_summary, invoke_module_model
from .task_management import TaskManagement

DEFAULT_BASE_PATH = "/mywellife/"
SESSION_COOKIE = "mywellife_session"
CSRF_COOKIE = "mywellife_csrf"
SESSION_LIFETIME = 8 * 60 * 60
PASSWORD_ITERATIONS = 310000
BEIJING_TIMEZONE = timezone(timedelta(hours=8))
FRONTEND_RESOURCES = {
    "static/favicon.ico": "image/vnd.microsoft.icon",
    "static/favicon.svg": "image/svg+xml",
    "static/frontend-result.css": "text/css; charset=utf-8",
}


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

    def has_valid_csrf(self, form):
        cookie_token = self.get_cookie(CSRF_COOKIE)
        form_token = form.get("csrf_token", "")
        return bool(cookie_token) and hmac.compare_digest(cookie_token, form_token)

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

    def invoke_module_ai(self, purpose, system_prompt, data, model_id):
        return invoke_module_model(
            self.task_management, purpose, system_prompt, data, model_id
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
