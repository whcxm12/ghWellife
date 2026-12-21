"""Targeted compatibility checks. A touch-enabled context is never a physical device."""
import argparse
from contextlib import redirect_stdout
from io import StringIO
import json
import platform
import sys

ENGINES = ('chromium', 'edge', 'firefox', 'webkit')


def desktop(page, base, secret):
    from playwright.sync_api import expect
    from browser_fixture import button, login
    from scripts.release_check import layouts, document

    login(page, base + 'stock/', secret)
    expect(page).to_have_url(base + 'app/stock/')
    expect(page.locator('#valuation-date')).to_have_value('')
    page.set_viewport_size(dict(width=768, height=900))
    # Let the media query's menu reset finish before sending the opening key.
    page.evaluate('new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))')
    trigger = button(page, '菜单')
    trigger.press('Enter')
    expect(page.get_by_role('navigation', name='主导航')).to_be_visible()
    page.keyboard.press('Escape')
    expect(trigger).to_be_focused()
    document(page.goto(base + 'app/stock/'), base + 'app/stock/')
    layouts(page, base)
    page.goto(base + 'app/unknown/')
    expect(page.get_by_role('heading', name='页面未找到')).to_be_visible()
    page.get_by_role('link', name='返回总驾驶舱', exact=True).click()
    expect(page.locator('.home-metrics .summary-card').first).to_be_visible()


def touch(page, base, secret):
    from playwright.sync_api import expect
    from browser_fixture import login
    from mobile import clear_dates, toggle_completion

    login(page, base + 'app/', secret, mobile=True)
    expect(page.get_by_role('heading', name='总驾驶舱')).to_be_visible()
    # Reuse first-stage scenarios but keep the standalone command's stdout JSON-only.
    with redirect_stdout(StringIO()):
        for width in (390, 320):
            toggle_completion(page, base, width)
        clear_dates(page, base)


def monitor_components(page, errors):
    # Vue production builds silently leave unknown Arco tags as ordinary DOM nodes.
    page.expose_function('reportUnknownComponent', lambda: errors.append('component'))
    page.add_init_script("""(() => {
        const observer = new MutationObserver(records => {
            for (const record of records) for (const node of record.addedNodes) {
                if (node.nodeType !== 1) continue
                if (node.localName.startsWith('a-') ||
                    Array.from(node.querySelectorAll('*')).some(child => child.localName.startsWith('a-'))) {
                    observer.disconnect()
                    window.reportUnknownComponent()
                    return
                }
            }
        })
        observer.observe(document, { childList: true, subtree: true })
    })()""")


def monitor_responses(page, base, errors):
    missing = []

    def inspect(reply):
        if reply.status < 400:
            return
        if (reply.status == 404 and reply.request.method == 'GET'
                and reply.url == base + 'api/module?path=unknown%2F'):
            missing.append(404)
        elif reply.request.resource_type in ('document', 'script', 'stylesheet', 'fetch', 'xhr'):
            errors.append('http')

    page.on('response', inspect)
    return missing


def check(engine):
    state = dict(engine=engine, status='failed', phase='launch')
    try:
        from browser_fixture import local_app, NOW, seed
        with local_app(engine=engine) as (server, browser, base, secret):
            seed(server, NOW)
            state['version'] = browser.version
            errors = []
            for test in (desktop, touch):
                state['phase'] = test.__name__
                mobile = test == touch
                with browser.new_context(has_touch=mobile, viewport=dict(
                        width=390 if mobile else 1440, height=900)) as context:
                    page = context.new_page()
                    missing = monitor_responses(page, base, errors)
                    page.on('pageerror', lambda _: errors.append('page'))
                    monitor_components(page, errors)
                    test(page, base, secret)
                if missing != ([] if mobile else [404]):
                    errors.append('unknown_page')
                if errors:
                    state['reason'] = errors[0]
                    return state
        state.update(status='passed', layouts=48, touch_widths=[390, 320], phase='complete')
    except Exception as error:
        state['reason'] = type(error).__name__
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('engines', nargs='+', choices=ENGINES)
    parser.add_argument('--require-linux', action='store_true')
    args = parser.parse_args()
    report = dict(platform=platform.system(), scope='browser_simulation', status='failed', results=[])
    if args.require_linux and report['platform'] != 'Linux':
        report.update(reason='linux_required')
    else:
        report['results'] = [check(name) for name in dict.fromkeys(args.engines)]
        if all(row['status'] == 'passed' for row in report['results']):
            report['status'] = 'passed'
    print(json.dumps(report))
    return int(report['status'] != 'passed')


if __name__ == '__main__':
    sys.exit(main())
