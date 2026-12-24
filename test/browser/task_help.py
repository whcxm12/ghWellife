"""Run with Python Playwright against an isolated, prefixed workbench."""
import os
from pathlib import Path

from browser_fixture import local_app, login
from playwright.sync_api import expect
from outcome import verified


def read_topics(page, width):
    expect(page.locator('.tm-head h1')).to_have_text('任务管理操作手册')
    assert page.evaluate('document.documentElement.scrollWidth') <= width
    nav = page.locator('.tm-nav button')
    expect(nav).to_have_count(9)
    count = 0
    for index in range(9):
        name = ("今日计划", "任务列表", "项目管理", "想法管理", "目标管理", "维护规则", "每日总结", "回收站", "设置")[index]
        nav.nth(index).click()
        expect(page.locator('.tm-bar h2')).to_have_text(name)
        page.locator('.tm-text').click()
        entries = page.locator('.tm-reading .tm-steps:visible')
        assert entries.count() >= 3
        count += entries.count()
        assert page.evaluate('document.documentElement.scrollWidth') <= width
    assert count == 45
    field = page.get_by_role('searchbox', name='搜索全册')
    field.fill('期初值')
    expect(page.locator('.tm-group')).to_have_text('目标管理')
    page.locator('.tm-topic').first.click()
    expect(page.locator('.tm-steps').first).to_contain_text('15/20')
    field.fill('不存在的帮助主题')
    expect(page.locator('.tm-none')).to_be_visible()
    page.emulate_media(media='print')
    expect(page.locator('.tm-print article:visible')).to_have_count(count)
    page.emulate_media(media='screen')
    page.locator('.tm-none button').click()
    expect(field).to_have_value('')
    page.reload()
    expect(page.locator('.tm-bar h2')).to_have_text('设置')


@verified
def check_manual(page, width):
    read_topics(page, width)


def main():
    with local_app() as (_, browser, base, secret):
        for width in [1440, 768, 390, 320]:
            errors = []
            page = browser.new_page(viewport={'width': width, 'height': 920}, has_touch=True)
            page.set_default_timeout(4500)
            page.context.on('weberror', lambda error: errors.append(error))
            login(page, base + 'app/help/tasks/?section=goals', secret)
            expect(page.locator('.tm-bar h2')).to_have_text('目标管理')
            page.goto(base + 'app/tasks/')
            field = page.locator('input[placeholder*="名称或说明"]').first
            field.fill('演示筛选')
            with page.expect_popup() as popup:
                page.locator('.help-link').click()
            guide = popup.value
            expect(guide.locator('.tm-bar h2')).to_have_text('任务列表')
            expect(field).to_have_value('演示筛选')
            assert guide.evaluate('window.opener === null')
            guide.set_viewport_size({'width': width, 'height': 920})
            check_manual(guide, width)
            if os.getenv('OFFLINE_MANUAL'):
                guide.goto(Path(os.environ['OFFLINE_MANUAL']).as_uri())
                read_topics(guide, width)
            assert not errors
            page.context.close()
            print('help OK', width, flush=True)


if __name__ == '__main__':
    main()
