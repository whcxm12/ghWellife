"""Common path from a disposable stock ledger to a three-part import receipt."""

import os
import re
import secrets
import sys
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit

from outcome import verified
from playwright.sync_api import expect, sync_playwright

from mywellife.app import Account, create_server
from mywellife.xlsx import read_workbook, workbook


class StockSession:
    def __init__(self, page, ledger, base, width):
        self.page = page
        self.ledger = ledger
        self.base = base
        self.width = width

    def button(self, name):
        return self.page.get_by_role('button', name=name, exact=True)

    def go(self, label):
        if self.width < 768:
            self.button('菜单').click()
        nav = self.page.locator('#main-navigation nav')
        nav.get_by_role('link', name=label, exact=True).click()

    def buy(self, day, fill_stock):
        page = self.page
        self.button('记一笔成交').click()
        expect(page.locator('#stock-kind input')).to_be_focused()
        if fill_stock:
            page.locator('#stock-code').fill('600001')
            page.locator('#stock-name').fill('样例股票')
        else:
            expect(page.locator('#stock-code')).to_have_value('600001')
            expect(page.locator('#stock-code')).to_be_disabled()
        page.locator('#stock-time').fill(day + 'T09:30:00')
        for field, value in [('quantity', '10'), ('price', '11'), ('fee', '0'), ('reason', '样例复核')]:
            page.locator('#stock-' + field).fill(value)
        risk = page.locator('.purchase-check')
        expect(risk).to_contain_text('原计划')
        if risk.get_by_role('checkbox').count():
            risk.get_by_role('checkbox').check()
        self.button('保存入账').click()


def seed_ledger(ledger):
    ledger.add_funding('deposit', '5000', '2025-01-01T09:00:00', actor='fixture')
    ledger.add_buy(exchange='SH', code='600001', name='样例股票', quantity=100, price='10', fee='0',
                   reason='样例', occurred_at='2025-02-03T11:00:00', actor='fixture')
    bar = ['SH', '600001', '样例股票', '2025-03-31', '11', '12', '10', '11', '10000']
    preview = ledger.preview_daily_bars(workbook({'日K': [ledger.daily_bar_headers(), bar]}))
    ledger.confirm_daily_bars(preview['token'], [2], actor='fixture')


@verified
def check_cash_history(stock):
    page = stock.page
    page.get_by_role('link', name='查看资金明细').click()
    rows = page.locator('.cash-row')
    expect(rows).to_have_count(2)
    expect(rows.first).to_contain_text('-1000.00 元')
    expect(rows.first).to_contain_text('4000.00 元')
    rows.first.click()
    expect(page.locator('.stock-selected h2')).to_contain_text('#2 买入')
    if stock.width <= 700:
        expect(page.locator('.stock-selected')).to_be_focused()
        page.locator('.stock-record[aria-pressed="true"]').click()
        expect(page.locator('.stock-selected')).to_be_focused()
    page.go_back()
    expect(rows.last).to_contain_text('+5000.00 元')
    rows.last.click()
    expect(page.locator('.stock-selected h2')).to_contain_text('#1 转入')
    stock.go('个人炒股系统')
    expect(page.get_by_role('heading', level=1)).to_have_text('股票驾驶舱')
    date = page.locator('#valuation-date')
    date.fill('2025-01-31')
    page.get_by_role('link', name=re.compile('可用资金')).click()
    expect(rows).to_have_count(1)
    with page.expect_download() as cash_book:
        stock.button('导出现金收支明细').click()
    cash_rows = read_workbook(cash_book.value.path().read_bytes())['现金收支明细']
    assert len(cash_rows) == 2 and cash_rows[1][1][-2: ] == ['5000.00', '5000.00']
    page.go_back()
    expect(date).to_have_value('2025-01-31')
    page.get_by_role('link', name='查看成交记录').click()
    expect(page.locator('.historical-cutoff')).to_contain_text('截至 2025-01-31')
    expect(page.locator('.stock-record')).to_have_count(0)
    with page.expect_response(lambda r: 'stock/export-view?' in r.url and 'end=2025-02-28' in r.url):
        page.locator('#export-end').fill('2025-02-28')
    expect(page.locator('.stock-record')).to_have_count(0)
    with page.expect_download() as historical:
        stock.button('导出当前筛选结果').click()
    historical_sheets = read_workbook(historical.value.path().read_bytes())
    assert len(historical_sheets['业务记录']) == 1
    assert ['结束日期', '2025-01-31'] in [cells for _, cells in historical_sheets['查询条件']]
    stock.button('查看当前').click()
    expect(page.locator('.stock-record')).to_have_count(1)
    page.go_back()
    expect(date).to_have_value('2025-01-31')
    stock.go('成交记录')
    expect(page.locator('.historical-cutoff')).to_have_count(0)
    expect(page.locator('.stock-record')).to_have_count(1)


