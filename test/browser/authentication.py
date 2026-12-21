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


def main():
    with local_app(acceptance=True) as (_, browser, base, secret):
        for width in (1440, 768, 390, 320):
            # Each page uses a new browser context with no prior session cookies.
            page = browser.new_page(viewport={'width': width, 'height': 900})
            page.set_default_timeout(4000)
            try:
                check_access(page, base, secret, width)
            finally:
                page.close()


if __name__ == '__main__':
    main()
