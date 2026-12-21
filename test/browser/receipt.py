"""Receipt isolation and redaction of failed workbook imports in the audit log."""

import re

from outcome import verified
from playwright.sync_api import expect

from mywellife.xlsx import workbook
from stock_flow import run_stock_scenarios


@verified
def check_receipt_and_audit(stock):
    page, ledger = stock.page, stock.ledger
    receipt = page.locator('.batch-receipt')
    stock.go('持仓与自选')
    expect(page.get_by_role('heading', level=1)).to_have_text('持仓与自选')
    page.route('**/api/stock', lambda r: r.fulfill(status=503, json={'error': '临时失败'}), times=1)
    stock.button('刷新').click()
    expect(page.get_by_text('临时失败', exact=True)).to_be_visible()
    with page.expect_response('**/api/stock') as recovered:
        stock.button('刷新').click()
    assert recovered.value.status == 200
    expect(page.get_by_text('临时失败', exact=True)).to_have_count(0)
    stock.go('数据管理')
    page.get_by_role('link', name='查看最近一次入账明细').click()
    msg = page.get_by_text('本批已入账，明细读取失败。请点击刷新重试。', exact=True)
    expect(receipt.or_(msg)).to_be_visible()
    expect(msg).to_have_count(0)
    expect(receipt).to_contain_text('本次已导入 3 行')

    sheets = {s: [headers] for s, headers in ledger.workbook_headers().items()}
    sheets['股票成交'].append(['buy', 'SH', '600000', '虚构', '2025-12-01T09:30:00', '100', '10', '0', '', '', '', '2'])
    preview = ledger.preview_workbook(workbook(sheets))
    try:
        ledger.confirm_workbook(preview['token'], [dict(sheet='股票成交', row=2)], actor='fixture')
    except ValueError:
        pass
    else:
        raise AssertionError('missing reason unexpectedly accepted')

    stock.go('持仓与自选')
    stock.go('数据管理')
    with page.expect_response('**/api/stock') as refreshed:
        stock.button('刷新').click()
    assert refreshed.value.status == 200
    stock.button('操作追溯').click()
    expect(page.get_by_text('操作追溯', exact=True).last).to_be_visible()
    assert all(entry.get('object_id') != preview['token'] for entry in refreshed.value.json()['audit'])
    expect(receipt).to_be_hidden()
    assert preview['token'] not in refreshed.value.text()
    assert preview['token'] not in page.locator('#content').inner_text()
    expect(page.locator('#content')).to_contain_text('导入失败')
    expect(page.locator('#content')).to_contain_text(re.compile(r'工作簿 #failed-\d+'))


if __name__ == '__main__':
    run_stock_scenarios((1440,), check_receipt_and_audit)