@verified
def check_trade_drafts_and_correction(stock):
    page = stock.page
    stock.go('个人炒股系统')
    stock.button('记一笔成交').click()
    stock.button('取消').click()
    expect(page.locator('.stock-form')).to_have_count(0)
    stock.button('记一笔成交').click()
    page.locator('#stock-quantity').fill('77')
    page.route('**/api/stock', lambda r: r.fulfill(status=503, json={'error': '刷新暂时失败'}), times=1)
    stock.button('刷新').click()
    expect(page.get_by_role('alert').filter(has_text='刷新暂时失败')).to_be_visible()
    expect(page.locator('#stock-quantity')).to_have_value('77')
    stock.button('刷新').click()
    expect(page.get_by_role('alert').filter(has_text='刷新暂时失败')).to_have_count(0)
    expect(page.locator('#stock-quantity')).to_have_value('77')
    stock.go('持仓与自选')
    expect(stock.button('继续填写')).to_be_focused()
    stock.button('继续填写').click()
    expect(page.locator('#stock-quantity')).to_have_value('77')
    page.evaluate('history.back()')
    stock.button('继续填写').click()
    expect(page.locator('#stock-quantity')).to_have_value('77')
    stock.button('取消').click()
    stock.button('放弃修改').click()
    expect(page.locator('.stock-form')).to_have_count(0)
    stock.buy('2025-01-02', True)
    expect(page.locator('.stock-selected h2')).to_contain_text('#3 买入')
    expect(page.locator('.stock-record[aria-pressed=true]')).to_contain_text('#3 买入')
    page.reload()
    expect(page.locator('.stock-selected h2')).to_contain_text('#3 买入')
    with page.expect_download() as downloaded:
        stock.button('导出当前筛选结果').click()
    assert downloaded.value.failure() is None
    page.locator('.stock-record').filter(has_text='#2 买入').click()
    stock.button('更正这笔记录').click()
    page.locator('#history-reason').fill('待核对原因')
    page.evaluate('history.back()')
    stock.button('继续填写').click(timeout=3000)
    expect(page.locator('.stock-selected h2')).to_contain_text('#2 买入')
    expect(page.locator('#history-reason')).to_have_value('待核对原因')
    page.evaluate('history.back()')
    stock.button('放弃修改').click()
    expect(page.locator('.stock-selected h2')).to_contain_text('#3 买入')
    expect(page.locator('#history-reason')).to_have_count(0)
    stock.button('更正这笔记录').click()
    expect(page.locator('#history-field-quantity')).to_have_value('10')
    page.locator('#history-field-quantity').fill('20')
    page.locator('#history-reason').fill('按样例成交单更正')
    page.keyboard.press('Escape')
    expect(stock.button('继续填写')).to_be_visible()
    stock.button('继续填写').click()
    expect(page.locator('#history-field-quantity')).to_have_value('20')
    expect(page.locator('#history-reason')).to_have_value('按样例成交单更正')
    stock.button('保存更正').click()
    expect(page.locator('.stock-selected')).to_contain_text('20 股')


