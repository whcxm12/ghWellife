"""Stock drill-down, imports, bookmarks and browser history on desktop and mobile."""

import re
from urllib.parse import parse_qs, urlsplit

from browser_fixture import signed_in
from outcome import verified
from playwright.sync_api import expect

from mywellife.xlsx import workbook
from stock_flow import run_stock_scenarios


@verified
def check_receipt_links(stock):
    page = stock.page
    receipt = page.locator('.batch-receipt')
    for label in ['买入', '转入', '股息入账']:
        row = receipt.get_by_role('link', name=re.compile('^' + label))
        record_number = re.search(r'#\d+', row.inner_text()).group()
        row.click()
        expect(page.locator('.stock-selected h2')).to_contain_text(record_number + ' ' + label)
        stock.button('返回').click()
        expect(receipt).to_contain_text('本次已导入 3 行')
    page.reload()
    expect(receipt).to_contain_text('股票成交 第 2 行')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')


@verified
def check_bookmark_returns(stock):
    page, ledger, base = stock.page, stock.ledger, stock.base
    ledger.add_watchlist('SH', '600004', '自选示例', actor='fixture')
    dividend = next(r['id'] for r in ledger.snapshot()['records'] if r['kind'] == 'dividend')
    bookmarks = [
        ('stock/funds/?record=' + str(dividend), 'stock/funds/', 'equity'),
        ('stock/funds/?record=1', 'stock/funds/', 'funding'),
        ('stock/trades/?record=2', 'stock/trades/', None),
        ('stock/positions/SH600004/?', 'stock/positions/', 'watch'),
        ('stock/positions/SH600001/?', 'stock/positions/', None),
    ]
    for entry, path, tab in bookmarks:
        direct = page.context.new_page()
        try:
            direct.goto(base + 'app/' + entry + ('&' if 'record=' in entry else '') + 'cutoff=2025-06-30')
            direct.get_by_role('button', name='返回', exact=True).click()
            expect(direct).to_have_url(re.compile('/app/' + path + r'\?'))
            direct.wait_for_function("!new URLSearchParams(location.search).has('record')")
            query = parse_qs(urlsplit(direct.url).query)
            assert query.get('cutoff') == ['2025-06-30'] and 'record' not in query
            assert query.get('tab') == ([tab] if tab else None)
        finally:
            direct.close()


@verified
def check_workbook_replacement(stock):
    page = stock.page
    headers = stock.ledger.workbook_headers()
    receipt = page.locator('.batch-receipt')
    stock.go('数据管理')
    page.get_by_text('上传、逐表预览与补齐', exact=True).click()
    replacement = workbook({'资金': [headers['资金'], ['转入', '123', '2025-08-01T09:00:00', '', '', '']]})

    def set_workbook(name):
        page.locator('#stock-workbook-file').set_input_files({'name': name, 'mimeType': 'application/octet-stream', 'buffer': replacement})

    set_workbook('preview.xlsx')
    check = page.get_by_label('选择 资金 第2行')
    check.check()
    set_workbook('replace.xlsx')
    stock.button('替换文件').click()
    expect(check).not_to_be_checked()
    expect(page.locator('.stock-import')).to_contain_text('replace.xlsx')
    check.check()
    stock.button('清除预览').click()
    page.get_by_role('dialog').get_by_role('button', name='清除预览').click()
    expect(page.get_by_role('heading', name='导入预览（尚未入账）')).to_have_count(0)
    check_bookmark_returns(stock)

    set_workbook('pending.xlsx')
    check.check()
    pending = []
    page.route('**/stock/workbook-confirm', lambda route: pending.append(route), times=1)
    with page.expect_request('**/stock/workbook-confirm'):
        stock.button('确认导入所选 1 行').click()
    stock.go('持仓与自选')
    with page.expect_response('**/stock/workbook-confirm'):
        pending.pop().continue_()
    expect(page.get_by_role('heading', level=1)).to_have_text('持仓与自选')
    stock.go('数据管理')
    page.get_by_role('link', name='查看最近一次入账明细').click()
    expect(receipt).to_contain_text('123 元')
    page.reload()
    expect(receipt).to_contain_text('本次已导入 1 行')


