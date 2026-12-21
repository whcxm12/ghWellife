"""Verify failed reads, persisted changes, authorization and historical cutoffs."""
from functools import partial
from urllib.parse import parse_qs, urlsplit

from outcome import verified
from playwright.sync_api import expect

from browser_fixture import button, inject, signed_in


def expect_failure(page):
    expect(page.get_by_text('模拟读取失败').first).to_be_visible()


@verified
def summary(page, base):
    page.goto(base + 'app/summaries/2026-12-21/')
    content = page.locator('#summary-content')
    save = button(page, '保存总结')
    expect(content).to_have_value('甲日原有正文')
    content.fill('保留甲日未提交输入')
    page.fill('#summary-date', '2026-12-20')
    expect(save).to_be_disabled()
    inject(page, 'summary?date=2026-12-20', 503)
    button(page, '查看日期').click()
    expect_failure(page)
    expect(save).to_be_disabled()
    button(page, '返回 2026-12-21').click()
    expect(content).to_have_value('保留甲日未提交输入')

    page.fill('#summary-date', '2026-12-20')
    button(page, '查看日期').click()
    expect(save).to_be_enabled()
    content.fill('按乙日输入')
    with page.expect_response('**/api/summary/save') as saved:
        save.click()
    assert saved.value.request.post_data_json['date'] == '2026-12-20'
    for day, text in [('2026-12-21', '甲日原有正文'), ('2026-12-20', '按乙日输入')]:
        response = page.request.get(base + 'api/summary?date=' + day)
        assert response.json()['content'] == text, day


@verified
def idea(page, base):
    page.goto(base + 'app/tasks/')
    page.locator('#main-navigation').get_by_role('link', name='想法管理').click()
    page.fill('#idea-text', '一次录入的想法')
    inject(page, 'workspace', 503)
    button(page, '保存想法').click()
    expect_failure(page)
    save = button(page, '保存想法')
    if save.is_visible():
        expect(save).not_to_be_enabled()
    button(page, '重试').click()
    expect(page.locator('#idea-text')).to_have_value('')
    ideas = page.request.get(base + 'api/workspace').json()['ideas']
    assert sum(item['text'] == '一次录入的想法' for item in ideas) == 1


@verified
def denied_stock(page, base):
    denied = page.get_by_role('heading', name='无权访问', exact=True)
    page.goto(base + 'app/stock/')
    expect(page.locator('.metrics').first).to_be_visible()
    inject(page, 'stock', 403)
    button(page, '刷新').click()
    expect(denied).to_be_visible()
    expect(button(page, '记一笔成交')).to_have_count(0)
    expect(page.locator('.metrics').first).to_be_hidden()


@verified
def denied_summary(page, base):
    denied = page.get_by_role('heading', name='无权访问', exact=True)
    page.goto(base + 'app/summaries/2026-12-21/')
    expect(page.locator('#summary-content')).to_be_visible()
    page.fill('#summary-date', '2026-12-19')
    inject(page, 'summary?date=2026-12-19', 403)
    button(page, '查看日期').click()
    expect(denied).to_be_visible()
    expect(page.locator('#summary-content')).to_be_hidden()


@verified
def task(page, base):
    page.goto(base + 'app/daily-plan/')
    with page.expect_response('**/api/tasks/audit?task_id=*') as audit:
        page.locator('#content .task-title').first.click()
    history = audit.value.json()['events']
    page.locator('#edit-task-button').click()
    page.fill('#edit-title', '更新后标题')
    inject(page, 'task-data', 503)
    button(page, '保存任务').click()
    expect_failure(page)
    assert not page.get_by_text('已保存，列表已更新。', exact=True).is_visible()
    heading = page.locator('.task-details h2')
    expect(heading).to_have_text('任务待刷新')
    expect(page.locator('#edit-task-button')).to_have_count(0)
    button(page, '重试读取').click()
    expect(heading).to_have_text('更新后标题')
    button(page, '退回此次编辑').click()
    inject(page, 'task-data', 503)
    button(page, '确认退回').click()
    expect(page.get_by_text('已退回，任务列表和详情刷新失败')).to_be_visible()
    button(page, '重试读取').click()
    expect(heading).not_to_have_text('更新后标题')
    expect(page.locator('.audit-events li')).to_have_count(len(history) + 2)
    events = page.request.get(audit.value.url).json()['events']
    assert [item['operation'] for item in events[len(history):]] == ['edit', 'undo']
    assert events[-1]['undo_of'] == events[-2]['id']


@verified
def stock(page, base, origin, day):
    cutoff = '2026-12-15'
    page.goto(base + 'app/stock/' + origin + '?cutoff=' + cutoff)
    expect(page.get_by_text('截至 ' + cutoff, exact=True)).to_be_visible()
    button(page, '记一笔成交').click()
    page.fill('#stock-code', '600001')
    page.fill('#stock-name', '样例股票')
    page.fill('#stock-time', day + ('T09:32:00' if origin else 'T09:30:00'))
    for field, value in [('quantity', '10'), ('price', '11'), ('fee', '0'), ('reason', '样例复核')]:
        page.fill('#stock-' + field, value)
    button(page, '保存入账').click()
    expect(page.locator('.stock-selected h2')).to_contain_text('买入')
    current = parse_qs(urlsplit(page.url).query).get('cutoff', [''])[0]
    assert current == max(day, cutoff), (origin, day, current)
    if day > cutoff:
        expect(page.locator('#content')).to_contain_text('切换至成交日')


def main():
    with signed_in() as (page, base, handler):
        handler.task_management.save_summary('2026-12-21', '甲日原有正文')
        checks = [summary, idea, denied_stock, denied_summary, task]
        checks.extend(
            partial(stock, origin=origin, day=day)
            for origin in ('', 'trades/')
            for day in ('2026-12-10', '2026-12-15', '2026-12-18')
        )
        assert len(checks) == 11
        for check in checks:
            check(page, base)


if __name__ == '__main__':
    main()