@verified
def check_positions_and_watchlist(stock):
    page = stock.page
    date = page.locator('#valuation-date')
    stock.go('持仓与自选')
    page.locator('.position-row:visible, .holdings-table:visible tbody tr').filter(has_text='样例股票').wait_for()
    with page.expect_download() as stock_list:
        stock.button('导出当前股票列表').click()
    assert stock_list.value.failure() is None
    holdings = read_workbook(stock_list.value.path().read_bytes())['持有股']
    assert holdings[1][1] == ['SH', '600001', '样例股票', '120', '11', '2025-03-31', '1320.00']
    page.locator('.position-row:visible, .holdings-table:visible tbody tr a').filter(has_text='样例股票').click()
    expect(page.get_by_role('heading', level=1)).to_contain_text('个股详情')
    date.fill('2025-03-31')
    stock.buy('2025-03-03', False)
    expect(date).to_have_value('2025-03-31')
    expect(page.locator('main')).to_contain_text('当前 130 股')
    assert '/stock/positions/SH600001/' in page.url
    page.locator('.stock-record').filter(has_text='#4 买入').click()
    expect(page.locator('.stock-selected h2')).to_contain_text('#4 买入')
    page.go_back()
    expect(page.get_by_role('heading', level=1)).to_contain_text('个股详情')
    stock.button('记一笔成交').click()
    page.locator('#stock-kind').click()
    page.locator('.arco-select-option').get_by_text('卖出', exact=True).click()
    for field, value in [('time', '2025-04-03T10:30:00'), ('quantity', '130'), ('price', '12'), ('fee', '0'), ('reason', '样例清仓')]:
        page.locator('#stock-' + field).fill(value)
    stock.button('保存入账').click()
    expect(page.locator('main')).to_contain_text('当前 0 股')
    expect(date).to_have_value('2025-04-03')
    expect(page.locator('main')).to_contain_text('估值日已从 2025-03-31 切换至成交日 2025-04-03')
    assert '/stock/positions/SH600001/' in page.url
    stock.go('持仓与自选')
    stock.button('自选股').click()
    page.locator('.position-row:visible, .holdings-table:visible tbody tr').filter(has_text='样例股票').wait_for()
    with page.expect_download() as stock_list:
        stock.button('导出当前股票列表').click()
    assert stock_list.value.failure() is None
    watchlist = read_workbook(stock_list.value.path().read_bytes())['自选股']
    assert watchlist[1][1] == ['SH', '600001', '样例股票', '0']
    page.locator('.position-row:visible, .holdings-table:visible tbody tr a').filter(has_text='样例股票').click()
    page.go_back()
    expect(stock.button('自选股')).to_have_class(re.compile('.*primary.*'))


