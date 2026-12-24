"""Run with Python Playwright against an isolated, prefixed workbench."""
import os
from pathlib import Path
from urllib.parse import urljoin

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


def read_stock(page, width):
    expect(page.locator('.tm-head h1')).to_have_text('个人炒股系统操作手册')
    nav = page.locator('.tm-nav button')
    expect(nav).to_have_count(6)
    for i, (name, count) in enumerate(zip(
            ('股票驾驶舱', '持仓与自选', '成交记录', '资金与权益', '盈亏分析', '数据管理'),
            (4, 5, 5, 6, 4, 8))):
        nav.nth(i).click()
        expect(page.locator('.tm-bar h2')).to_have_text(name)
        page.locator('.tm-text').click()
        expect(page.locator('.tm-reading .tm-steps:visible')).to_have_count(count)
        assert page.evaluate('document.documentElement.scrollWidth') <= width
    page.reload()
    expect(page.locator('.tm-bar h2')).to_have_text('数据管理')
    page.locator('.tm-hot button').nth(1).click()
    expect(page.locator('.tm-group').filter(has_text='资金与权益')).to_be_visible()
    field = page.get_by_role('searchbox', name='搜索全册')
    field.fill('逆回购 实际回款')
    expect(page.locator('.tm-group')).to_have_text('资金与权益')
    field.fill('大石头')
    expect(page.locator('.tm-none')).to_be_visible()
    page.emulate_media(media='print')
    expect(page.locator('.tm-print article:visible')).to_have_count(32)
    expect(page.locator('.tm-books')).to_be_hidden()
    page.emulate_media(media='screen')
    field.press('Escape')
    expect(field).to_have_value('')


@verified
def check_stock_manual(page, width, base):
    page.goto(base + 'app/help/stock/?section=unknown')
    expect(page.locator('.tm-bar h2')).to_have_text('股票驾驶舱')
    for part in ('', 'positions/', 'positions/SH600000/', 'trades/', 'funds/', 'profit/', 'data/'):
        page.goto(base + 'app/stock/' + part + '?cutoff=2025-01-06')
        section = part.split('/')[0] or 'overview'
        href = page.locator('.help-link').get_attribute('href')
        assert urljoin(base, href) == base + 'app/help/stock/?section=' + section
    with page.expect_popup() as popup:
        page.locator('.help-link').click()
    guide = popup.value
    guide.set_viewport_size({'width': width, 'height': 920})
    expect(guide.locator('.tm-bar h2')).to_have_text('数据管理')
    assert guide.evaluate('window.opener === null')
    read_stock(guide, width)
    guide.locator('.tm-hot button').first.click()
    guide.locator('.tm-books a').first.click()
    expect(guide.locator('.tm-bar h2')).to_have_text('今日计划')
    expect(guide.locator('.tm-search input')).to_have_value('')
    guide.locator('.tm-books a').last.click()
    expect(guide.locator('.tm-bar h2')).to_have_text('股票驾驶舱')
    if os.getenv('STOCK_MANUAL'):
        guide.goto(Path(os.environ['STOCK_MANUAL']).as_uri())
        read_stock(guide, width)
    guide.close()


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
            check_stock_manual(page, width, base)
            assert not errors
            page.context.close()
            print('help OK', width, flush=True)


if __name__ == '__main__':
    main()
