"""Isolated local HTTP server and Chromium sessions for browser regression tests."""
import json
import os
import secrets
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from mywellife.acceptance import AcceptanceModule
from mywellife.app import Account, AppRequestHandler, create_server
from mywellife.task_api import BEIJING
from workbench import seed

NOW = datetime(2026, 12, 21, 14, 0, tzinfo=BEIJING)


class TestHandler(AppRequestHandler):
    def log_request(self, code='-', size='-'):
        """Keep server errors visible without logging routine access URLs."""


@contextmanager
def local_app(*, acceptance=False, engine='chromium', initial=None):
    if not __debug__:
        raise RuntimeError("Run browser tests with assertions enabled")
    secret = secrets.token_urlsafe(28)
    prefix = '/fixture/' if acceptance else '/nested/life/'
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as playwright:
        data = Path(folder) / 'synthetic.json'
        if initial is not None:
            data.write_text(json.dumps(initial), encoding="utf8")
        modules = (AcceptanceModule(data),) if acceptance else ()
        with create_server(port=0, account=Account('fixture', secret), now=NOW,
                           base_path=prefix, data_file=data, business_modules=modules,
                           request_handler=TestHandler) as server:
            base = f'http://127.0.0.1:{server.server_port}{prefix}'
            if engine == 'chromium':
                browser = playwright.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH'))
            elif engine == 'edge':
                browser = playwright.chromium.launch(channel='msedge')
            elif engine in ('firefox', 'webkit'):
                browser = getattr(playwright, engine).launch()
            else:
                raise ValueError('Unsupported browser')
            try:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    yield server, browser, base, secret
                finally:
                    server.shutdown()
                    thread.join()
            finally:
                browser.close()


def button(page, label):
    return page.get_by_role('button', name=label, exact=True)


def login(page, url, secret, *, mobile=False):
    page.goto(url)
    page.fill('#username', 'fixture')
    page.fill('#password', secret)
    submit = button(page, '登录')
    if mobile:
        submit.tap()
    else:
        submit.click()


def inject(page, endpoint, status, message='模拟读取失败'):
    page.route('**/api/' + endpoint, lambda route: route.fulfill(
        status=status, json={'error': message},
    ), times=1)


@contextmanager
def signed_in(*, mobile=False, with_trade=False):
    with local_app() as (server, browser, base, secret):
        seed(server, NOW)
        handler = server.RequestHandlerClass
        ledger = handler.stock_module.ledger
        ledger.add_funding('deposit', '5000', '2025-01-01T09:00:00', actor='fixture')
        if with_trade:
            ledger.add_buy(exchange='SH', code='600001', name='样例', quantity=100, price='10',
                           fee='0', reason='样例', occurred_at='2026-05-10T10:20:00', actor='fixture')
        if mobile:
            page = browser.new_page(viewport={'width': 390, 'height': 844}, is_mobile=True,
                                    has_touch=True, device_scale_factor=2)
        else:
            page = browser.new_page(viewport={'width': 1280, 'height': 820})
        page.set_default_timeout(3500)
        login(page, base + 'app/', secret, mobile=mobile)
        expect(page.get_by_role('heading', name='总驾驶舱')).to_be_visible()
        yield page, base, handler
