"""Measure first and repeat navigation in independent loopback Chromium contexts."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import platform
from statistics import median
import sys

from browser_fixture import local_app, NOW, seed

ASSETS = Path(__file__).resolve().parents[2] / 'mywellife/static/frontend/assets'
ROUTES = {'login': ('app/login/', '#password'), 'home': ('app/', '.home-metrics .summary-card strong'),
          'stock': ('app/stock/', '#valuation-date')}


def inventory():
    result = {}
    for path in sorted(p for p in ASSETS.rglob('*') if p.is_file()):
        data = path.read_bytes()
        result[path.relative_to(ASSETS).as_posix()] = dict(
            raw=len(data), gzip=len(gzip.compress(data, compresslevel=9, mtime=0)),
            sha256=hashlib.sha256(data).hexdigest())
    return result


def sign_in(context, base, secret):
    session = context.request.get(base + 'api/session').json()
    reply = context.request.post(base + 'api/login', data=dict(
        username='fixture', password=secret, csrf_token=session['csrf_token']))
    assert reply.status == 200


def measure(page, url, selector, expected):
    reply = page.goto(url, wait_until='domcontentloaded')
    assert reply.status == 200 and page.url == url
    page.wait_for_function("""selector => {
        const target = document.querySelector(selector)
        return target && target.getClientRects().length > 0
    }""", arg=selector, timeout=10000)
    stats = page.evaluate("""async () => {
        await document.fonts.ready
        await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))
        const entries = performance.getEntriesByType('resource')
            .filter(x => new URL(x.name).pathname.includes('/app/assets/'))
        return {ready_ms: Math.round(performance.now()),
                assets: entries.map(x => new URL(x.name).pathname.split('/app/assets/')[1]),
                transfer_bytes: entries.reduce((sum, x) => sum + x.transferSize, 0)}
    }""")
    assert sorted(stats.pop('assets')) == sorted(expected)
    return stats


def sample(browser, base, secret, name, width, assets):
    route, selector = ROUTES[name]
    errors = []
    with browser.new_context(viewport=dict(width=width, height=900), service_workers='block') as ctx:
        if name != 'login':
            sign_in(ctx, base, secret)
        page = ctx.new_page()
        page.on('pageerror', lambda _: errors.append('page'))
        page.on('response', lambda r: errors.append('http') if r.status >= 400 else None)
        results = [measure(page, base + route, selector, assets) for _ in range(2)]
        assert not errors
        return results


def run(rounds):
    files = inventory()
    measurements = {}
    with local_app() as (server, browser, base, secret):
        seed(server, NOW)
        for width in (1440, 390):
            for name in ROUTES:
                pairs = [sample(browser, base, secret, name, width, files) for _ in range(rounds)]
                for index, phase in enumerate(('first', 'repeat')):
                    values = [pair[index] for pair in pairs]
                    measurements[f'{name}-{width}-{phase}'] = dict(
                        samples=values, median_ms=median(item['ready_ms'] for item in values),
                        median_transfer=median(item['transfer_bytes'] for item in values))
        return dict(status='passed', scope='loopback', platform=platform.system(), browser=browser.version,
                    rounds=rounds, assets=files, measurements=measurements)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rounds', type=int, choices=range(3, 16), default=5)
    try:
        print(json.dumps(run(parser.parse_args().rounds)))
    except Exception as error:
        print(json.dumps(dict(status='failed', reason=type(error).__name__)))
        sys.exit(1)
