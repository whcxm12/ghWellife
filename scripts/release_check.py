"""Read-only browser checks for an approved release runner or local rehearsal.

The caller owns plan verification, session creation, deployment and rollback.
No deployment credentials, destinations or persistent session material here.
"""
from collections import Counter
from contextlib import ExitStack
import hashlib
from pathlib import Path
import subprocess
from time import monotonic
from urllib.parse import urlsplit


def measured(name, action, emit):
    started = monotonic()
    emit(dict(stage=name, status='running'))
    try:
        result = action()
    except BaseException as error:
        timeout = isinstance(error, (TimeoutError, subprocess.TimeoutExpired)) or type(error).__name__ == 'TimeoutError'
        reason = 'timeout' if timeout else 'mismatch' if isinstance(error, AssertionError) else 'execution'
        emit(dict(stage=name, status='failed', reason=reason, elapsed_ms=round((monotonic() - started) * 1000),
                  retry='confirm_rollback_and_review' if timeout else 'resolve_and_reapprove'))
        raise
    emit(dict(stage=name, status='passed', elapsed_ms=round((monotonic() - started) * 1000)))
    return result


def phases(startup, business, layout, emit):
    for name, action in [('startup', startup), ('business', business), ('layout', layout)]:
        measured(name, action, emit)


def after_activation(browser, postflight, rollback, emit):
    """Call immediately after activation. Callbacks must raise on failure."""
    def verify_pages():
        if browser(240) is not True:
            raise AssertionError('browser evidence incomplete')

    def verify():
        if postflight() is not True:
            raise AssertionError('postflight incomplete')

    try:
        measured('browser', verify_pages, emit)
        measured('postflight', verify, emit)
    except BaseException:
        # A reporting failure must never prevent the rollback callback.
        rollback()
        raise


def public_checks(client, base, static):
    def get(path, status=200):
        response = client.get(base + path, headers={'Accept-Encoding': 'identity', 'Cache-Control': 'no-cache'},
                              timeout=15000, max_redirects=0)
        assert response.status == status and response.url == base + path
        return response

    response = get('app/login/')
    prefix = (urlsplit(base).path + 'app/').encode()
    template = (static / 'index.html').read_bytes()
    assert response.body() == template.replace(b'__APP_BASE__', prefix).replace(
        b'__APP_ENTRY__', b'login').replace(b'"./assets/', b'"' + prefix + b'assets/')
    assert response.headers['x-content-type-options'] == 'nosniff'
    assert "frame-ancestors 'none'" in response.headers['content-security-policy']
    assert response.headers['referrer-policy'] == 'no-referrer'
    anonymous = 0
    for suffix in ('dashboard', 'models', 'module?path=acceptance/', 'stock', 'goals', 'summary',
                   'workspace', 'task-data'):
        get('api/' + suffix, 401)
        anonymous += 1
    assets = [p for p in (static / 'assets').rglob('*') if p.is_file()]
    assert len(assets) == 4
    assert sorted(p.suffix for p in assets) == ['.css','.js','.js','.js']
    for path in assets:
        remote = get('app/' + path.relative_to(static).as_posix())
        assert hashlib.sha256(remote.body()).digest() == hashlib.sha256(path.read_bytes()).digest()
    assert anonymous == 8
    return dict(assets=len(assets), anonymous=anonymous)


def restricted_page(context, base, errors):
    from playwright.sync_api import expect
    origin = urlsplit(base)
    page = context.new_page()

    def restrict(route):
        request = route.request
        target = urlsplit(request.url)
        if (request.method not in ('GET', 'HEAD', 'OPTIONS') or target.scheme != origin.scheme
                or target.netloc != origin.netloc):
            errors.append('blocked')
            route.abort()
        else:
            route.continue_()

    def check(response):
        if response.status >= 400 and response.request.resource_type in ('document', 'script', 'stylesheet',
                                                                          'xhr', 'fetch'):
            errors.append('http')

    context.route('**/*', restrict)
    context.on('response', check)
    page.on('pageerror', lambda error: errors.append('pageerror'))
    page.set_default_timeout(15000)
    page.goto(base, wait_until='domcontentloaded')
    expect(page.get_by_role('heading', name='登录工作台')).to_be_visible()
    return page


def document(response, expected):
    if not response or response.status != 200 or response.url != expected:
        raise AssertionError('unexpected document')