@verified
def check_quote_preview(stock):
    page, ledger = stock.page, stock.ledger
    stock.go('数据管理')
    stock.button('日 K 行情').click()
    page.get_by_text('导入不复权日K', exact=True).click()
    quote_rows = [['SH', '600002', '缺价样例', day, '9', '9', '9', '9', '100'] for day in ['2025-08-04', '2025-08-05']]
    quote_file = {'name': 'two-quotes.xlsx', 'mimeType': 'application/octet-stream',
                'buffer': workbook({'日K': [ledger.daily_bar_headers(), *quote_rows]})}
    page.locator('#daily-file').set_input_files(quote_file)
    quote_checks = page.locator('.quote-import input[type=checkbox]')
    quote_checks.last.uncheck()
    stock.go('持仓与自选')
    stock.go('数据管理')
    expect(quote_checks.first).to_be_checked()
    expect(quote_checks.last).not_to_be_checked()
    page.locator('#daily-file').set_input_files(quote_file)
    expect(stock.button('保留预览')).to_be_focused()
    stock.button('保留预览').click()
    stock.button('清除行情预览').click()
    stock.button('保留预览').click()
    expect(quote_checks.last).not_to_be_checked()
    stock.button('确认所选 1 行').click()
    expect(page.locator('.quote-import')).to_contain_text('日K已导入')
    imported = {r['date'] for r in ledger.snapshot()['daily_bars']}
    assert '2025-08-04' in imported and '2025-08-05' not in imported


@verified
def check_cutoff_history(stock):
    page, base, width = stock.page, stock.base, stock.width
    date = page.locator('#valuation-date')
    if width == 1440:
        stock.go('总驾驶舱')
        expect(page.locator('#main-navigation nav').get_by_role('link', name='成交记录', exact=True)).to_be_visible()
        stock.go('成交记录')
        expect(page.get_by_role('heading', level=1)).to_have_text('成交记录')
    page.goto(base + 'app/stock/positions/SH600001/?cutoff=2025-01-01')
    stock.buy('2025-01-01', False)
    expect(date).to_have_value('2025-01-01')
    expect(page.locator('main')).to_contain_text('当前 10 股')
    # The two history entries share a path. Only the valuation cutoff changes.
    page.goto(base + 'app/stock/?cutoff=2025-01-31')
    expect(date).to_have_value('2025-01-31')
    stock.go('个人炒股系统')
    expect(date).to_have_value('')
    stock.button('记一笔成交').click()
    page.locator('#stock-quantity').fill('37')
    date.fill('2025-01-31')
    stock.button('继续填写').click()
    expect(date).to_have_value('')
    expect(page).to_have_url(re.compile(r'/stock/$'))
    expect(page.locator('#stock-quantity')).to_have_value('37')
    page.evaluate('history.back()')
    expect(stock.button('继续填写')).to_be_focused()
    stock.button('继续填写').click()
    expect(date).to_have_value('')
    expect(page.locator('#stock-quantity')).to_have_value('37')

    page.evaluate('history.back()')
    stock.button('放弃修改').click()
    expect(date).to_have_value('2025-01-31')
    expect(page.locator('.stock-form')).to_have_count(0)

    page.go_forward()
    expect(date).to_have_value('')
    stock.button('记一笔成交').click()
    page.evaluate('history.back()')
    expect(date).to_have_value('2025-01-31')
    expect(page.locator('dialog[open], .stock-form')).to_have_count(0)