@verified
def check_funds_and_profit(stock):
    page = stock.page
    stock.go('资金与权益')
    expect(page.locator('.stock-record').first).to_contain_text('转入')
    stock.button('股息与红股').click()
    expect(page.locator('.stock-record')).to_have_count(0)
    stock.button('逆回购').click()
    expect(page.locator('.repo-card')).to_be_visible()
    stock.go('盈亏分析')
    page.get_by_label('盈亏日期', exact=True).fill('2025-02-10')
    page.get_by_role('link', name='查看个股详情').first.click()
    expect(page.get_by_role('heading', level=1)).to_contain_text('个股详情')
    page.go_back()
    expect(page.get_by_label('盈亏日期', exact=True)).to_have_value('2025-02-10')
    page.get_by_label('盈亏期间', exact=True).click()
    page.locator('.arco-select-option').get_by_text('指定区间', exact=True).click()
    page.get_by_label('开始日期', exact=True).fill('2025-04-01')
    page.get_by_label('结束日期', exact=True).fill('2025-04-30')
    expect(page.locator('.profit')).to_contain_text('2025-04-01 至 2025-04-30')
    with page.expect_download() as profit:
        stock.button('导出本次盈亏分析').click()
    assert profit.value.failure() is None
    sheets = read_workbook(profit.value.path().read_bytes())
    assert sheets['区间盈亏'][1][1][-1] == '130.00'
    assert (['开始日期', '2025-04-01']) in [values for _, values in sheets['查询条件']]
    stock.go('数据管理')
    expect(page.locator('.stock-import')).to_be_visible()
    with page.expect_response(lambda r: 'stock/export-view' in r.url) as preview:
        stock.button('指定导出').click()
    summary = preview.value.json()
    assert 'daily_bars' not in summary and 'records' not in summary
    assert summary['daily_bar_count'] == 1
    expect(page.locator('.result-tools')).to_contain_text(
        f"{summary['record_count']} 条业务记录，1 条行情")
    expect(page.locator('.result-tools')).to_contain_text(summary['profit']['explanation'])
    expect(page.locator('.result-tools')).to_contain_text(summary['formula'])
    page.get_by_text('指定另一组范围导出', exact=True).click()
    with page.expect_download() as specified:
        stock.button('导出指定范围').click()
    assert specified.value.failure() is None
    book = read_workbook(specified.value.path().read_bytes())
    assert len(book['业务记录']) == summary['record_count'] + 1
    assert len(book['日K行情']) == 2 and '2025-03-31' in book['日K行情'][1][1]
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')


@verified
def check_valuation_and_missing_quotes(stock):
    page, ledger = stock.page, stock.ledger
    date = page.locator('#valuation-date')
    stock.go('个人炒股系统')
    date.fill('2025-03-31')
    page.get_by_role('link', name=re.compile('持股价值')).click()
    expect(page.locator('.position-row:visible, .holdings-table:visible tbody tr')).to_contain_text('1430.00')
    page.locator('.position-row:visible, .holdings-table:visible tbody tr a').first.click()
    stock.buy('2025-03-31', False)
    expect(page.locator('main')).to_contain_text('当前 140 股')
    expect(date).to_have_value('2025-03-31')
    date.fill('')
    stock.buy('2025-05-01', False)
    expect(page.locator('main')).to_contain_text('当前 20 股')
    expect(date).to_have_value('')
    for code, label, time in [('600002', '缺价样例', '10:00'), ('600003', '有价样例', '11:00')]:
        ledger.add_buy(exchange='SH', code=code, name=label, quantity=100, price='8', fee='0',
                       reason='样例', occurred_at=f'2025-05-02T{time}:00', actor='fixture')
    bar = ['SH', '600003', '有价样例', '2025-05-02', '8', '8', '8', '8', '10000']
    preview = ledger.preview_daily_bars(workbook({'日K': [ledger.daily_bar_headers(), bar]}))
    ledger.confirm_daily_bars(preview['token'], [2], actor='fixture')
    stock.go('个人炒股系统')
    page.reload()
    page.get_by_role('link', name=re.compile('持有股（3）')).click()
    positions = page.locator('.position-row:visible, .holdings-table:visible tbody tr')
    expect(positions).to_have_count(3)
    expect(positions.nth(0)).to_contain_text('800.00')
    expect(positions.nth(1)).to_contain_text('220.00')
    expect(positions.last).to_contain_text('未估值')
    expect(page.locator('main')).to_contain_text('已估值部分合计 ¥1020.00')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    date.fill('2025-05-03')

    def upload_bar(day):
        bar = ['SH', '600002', '缺价样例', day, '9', '9', '9', '9', '100']
        content = workbook({'日K': [ledger.daily_bar_headers(), bar]})
        page.locator('#daily-file').set_input_files({'name': 'quotes.xlsx', 'mimeType': 'application/octet-stream', 'buffer': content})
        stock.button('确认所选 1 行').click()

    page.get_by_role('link', name='为 SH600002 补行情').click()
    expect(page.locator('main')).to_contain_text('SH600002 · 估值日 2025-05-03')
    upload_bar('2025-05-04')
    expect(date).to_have_value('2025-05-03')
    expect(positions.last).to_contain_text('未估值')


