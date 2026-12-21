"""Run the release browser probe with a temporary server and a synthetic account."""
import json
from pathlib import Path
import sys

from browser_fixture import local_app
from scripts.release_check import verify_browser


def emit(event):
    print(json.dumps(event), flush=True)


def run():
    with local_app() as (server, browser, base, secret):
        ledger = server.RequestHandlerClass.stock_module.ledger
        before = ledger.snapshot()

        def signin():
            with browser.new_context() as context:
                session = context.request.get(base + 'api/session').json()
                reply = context.request.post(base + 'api/login', data=dict(
                    username='fixture', password=secret, csrf_token=session['csrf_token']))
                assert reply.status == 200
                return dict(location=reply.json()['location'], cookies=context.cookies())

        static = Path(__file__).resolve().parents[2] / 'mywellife/static/frontend'
        counts = verify_browser(browser, base, static, signin, emit)
        assert ledger.snapshot() == before
        emit(dict(status='passed', scope='loopback', unchanged=True, **counts))


if __name__ == '__main__':
    try:
        run()
    except Exception as error:
        emit(dict(status='failed', reason=type(error).__name__))
        sys.exit(1)