@verified
def check_dashboard_payload(stock):
    page = stock.page
    with page.expect_response('**/api/stock') as loading:
        page.goto(stock.base + 'app/stock/')
    expect(page.locator('.stock-content .metrics')).to_contain_text('持股价值')
    expect(page.get_by_text('正在读取股票账本…', exact=True)).to_have_count(0)
    payload = loading.value.json()
    assert payload['daily_bars'] == [] and payload['audit'] == []
    assert payload['market_value'] == stock.ledger.snapshot()['market_value']
    with page.expect_response('**/api/stock?cutoff=2025-03-31') as detail, page.expect_response('**/api/stock/export-view?*') as filtered:
        page.goto(stock.base + 'app/stock/positions/SH600001/?cutoff=2025-03-31')
    expect(page.locator('.stock-content')).to_contain_text('价格日期 2025-03-31')
    expect(page.get_by_role('img', name='日K及成交量图')).to_have_count(0)
    expect(page.get_by_text('查看实际行情数据', exact=True)).to_have_count(0)
    assert detail.value.request.headers['x-stock-view'] == 'workspace'
    assert detail.value.json()['daily_bars'] == filtered.value.json()['daily_bars'] == []
    expect(page.locator('.stock-record').first).to_be_visible()
    expect(stock.button('所有周期')).to_be_visible()


def check_navigation(stock):
    check_receipt_links(stock)
    check_workbook_replacement(stock)
    check_quote_preview(stock)
    check_dashboard_payload(stock)
    check_cutoff_history(stock)