@verified
def check_pending_quote_confirmation(stock):
    page, ledger = stock.page, stock.ledger
    stock.go('盈亏分析')
    page.get_by_label('盈亏期间', exact=True).click()
    page.locator('.arco-select-option').get_by_text('指定区间', exact=True).click()
    page.get_by_label('开始日期', exact=True).fill('2025-05-03')
    page.get_by_label('结束日期', exact=True).fill('2025-05-05')
    page.locator('.profit-row').first.get_by_role('link', name='补行情').first.click()
    expect(page.locator('main')).to_contain_text('SH600002 · 估值日 2025-05-02')
    quote_rows = [['SH', '600002', '缺价样例', day, '9', '9', '9', '9', '100'] for day in ['2025-05-02', '2025-05-06']]
    page.locator('#daily-file').set_input_files({'name': 'missing-prices.xlsx', 'mimeType': 'application/octet-stream',
        'buffer': workbook({'日K': [ledger.daily_bar_headers(), *quote_rows]})})
    quote_checks = page.locator('.quote-import input[type=checkbox]')
    quote_checks.last.uncheck()
    stock.go('成交记录')
    stock.go('数据管理')
    page.get_by_role('link', name=re.compile('继续补行情.*SH600002.*2025-05-02')).click()
    expect(quote_checks.first).to_be_checked()
    expect(quote_checks.last).not_to_be_checked()
    pending = []
    page.route('**/stock/confirm', lambda route: pending.append(route), times=1)
    with page.expect_request('**/stock/confirm'):
        stock.button('确认所选 1 行').click()
    page.get_by_role('link', name='返回原页面').click()
    expect(page.locator('.profit-row').first.get_by_role('link', name='补行情').first).to_be_visible()
    with page.expect_response('**/stock/confirm'):
        pending.pop().continue_()
    expect(page.get_by_label('开始日期', exact=True)).to_have_value('2025-05-03')
    expect(page.get_by_label('结束日期', exact=True)).to_have_value('2025-05-05')
    expect(page.locator('.profit-row').first).to_contain_text('全部股票 · ¥0.00')
    expect(page.locator('.profit-row').get_by_role('link', name='补行情')).to_have_count(0)


