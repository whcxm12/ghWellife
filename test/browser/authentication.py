"""Anonymous access, login redirects and form protection across four widths."""
from outcome import verified
from playwright.sync_api import expect

from browser_fixture import local_app, login

PROTECTED_APIS = (
    'dashboard', 'models', 'module?path=acceptance/', 'stock',
    'goals', 'summary', 'workspace', 'task-data',
)


@verified
def check_access(page, base, secret, width):
    for path in PROTECTED_APIS:
        response = page.request.get(base + 'api/' + path)
        assert response.status == 401, (width, path, response.status)

    login(page, base + 'acceptance/', secret)
    expect(page).to_have_url(base + 'app/acceptance/')
    expect(page.locator('#content h1')).to_contain_text('验收')
    assert page.evaluate('document.documentElement.scrollWidth') <= width

    response = page.request.post(base + 'api/module/action', data={
        'path': 'acceptance/', 'action': 'ai-check', 'model_id': '',
    })
    assert response.status == 403, (width, response.status)


def assert_fits(page, width, selector):
    assert page.evaluate('document.documentElement.scrollWidth') <= width
    elements = page.locator(selector)
    assert elements.count()
    assert elements.evaluate_all("""nodes => nodes.every(e => {
        const r = e.getBoundingClientRect()
        return r.left >= 0 && r.right <= innerWidth + 1 &&
            e.scrollWidth <= e.clientWidth + 1 && e.scrollHeight <= e.clientHeight + 1
    })"""), (width, selector)


@verified
def check_common_layout(page, base, width):
    name = 'LayoutExample' * 8
    model = dict(id=1, name=name, sort_order=1, model=name, base_url='https://example.invalid/'+name,
                 auto_summary_allowed=False, has_api_key=True)
    page.route('**/api/models', lambda r: r.fulfill(json=dict(models=[model], audit_events=[], revision='a')))
    page.goto(base+'app/settings/ai/')
    edit = page.get_by_role('button', name='编辑 '+name, exact=True)
    expect(edit).to_be_visible()
    assert_fits(page, width, '.module-items li, .module-items button')
    edit.click()
    expect(page.locator('#model-name')).to_have_value(name)
    buttons = page.locator('.model-form .actions button')
    expect(buttons.last).to_be_visible()
    assert buttons.evaluate_all("""items => {
        const [a,b] = items.map(el => el.getBoundingClientRect())
        return b.x >= a.right + 8 || b.y >= a.bottom + 8
    }""")
    page.route('**/api/models', lambda r: r.fulfill(status=503, json={'error': name}))
    page.reload()
    expect(page.get_by_role('button', name='重试')).to_be_visible()
    assert_fits(page, width, '.arco-alert')

    item = dict(title=name, status=name, emphasis=name, link_label=name, detail_path='acceptance/')
    section = dict(title=name, summary=name, progress=1/3, items=[item])
    action = dict(key='demo', label=name, description=name, model_selection=True)
    module = dict(title=name, actions=[action], sections=[section], models=[dict(id=1, name=name)])
    page.route('**/api/module?*', lambda r: r.fulfill(json=module))
    page.goto(base+'app/acceptance/')
    expect(page.locator('.module-grid .arco-progress')).to_have_text('33%')
    assert_fits(page, width, '.arco-card-header-title, .module-action button, .module-items .arco-tag')
    page.locator('.module-action .arco-select').click()
    page.locator('.arco-select-option:visible').first.click()
    expect(page.locator('.module-action button')).to_be_enabled()
    expect(page.locator('.module-action .arco-select-view-value')).to_have_text(name)
    assert_fits(page, width, '.module-action form, .module-items li, .module-action .arco-select-view-value')

    page.goto(base+'app/')
    expect(page.locator('.asset-total strong')).to_have_text('¥9,876,543,210.65')
    assert_fits(page, width, '.asset-total strong, .portfolio-grid strong')
    assert page.locator('.asset-total strong, .portfolio-grid strong').evaluate_all("""nodes => nodes.every(e => {
        const range = document.createRange()
        range.selectNodeContents(e)
        return range.getClientRects().length === 1
    })"""), width


def main():
    with local_app(acceptance=True) as (server, browser, base, secret):
        server.RequestHandlerClass.stock_module.ledger.add_funding(
            'deposit', '9876543210.65', '2026-05-01T09:00:00', actor='fixture')
        for width in (1440, 768, 390, 320):
            # Each page uses a new browser context with no prior session cookies.
            page = browser.new_page(viewport={'width': width, 'height': 900})
            page.set_default_timeout(4000)
            try:
                check_access(page, base, secret, width)
                check_common_layout(page, base, width)
            finally:
                page.close()


if __name__ == '__main__':
    main()