def check_visible_detail(page, number, count):
    expect(page.locator('.stock-record')).to_have_count(count)
    detail = page.locator('.stock-selected')
    heading = detail.locator('h2')
    expect(heading).to_contain_text(f'#{number} 买入')
    expect(detail).to_be_focused()
    page.evaluate('document.fonts.ready')
    page.evaluate('new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
    expect(heading).to_be_in_viewport(ratio=1)
    top = page.locator('.topbar').bounding_box()
    assert heading.bounding_box()['y'] >= top['y'] + top['height']


@verified
def cash_detail(width):
    with signed_in(mobile=True, with_trade=True) as (page, base, handler):
        page.set_viewport_size(dict(width=width, height=844 if width == 390 else 900))
        date = page.locator('#valuation-date')
        for count in (1, 8):
            if count > 1:
                for day in range(11, 18):
                    handler.stock_module.ledger.add_buy(
                        exchange='SH', code='600001', name='样例', quantity=10, price='10', fee='0',
                        reason='样例', occurred_at=f'2026-05-{day}T10:20:00', actor='fixture')
                page.goto(base + 'app/stock/')
                date.fill('2026-05-31')
                page.get_by_role('link', name=re.compile('可用资金')).tap()
                expect(page.locator('main')).to_contain_text('截至 2026-05-31')
            else:
                page.get_by_role('link', name='查看资金明细').tap()
            rows = page.locator('.cash-row')
            expect(rows).to_have_count(count + 1)
            row = rows.nth(count - 1)
            expect(row).to_contain_text('买入 #2')
            row.evaluate("el => el.scrollIntoView({block:'center'})")
            origin, position = page.url, page.evaluate('scrollY')
            assert 'tab=cash' in origin and (count == 1 or position > 0)
            row.tap()
            check_visible_detail(page, 2, count)
            page.locator('.stock-record[aria-pressed="true"]').tap()
            check_visible_detail(page, 2, count)
            page.go_back()
            expect(page).to_have_url(origin)
            expect(rows).to_have_count(count + 1)
            if count > 1:
                expect(page.locator('main')).to_contain_text('截至 2026-05-31')
            page.wait_for_function('y => Math.abs(scrollY - y) <= 1', arg=position)


@verified
def personal_review(width):
    with signed_in(mobile=width < 600, with_trade=True) as (page, base, handler):
        page.set_viewport_size(dict(width=width, height=900))
        ledger = handler.stock_module.ledger
        bar = ['SH','600001','样例','2026-05-11','11','11','11','11','10']
        preview = ledger.preview_daily_bars(workbook({'日K':[ledger.daily_bar_headers(),bar]}))
        ledger.confirm_daily_bars(preview['token'],[2],actor='fixture')
        urls = []
        page.on('request', lambda r: urls.append(r.url) if '/api/stock' in r.url else None)
        api = base+'api/stock/review'
        with page.expect_response(api) as received:
            page.goto(base+'app/stock/profit/?tab=review')
        section = page.locator('.review')
        def click(name):
            section.get_by_role('button', name=name, exact=True).click()
        expect(section.locator('.rank')).to_have_count(1)
        assert urls == [api] and 'no-store' in received.value.headers['cache-control']
        assert '600001' not in received.value.text() and 'journal' not in received.value.json()
        section.locator('.rank').click()
        click('返回选中行')
        section.get_by_role('checkbox').check()
        expect(section).to_contain_text('已扣 S01')
        click('全部恢复')
        for tab in ('持仓周期','加仓复盘','持有与退出','决策记录'):
            click(tab)
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        with page.expect_response(api) as names:
            click('显示证券名称')
        assert 'journal' not in names.value.json()
        click('显示金额')
        click('补记决策')
        section.get_by_label('新增依据').fill('浏览器模拟')
        click('保存复盘版本')
        expect(section).to_contain_text('1 个决策版本')
        click('查看与补记')
        expect(section.get_by_label('新增依据')).to_have_value('浏览器模拟')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        page.evaluate("window.dispatchEvent(new Event('blur'))")
        expect(section).to_contain_text('复盘已隐藏')
        expect(section).not_to_contain_text('浏览器模拟')
        click('重新查看匿名复盘')
        expect(section).to_contain_text('请依次开启')
        click('盈亏来源')
        expect(section).not_to_contain_text('样例')
        pending = []
        page.route(api, lambda route: pending.append(route))
        with page.expect_request(api):
            click('显示证券名称')
        page.wait_for_function("document.querySelector('.review [role=status]') !== null")
        click('隐藏数据')
        with page.expect_response(api):
            pending[0].continue_()
        expect(section).to_contain_text('复盘已隐藏')
        page.unroute(api)
        click('重新查看匿名复盘')
        expect(section.locator('.rank')).to_have_count(1)
        page.keyboard.press('Escape')
        expect(section).to_contain_text('复盘已隐藏')


@verified
def discipline_review(width):
    with signed_in(mobile=width<600,with_trade=True) as (page,base,handler):
        ledger = handler.stock_module.ledger
        for day in ('11','12'):
            ledger.add_buy(exchange='SH',code='600001',name='样例',price='9',quantity=10,fee='0',
                           occurred_at=f'2026-05-{day}T10:00:00',reason='模拟',actor='test')
        page.set_viewport_size(dict(width=width,height=900))
        def hit(name):
            page.get_by_role('button',name=name,exact=True).click()
        page.goto(base+'app/stock/trades/')
        hit('记一笔成交')
        for k,v in dict(time='2026-05-13T10:00:00',code='600001',name='样例',price='8',
                        quantity='10',fee='1',reason='模拟成交').items():
            page.locator('#stock-'+k).fill(v)
        risk = page.locator('.purchase-check')
        expect(risk).to_contain_text('第 3 次加仓')
        hit('显示预算明细')
        expect(risk).to_contain_text('1261.00')
        page.get_by_text('记录决策依据（可选）',exact=True).click()
        page.get_by_label('新增依据').fill('模拟新增证据')
        page.get_by_label('周期累计投入上限').fill('1200')
        expect(risk).to_contain_text('超出上限')
        page.get_by_label('若判断错误').fill('模拟可承受范围')
        check = risk.get_by_role('checkbox')
        check.check()
        page.locator('#stock-reason').fill('模拟理由修改')
        expect(check).not_to_be_checked()
        check.check()
        page.get_by_label('新增依据').fill('核实后的模拟依据')
        expect(check).not_to_be_checked()
        check.check()
        page.locator('#stock-fee').fill('2')
        expect(check).not_to_be_checked()
        expect(risk).to_contain_text('1262.00')
        check.check()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        with page.expect_response(base+'api/stock/record') as result:
            hit('保存入账')
        assert result.value.status==200
        expect(page.locator('.stock-selected h2')).to_contain_text('买入')
        with page.expect_response(base+'api/stock/review') as masked:
            page.goto(base+'app/stock/profit/?tab=review')
        assert '模拟可承受范围' not in masked.value.text() and 'journal' not in masked.value.json()
        hit('交易纪律')
        expect(page.locator('.discipline')).to_contain_text('3 次加仓')
        page.get_by_label('复盘月份').fill('2026-05')
        hit('按月复盘')
        expect(page.locator('.review')).to_contain_text('2026-05-01 至 2026-05-31')
        expect(page.locator('.discipline')).to_contain_text('缺价')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        hit('显示证券名称')
        hit('显示金额')
        hit('决策记录')
        hit('查看与补记')
        page.locator('.review .item details summary').first.click()
        expect(page.locator('.review .item details').first).to_contain_text('模拟可承受范围')
        page.keyboard.press('Escape')
        expect(page.locator('.review')).not_to_contain_text('模拟可承受范围')


@verified
def stock_layout():
    """Long security names, amounts and upload names must stay inside the stock workspace."""
    with signed_in() as (page, base, handler):
        ledger = handler.stock_module.ledger
        title = '样例' + 'LongFund2026' * 7
        ledger.add_funding('deposit', '9876543210.65', '2026-05-01T10:00:00', actor='fixture')
        ledger.add_buy(exchange='SH', code='600001', name=title, quantity=100, price='10',
                       fee='0', reason='样例', occurred_at='2026-05-10T10:20:00', actor='fixture')
        ledger.add_watchlist('SH', '600002', title, actor='fixture')
        routes = [('positions/SH600001/', '个股详情'), ('positions/?tab=watch', title),
                  ('trades/?record=3', '更正这笔记录'), ('', '总资产'),
                  ('funds/?tab=cash', '变动后余额'), ('data/?view=quotes', '导入不复权日K')]
        for route, label in routes:
            page.set_viewport_size(dict(width=1440, height=900))
            page.goto(base + 'app/stock/' + route)
            expect(page.locator('.stock-content')).to_be_visible()
            expect(page.locator('.stock-workspace')).to_contain_text(label)
            if route.startswith('data/'):
                page.get_by_text(label, exact=True).click()
                row = ['SH', '600001', title, '2026-05-12', '9', '9', '9', '9', '100']
                page.locator('#daily-file').set_input_files({
                    'name': title + '.xlsx', 'mimeType': 'application/octet-stream',
                    'buffer': workbook({'日K': [ledger.daily_bar_headers(), row]})})
                expect(page.locator('.quote-import')).to_contain_text(title + '.xlsx')
            for width in (1440, 1024, 901, 769, 768, 390, 320):
                page.set_viewport_size(dict(width=width, height=900))
                assert page.evaluate('document.documentElement.scrollWidth') <= width, (route, width)
                if not route or route.startswith('funds/'):
                    amounts = page.locator('.metrics strong' if not route else '.cash-row b')
                    expect(amounts.first).to_be_visible()
                    assert amounts.evaluate_all("""els => els.every(el => {
                        const range = document.createRange()
                        range.selectNodeContents(el)
                        return range.getClientRects().length === 1 && el.scrollWidth <= el.clientWidth
                    })"""), (route, width)
        for route in ('trades/', 'funds/?tab=equity', 'data/?view=export'):
            page.goto(base + 'app/stock/' + route)
            if route.startswith('data/'):
                page.get_by_text('指定另一组范围导出', exact=True).click()
                page.locator('#export-custom-stock').click()
                page.locator('.arco-select-option:visible').filter(has_text='SH600001').first.click()
            else:
                page.locator('.stock-export select').first.select_option('SH600001')
            selected = page.locator('.selected-stock')
            expect(selected).to_contain_text('SH600001 · ' + title)
            for width in (769, 320):
                page.set_viewport_size(dict(width=width, height=900))
                expect(selected).to_be_visible()
                assert selected.evaluate('el => el.scrollWidth <= el.clientWidth')
                assert page.evaluate('document.documentElement.scrollWidth') <= width, (route, width)


if __name__ == '__main__':
    stock_layout()
    for size in (1440, 768, 390, 320):
        personal_review(size)
        discipline_review(size)
    for size in (390, 320):
        cash_detail(size)
    run_stock_scenarios((1440, 390, 320), check_navigation)