def navigation(page, base, width):
    from playwright.sync_api import expect

    def button(label):
        return page.get_by_role('button', name=label, exact=True)

    def stock():
        if width <= 768:
            button('菜单').click()
        page.locator('#main-navigation nav').get_by_role('link', name='个人炒股系统', exact=True).click()

    def default():
        expect(page).to_have_url(base + 'app/stock/')
        expect(page.get_by_role('heading', level=1)).to_have_text('股票驾驶舱')
        expect(date).to_have_value('')

    date = page.locator('#valuation-date')
    page.goto(base, wait_until='domcontentloaded')
    expect(page).to_have_url(base + 'app/', timeout=15000)
    expect(page.get_by_role('heading', level=1)).to_have_text('总驾驶舱')
    stock()
    default()
    document(page.goto(base + 'stock/', wait_until='domcontentloaded'), base + 'app/stock/')
    default()
    cutoff = '2025-01-31'
    url = lambda value: base + 'app/stock/' + ('?cutoff=' + value if value else '')
    completed = []
    for before, after in [('', cutoff), (cutoff, '')]:
        direction = 'clear' if before else 'restore'
        page.goto(url(cutoff), wait_until='domcontentloaded')
        expect(date).to_have_value(cutoff)
        stock()
        expect(date).to_have_value('')
        if before:
            page.go_back()
            expect(date).to_have_value(cutoff)
            date.fill('')
            expect(page).to_have_url(url(''))
            page.go_forward()
            expect(date).to_have_value('')
            date.fill(cutoff)
        expect(date).to_have_value(before)
        expect(page).to_have_url(url(before))
        button('记一笔成交').click()
        quantity = page.locator('#stock-quantity')
        quantity.fill('37')
        page.evaluate('history.back()')
        expect(button('继续填写')).to_be_focused()
        button('继续填写').click()
        expect(page).to_have_url(url(before))
        expect(date).to_have_value(before)
        expect(quantity).to_have_value('37')
        expect(page.locator('dialog[open]')).to_have_count(0)
        completed.append((width, direction, 'continue'))
        page.evaluate('history.back()')
        button('放弃修改').click()
        expect(page).to_have_url(url(after))
        expect(date).to_have_value(after)
        expect(page.locator('.stock-form,dialog[open]')).to_have_count(0)
        completed.append((width, direction, 'discard'))
        page.go_forward()
        expect(page).to_have_url(url(before))
        expect(date).to_have_value(before)
        button('记一笔成交').click()
        page.evaluate('history.back()')
        expect(page).to_have_url(url(after))
        expect(date).to_have_value(after)
        expect(page.locator('.stock-form,dialog[open]')).to_have_count(0)
        completed.append((width, direction, 'clean'))
    return completed


def checked_history(pages, base, errors):
    expected = Counter((width, direction, action) for width in (1440, 390, 320)
                       for direction in ('clear', 'restore') for action in ('continue', 'discard', 'clean'))
    completed = []
    for width, page in pages.items():
        paths = navigation(page, base, width)
        assert paths and all(item[0] == width for item in paths) and not errors
        completed.extend(paths)
    assert Counter(completed) == expected, 'incomplete or duplicate navigation evidence'
    return len(completed)


def layouts(page, base):
    from playwright.sync_api import expect
    pages = {'stock/': '持股价值', '': '今日主要任务', 'daily-plan/': '候选任务', 'tasks/': '全部任务',
             'goals/': '周期目标', 'summaries/': '补写草稿', 'settings/ai/': '模型改动日志',
             'stock/positions/': '持有股', 'stock/trades/': '筛选条件', 'stock/funds/': '现金收支明细',
             'stock/profit/': '区间股票盈亏', 'stock/data/': '六类工作簿导入'}
    count = 0
    for path, ready in pages.items():
        # The last history assertion leaves the desktop page at the default stock URL.
        if path != 'stock/':
            response = page.goto(base + 'app/' + path, wait_until='domcontentloaded')
            document(response, base + 'app/' + path)
        expect(page).to_have_url(base + 'app/' + path)
        expect(page.locator('#content')).to_contain_text(ready, timeout=15000)
        if not path:
            expect(page.locator('.goals-aside')).to_contain_text('本月目标')
        for size in (1440, 768, 390, 320):
            page.set_viewport_size(dict(width=size, height=960))
            page.evaluate('document.fonts.ready')
            page.evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
            assert page.evaluate('document.documentElement.scrollWidth') <= size + 1
            count += 1
    assert count == 48
    return count


def verify_browser(browser, base, static, signin, emit):
    """Use an authenticated session from the trusted runner. Only loopback may use HTTP."""
    from playwright.sync_api import expect
    origin = urlsplit(base)
    if (not __debug__ or not origin.netloc or origin.username or origin.query or origin.fragment
            or not base.endswith('/') or not (origin.scheme == 'https'
            or (origin.scheme == 'http' and origin.hostname == '127.0.0.1'))):
        raise ValueError('invalid browser verification context')
    errors, pages, counts = [], {}, {}
    expect.set_options(timeout=12000)
    with ExitStack() as stack:
        def startup():
            for width in (1440, 390, 320):
                ctx = stack.enter_context(browser.new_context(viewport=dict(width=width, height=900),
                                          is_mobile=width < 768, has_touch=width < 768, service_workers='block'))
                pages[width] = restricted_page(ctx, base, errors)
            counts.update(public_checks(pages[1440].context.request, base, Path(static)))
            session = signin()
            assert session['location'] == origin.path + 'app/'
            assert session['cookies']
            for page in pages.values():
                page.context.add_cookies(session['cookies'])
            assert not errors

        def business():
            counts['history'] = checked_history(pages, base, errors)

        def layout():
            counts['layouts'] = layouts(pages[1440], base)
            assert counts['layouts'] == 48
            assert not errors

        phases(startup, business, layout, emit)
    assert not errors
    return dict(**counts, errors=len(errors), writes=0)
