"""Transport faults and re-entry while a real save is still in flight."""
from playwright.sync_api import expect

from browser_fixture import button, signed_in
from outcome import verified


@verified
def read_retry(page, base):
    for fault in ('timeout', 'error'):
        def fail(route):
            if fault == 'timeout':
                route.abort('timedout')
            else:
                route.fulfill(status=500, json={'error': '临时不可用'})

        page.route('**/api/workspace', fail, times=1)
        page.goto(base + 'app/tasks/')
        button(page, '重试').click()
        expect(button(page, '全部任务')).to_be_visible()


@verified
def double_submit(page, base):
    page.locator('#main-navigation').get_by_role('link', name='想法管理').click()
    text = '测试一次保存'
    page.fill('#idea-text', text)
    submit = button(page, '保存想法')
    pending = []
    endpoint = '**/api/workspace/action'
    page.route(endpoint, lambda route: pending.append(route))
    with page.expect_request(endpoint):
        submit.click()
    expect(submit).to_be_disabled()
    # Re-enter even if the browser blocked a second user click.
    submit.evaluate('button => button.form.requestSubmit()')
    assert len(pending) == 1
    pending[0].continue_()
    expect(page.locator('#idea-text')).to_have_value('')
    assert len(pending) == 1
    ideas = page.request.get(base + 'api/workspace').json()['ideas']
    assert sum(item['text'] == text for item in ideas) == 1


if __name__ == '__main__':
    with signed_in() as (page, base, _):
        read_retry(page, base)
        double_submit(page, base)
