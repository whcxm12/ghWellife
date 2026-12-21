"""Receipt isolation and redaction of failed workbook imports in the audit log."""

from io import BytesIO
import re
from zipfile import ZipFile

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
    client = page.context.request
    session = client.get(stock.base + 'api/session').json()
    csrf = session['csrf_token']
    failed = client.post(stock.base + 'api/stock/workbook-confirm', data=dict(
        token=preview['token'], rows=[dict(sheet='股票成交', row=2)], csrf_token=csrf))
    assert failed.status == 400
    assert_private_outputs(stock, preview['token'], csrf, failed.text())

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


def assert_private_outputs(stock, marker, csrf, failure):
    client = stock.page.context.request
    history = client.get(stock.base + 'api/stock/history')
    export = client.post(stock.base + 'api/stock/export', data=dict(filters={}, csrf_token=csrf))
    assert history.status == export.status == 200
    with stock.ledger.connect() as connection:
        rows = [row[0] for row in connection.execute('SELECT payload FROM stock_audit')]
    assert rows and any('import_failed' in row for row in rows)
    with ZipFile(BytesIO(export.body())) as archive:
        assert 'xl/workbook.xml' in archive.namelist()
        parts = [archive.read(name) for name in archive.namelist()]
    for value in (marker, csrf):
        assert value not in failure and value not in history.text()
        assert all(value not in row for row in rows)
        assert all(value.encode() not in part for part in parts)


if __name__ == '__main__':
    run_stock_scenarios((1440,), check_receipt_and_audit)
