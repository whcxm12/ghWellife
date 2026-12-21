"""Touch navigation and persistence on narrow screens."""
from outcome import verified
from playwright.sync_api import expect

from browser_fixture import button, signed_in


@verified
def toggle_completion(page, base, width):
    page.set_viewport_size({'width': width, 'height': 844})
    button(page, '菜单').tap()
    nav = page.locator('#main-navigation nav')
    nav.get_by_role('link', name='今日计划', exact=True).tap()
    expect(page.locator('.task-title').first).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth') <= width
    button(page, '完成：梳理本周项目里程碑').tap()
    expect(page.get_by_text('已保存，已重新读取实际计划。')).to_be_visible()
    page.goto(base + 'app/')
    button(page, '已完成').tap()
    button(page, '撤销完成：梳理本周项目里程碑').tap()
    expect(page.get_by_text('今天还没有已完成任务。')).to_be_visible()
    expect(page.locator('.home-metrics .summary-card').first.locator('strong')).to_have_text('0 / 6')


@verified
def clear_dates(page, base):
    title = '户外慢跑' + '长中文示例' * 30
    page.goto(base + 'app/daily-plan/')
    button(page, '户外慢跑').tap()
    button(page, '编辑任务').tap()
    for field in ('#edit-planned', '#edit-due'):
        expect(page.locator(field)).not_to_have_value('')
        page.fill(field, '')
    page.fill('#edit-title', title)
    button(page, '保存任务').tap()
    expect(page.get_by_text('已保存，列表已更新。', exact=True)).to_be_visible()

    page.goto(base + 'app/tasks/')
    long_task = page.get_by_text(title, exact=True).first
    expect(long_task).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth') <= 320
    long_task.tap()
    button(page, '编辑任务').tap()
    expect(page.locator('#edit-planned')).to_have_value('')
    expect(page.locator('#edit-due')).to_have_value('')


def main():
    with signed_in(mobile=True, with_trade=True) as (page, base, _):
        for width in (390, 320):
            toggle_completion(page, base, width)
        clear_dates(page, base)


if __name__ == '__main__':
    main()
