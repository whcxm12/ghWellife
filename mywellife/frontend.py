"""Same-origin frontend delivery and session API. Business APIs stay separate."""
from .frontend_http import read_json, send_json
import mimetypes
import re
import secrets
from html import escape
from importlib import resources
from pathlib import PurePosixPath
from urllib.parse import urlencode, urlsplit

class FrontendHandlerMixin:
    def send_json(self, data, status=200, cookies=(), include_body=True, *, allow_gzip=False):
        return send_json(self, data, status, cookies, include_body, allow_gzip=allow_gzip)

    def read_json(self, **errors):
        return read_json(self, **errors)

    def require_api_csrf(self, data):
        token = data.get('csrf_token')
        if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{20,128}', token) or not self.has_valid_csrf({'csrf_token': token}):
            self.send_json({'error': '安全令牌已失效，请刷新页面后重试。'}, 403)
            return False
        return True

    def frontend_navigation(self):
        # Only the module's navigation contract crosses this boundary.
        def safe_item(item, frontend=True):
            path = item['path']
            if not isinstance(path, str) or path.startswith(('/', '\\')) or ':' in path or '..' in path.split('/'):
                return None
            result = {key: item[key] for key in ('key', 'label', 'path')}
            result['frontend'] = frontend
            result['children'] = [safe for child in item.get('children', []) if (safe := safe_item(child, frontend))]
            return result
        result = [{'key': 'dashboard', 'label': '总驾驶舱', 'path': '', 'children': []}]
        for module in self.business_modules:
            if module is not self.task_management and not callable(getattr(module, 'get_frontend_page', None)):
                continue
            provider = getattr(module, 'get_navigation_items', None)
            if provider:
                result.extend(safe for item in provider() if (safe := safe_item(item)))
        result.append({'key': 'settings', 'label': '模型设置', 'path': 'settings/ai/', 'children': []})
        return result

    def frontend_page_destination(self, target):
        if self.is_signed_in():
            return target
        app = self.base_path + "app/"
        route = urlsplit(target)
        page = route.path.removeprefix(app)
        if page == "login/":
            return target
        if not page and not route.query:
            return app + "login/"
        next_page = "/" + page + ("?" + route.query if route.query else "")
        return app + "login/?" + urlencode({"next": next_page})

    def old_page_destination(self, path):
        app = self.base_path + "app/"
        if path in (self.base_path.rstrip("/"), self.base_path):
            page = ""
        elif path.startswith(self.base_path):
            page = path[len(self.base_path):].rstrip("/") + "/"
            built_in = re.fullmatch(
                r"(?:login|daily-plan(?:/settings)?|tasks(?:/(?:[0-9]+|recycle|settings))?|projects(?:/[0-9]+)?|"
                r"maintenance-rules(?:/[0-9]+)?|ideas(?:/[0-9]+/new-project)?|goals(?:/(?:[0-9]+|draft|day|week|month))?|"
                r"summaries(?:/[0-9]{4}-[0-9]{2}-[0-9]{2})?|settings/ai)/", page
            )
            if not built_in:
                if not self.valid_module_page(page):
                    return None
                try:
                    self.find_module_page(page)
                except KeyError:
                    return None
        else:
            return None
        query = urlsplit(self.path).query
        return app + page + ("?" + query if query else "")

    def old_form_destination(self, path):
        if not path.startswith(self.base_path):
            return None
        relative = path[len(self.base_path):].rstrip("/")
        group = relative.split("/", 1)[0]
        parents = {
            "login": "login/", "ideas": "tasks/", "tasks": "tasks/",
            "projects": "tasks/", "maintenance-rules": "tasks/",
            "daily-plan": "daily-plan/", "settings": "settings/ai/",
            "goals": "goals/", "summaries": "summaries/", "acceptance": "acceptance/",
        }
        if group not in parents:
            return None
        address = relative + "/"
        for _ in range(4):
            target = self.old_page_destination(self.base_path + address)
            if target is not None:
                return target
            parent, _, _ = address.rstrip("/").rpartition("/")
            if not parent:
                break
            address = parent + "/"
        return self.base_path + "app/" + parents[group]

    @staticmethod
    def valid_module_page(page):
        return re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*/", page) is not None and not page.startswith(("api/", "static/", "app/"))

    def send_frontend_result(self, status, include_body, target=None):
        title, description, action = {
            404: ("页面未找到", "这个页面可能已经移动或删除。", "返回今日计划"),
            410: ("本次未保存", "此表单已停用。请打开新版页面，重新填写并保存。", "打开新版页面"),
            503: ("工作台暂不可用", "请稍后重新加载页面。", "重新加载"),
        }[status]
        href = escape(target or self.base_path + "app/daily-plan/", quote=True)
        stylesheet = escape(self.base_path + "static/frontend-result.css", quote=True)
        body = (
            '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{title} | MyWellife</title><link rel="stylesheet" href="{stylesheet}"></head>'
            f'<body><main><p class="brand">MyWellife</p><h1>{title}</h1>'
            f'<p>{description}</p><a href="{href}">{action}</a></main></body></html>'
        ).encode("utf-8")
        self.send_html(body, include_body, status=status)

    def handle_frontend_get(self, path, include_body):
        if path == self.base_path + 'api/session':
            csrf = self.get_cookie('mywellife_csrf')
            if not csrf or not re.fullmatch(r'[A-Za-z0-9_-]{20,128}', csrf):
                csrf = secrets.token_urlsafe(32)
            signed_in = self.is_signed_in()
            self.send_json({'authenticated': signed_in, 'csrf_token': csrf,
                            'base_path': self.base_path,
                            'navigation': self.frontend_navigation() if signed_in else []},
                           cookies=[self.make_cookie('mywellife_csrf', csrf)], include_body=include_body)
            return True
        prefix = self.base_path + 'app/'
        if path == self.base_path + 'app':
            self.redirect(prefix)
            return True
        if not path.startswith(prefix):
            return False
        relative = path[len(prefix):]
        root = resources.files('mywellife').joinpath('static/frontend')
        if relative.startswith('assets/'):
            parts = PurePosixPath(relative).parts
            if any(part in ('.', '..') for part in parts) or '\\' in relative or '%' in relative:
                self.send_error(404)
                return True
            resource = root.joinpath(*parts)
            if not resource.is_file():
                self.send_error(404)
                return True
            body = resource.read_bytes()
            content_type = {'.js': 'text/javascript', '.css': 'text/css'}.get(PurePosixPath(relative).suffix, mimetypes.guess_type(relative)[0] or 'application/octet-stream')
        else:
            destination = self.frontend_page_destination(self.path)
            if destination != self.path:
                self.redirect(destination)
                return True
            resource = root.joinpath('index.html')
            if not resource.is_file():
                self.send_frontend_result(503, include_body, prefix + relative)
                return True
            entry = b'login' if relative == 'login/' else b'workspace'
            body = resource.read_bytes().replace(b'__APP_BASE__', prefix.encode('utf-8'))
            body = body.replace(b'__APP_ENTRY__', entry)
            body = body.replace(b'"./assets/', b'"' + prefix.encode('utf-8') + b'assets/')
            content_type = 'text/html; charset=utf-8'
        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-cache')
        self.send_security_headers()
        self.end_headers()
        if include_body:
            self.wfile.write(body)
        return True

    def handle_frontend_post(self, path):
        if path not in (self.base_path + 'api/login', self.base_path + 'api/logout'):
            return False
        data = self.read_json()
        if data is None or not self.require_api_csrf(data):
            return True
        if path.endswith('/login'):
            username, password = data.get('username'), data.get('password')
            if not isinstance(username, str) or not isinstance(password, str) or len(username) > 256 or len(password) > 4096:
                self.send_json({'error': '账户名或密码格式无效。'}, 400)
            elif not self.account.matches(username, password):
                self.send_json({'error': '账户名或密码不正确，请重试。'}, 401)
            else:
                # Revoke any old session rather than leaving a reusable session behind.
                self.sessions.remove(self.get_cookie('mywellife_session'))
                token = self.sessions.create()
                csrf = secrets.token_urlsafe(32)
                self.send_json({'authenticated': True, 'csrf_token': csrf, 'location': self.base_path + 'app/'}, cookies=[self.make_cookie('mywellife_session', token), self.make_cookie('mywellife_csrf', csrf)])
        elif not self.is_signed_in():
            self.send_json({'error': '请先登录。'}, 401)
        else:
            self.sessions.remove(self.get_cookie('mywellife_session'))
            self.send_json({'authenticated': False}, cookies=[self.make_cookie('mywellife_session', '', 0), self.make_cookie('mywellife_csrf', '', 0)])
        return True
