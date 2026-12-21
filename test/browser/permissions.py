"""Test real CSRF rejection and simulated read permission changes."""
import json
from functools import partial

from outcome import verified
from playwright.sync_api import expect

from browser_fixture import button, inject, signed_in
from mywellife.xlsx import workbook


def csrf_save(page, endpoint, label, field, draft):
    def missing_token(route):
        payload = route.request.post_data_json
        del payload['csrf_token']
        route.continue_(post_data=json.dumps(payload))

    page.fill(field, draft)
    target = '**/api/' + endpoint
    page.route(target, missing_token, times=1)
    with page.expect_response(target) as response:
        button(page, label).click()
    assert response.value.status == 403, endpoint
    expect(page.get_by_text('失效').first).to_be_visible()
    expect(page.locator(field)).to_be_visible()
    expect(page.locator(field)).to_have_value(draft)


@verified
def summary_csrf(page, base):
    page.goto(base + 'app/summaries/')
    csrf_save(page, 'summary/save', '保存总结', '#summary-content', '未提交正文')


@verified
def task_csrf(page, base):
    page.goto(base + 'app/daily-plan/')
    page.locator('#content .task-title').first.click()
    button(page, '编辑任务').click()
    csrf_save(page, 'tasks/edit', '保存任务', '#edit-title', '未提交标题')


@verified
def idea_csrf(page, base):
    page.goto(base + 'app/tasks/')
    page.locator('#main-navigation').get_by_role('link', name='想法管理').click()
    csrf_save(page, 'workspace/action', '保存想法', '#idea-text', '未提交想法')


def deny_read(page, endpoint, action, detail):
    inject(page, endpoint, 403, '无权访问')
    with page.expect_response('**/api/' + endpoint) as response:
        action()
    assert response.value.status == 403, endpoint
    expect(page.get_by_text('无权访问').first).to_be_visible()
    expect(page.locator(detail).first).to_be_hidden()


@verified
def denied_history(page, base):
    page.goto(base + 'app/stock/data/?view=history')
    page.locator('.stock-history summary').first.click()
    page.locator('.history-items button').first.click()
    expect(page.locator('#history-reason')).to_be_visible()
    deny_read(page, 'stock/history', button(page, '刷新历史').click, '.history-form')


@verified
def denied_trades(page, base):
    page.goto(base + 'app/stock/trades/?record=2')
    expect(page.locator('.stock-selected h2')).to_contain_text('买入')
    expect(page.locator('.stock-record').first).to_be_visible()
    deny_read(page, 'stock/export-view?*', lambda: page.fill('#export-start', '2026-01-01'),
              '.stock-selected')


@verified
def late_denial(page, base):
    page.goto(base + 'app/stock/trades/')
    expect(page.locator('.stock-record').first).to_be_visible()
    pending = []
    old = '**/api/stock/export-view?*start=2026-01-01*'
    new = '**/api/stock/export-view?*start=2026-02-01*'
    page.route(old, lambda route: pending.append(route), times=1)
    with page.expect_request(old):
        page.fill('#export-start', '2026-01-01')
    with page.expect_response(new) as fresh:
        page.fill('#export-start', '2026-02-01')
    assert fresh.value.status == 200 and len(pending) == 1
    with page.expect_response(old) as denied:
        pending[0].fulfill(status=403, json={'error': '旧条件无权访问'})
    denied.value.finished()
    page.evaluate('new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
    expect(page.locator('#export-start')).to_be_visible()
    expect(page.locator('#export-start')).to_have_value('2026-02-01')


@verified
def import_draft(page, base, headers):
    page.goto(base + 'app/stock/data/')
    page.get_by_text('上传、逐表预览与补齐', exact=True).click()
    content = workbook({'资金': [headers['资金'], ['转入', '100', '2025-06-01T09:00:00', '', '', '']]})
    page.locator('#stock-workbook-file').set_input_files({
        'name': 'draft.xlsx', 'mimeType': 'application/octet-stream', 'buffer': content,
    })
    page.get_by_role('tab', name='资金').click()
    page.get_by_label('选择 资金 第2行').check()
    fields = page.locator('.import-row').get_by_text('查看与补齐本行字段')
    fields.click()
    amount = page.get_by_label('资金第2行资金金额', exact=True)
    amount.fill('17')
    inject(page, 'summary', 403)
    nav = page.locator('#main-navigation nav')
    nav.get_by_role('link', name='每日总结', exact=True).click()
    expect(page.get_by_text('无权访问').first).to_be_visible()
    data = nav.get_by_role('link', name='数据管理', exact=True)
    if not data.is_visible():
        button(page, '展开个人炒股系统').click()
    data.click()
    expect(page.locator('#content')).to_contain_text('六类工作簿导入')
    expect(button(page, '确认导入所选 1 行')).to_be_visible()
    fields.click()
    expect(amount).to_have_value('17')


def main():
    with signed_in(with_trade=True) as (page, base, handler):
        checks = (
            summary_csrf, task_csrf, idea_csrf, denied_history, denied_trades, late_denial,
            partial(import_draft, headers=handler.stock_module.ledger.workbook_headers()),
        )
        assert len(checks) == 7
        for check in checks:
            check(page, base)


if __name__ == '__main__':
    main()