@verified
def check_import_and_receipt(stock):
    page, ledger = stock.page, stock.ledger
    stock.go('数据管理')
    page.get_by_text('上传、逐表预览与补齐', exact=True).click()
    headers = ledger.workbook_headers()
    content = workbook({
        '股票成交': [headers['股票成交'], ['买入', 'SH', '600001', '样例股票', '2025-06-02T09:31:00', '10', '11', '0', '样例', '', '', '']],
        '资金': [headers['资金'], ['转入', '100', '2025-06-01T09:00:00', '', '', ''], ['转入', '20', '2025-06-01T09:15:00', '', '', '']],
        '股息': [headers['股息'], ['股息入账', 'SH', '600001', '样例股票', '2025-06-03T10:00:00', '5', '', '', '', '', '']],
    })
    page.locator('#stock-workbook-file').set_input_files({'name': 'mixed.xlsx', 'mimeType': 'application/octet-stream', 'buffer': content})
    for sheet in ['股票成交', '资金', '股息']:
        page.get_by_role('tab', name=re.compile('^' + sheet + ' ')).click()
        page.get_by_label('选择 ' + sheet + ' 第2行').check()
    page.locator('.import-row').get_by_text('查看与补齐本行字段').click()
    repaired = page.get_by_label('股息第2行实际金额', exact=True)
    repaired.fill('6')
    stock.go('持仓与自选')
    stock.go('数据管理')
    expect(page.get_by_role('tab', name=re.compile('^股息 '))).to_have_attribute('aria-selected', 'true')
    expect(stock.button('确认导入所选 3 行')).to_be_visible()
    page.locator('.import-row').get_by_text('查看与补齐本行字段').click()
    expect(repaired).to_have_value('6')
    stock.button('清除预览').click()
    stock.button('保留预览').click()
    page.locator('#stock-workbook-file').set_input_files({'name': 'replacement.xlsx', 'mimeType': 'application/octet-stream', 'buffer': content})
    stock.button('保留预览').click()
    expect(repaired).to_have_value('6')
    page.route('**/api/stock', lambda r: r.fulfill(status=503, json={'error': '回执暂时不可读'}), times=1)
    before = len(ledger.snapshot()['records'])
    confirms = []
    def observe(request):
        if urlsplit(request.url).path.endswith('/stock/workbook-confirm'):
            confirms.append(request.method)
    page.on('request', observe)
    stock.button('确认导入所选 3 行').click()
    expect(page.get_by_text('本批已入账，明细读取失败。请点击刷新重试。', exact=True)).to_be_visible()
    expect(page.get_by_text('未找到此批次的入账记录。', exact=True)).to_have_count(0)
    stock.go('资金与权益')
    stock.button('现金收支明细').click()
    with page.expect_download() as intervening_export:
        stock.button('导出现金收支明细').click()
    assert intervening_export.value.failure() is None
    stock.go('数据管理')
    page.get_by_role('link', name='查看最近一次入账明细').click()
    expect(page.get_by_text('本批已入账，明细读取失败。请点击刷新重试。', exact=True)).to_be_visible()
    with page.expect_response('**/api/stock') as retry:
        stock.button('刷新').click()
    assert retry.value.request.method == 'GET' and retry.value.status == 200
    receipt = page.locator('.batch-receipt')
    expect(receipt).to_contain_text('本次已导入 3 行')
    for group in ('成交', '资金', '权益'):
        expect(receipt.get_by_role('region', name=group, exact=True).get_by_role('link')).to_have_count(1)
    expect(receipt).to_contain_text('6 元')
    page.remove_listener('request', observe)
    assert confirms == ['POST']
    assert len(ledger.snapshot()['records']) == before + 3


def configure_test_logs(server):
    # Do not write temporary receipt identifiers from request URLs to test logs.
    server.RequestHandlerClass.log_request = lambda *args, **kwargs: None
    report_error = server.handle_error

    def handle_error(request, address):
        # Reloading or leaving a page can cancel its in-flight requests.
        if not isinstance(sys.exc_info()[1], (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            report_error(request, address)

    server.handle_error = handle_error


def run_case(browser, width, folder, after_import):
    password = secrets.token_urlsafe(20)
    server = create_server(port=0, account=Account('fixture', password),
                           data_file=Path(folder) / f'fixture-{width}.json')
    configure_test_logs(server)
    ledger = server.RequestHandlerClass.stock_module.ledger
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        seed_ledger(ledger)
        base = f'http://127.0.0.1:{server.server_port}/mywellife/'
        with browser.new_context(viewport={'width': width, 'height': 900}) as context:
            page = context.new_page()
            stock = StockSession(page, ledger, base, width)
            errors = []
            page.on('pageerror', lambda error: errors.append(type(error).__name__))
            page.goto(base)
            page.get_by_label('账户名', exact=True).fill('fixture')
            page.get_by_label('密码', exact=True).fill(password)
            stock.button('登录').click()
            expect(page.get_by_role('heading', level=1)).to_have_text('总驾驶舱')
            check_cash_history(stock)
            check_trade_drafts_and_correction(stock)
            check_positions_and_watchlist(stock)
            check_funds_and_profit(stock)
            check_valuation_and_missing_quotes(stock)
            check_pending_quote_confirmation(stock)
            check_import_and_receipt(stock)
            after_import(stock)
            assert not errors, errors
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def run_stock_scenarios(widths, after_import):
    if not __debug__:
        raise RuntimeError('Stock tests require Python assertions')
    with sync_playwright() as playwright:
        with playwright.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH')) as browser:
            for width in widths:
                with tempfile.TemporaryDirectory() as folder:
                    run_case(browser, width, folder, after_import)
