"""Run against the built application from the repository root with Playwright installed."""
import os
import secrets
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from outcome import verified
from playwright.sync_api import sync_playwright, expect
from mywellife.app import Account, create_server
from mywellife.task_api import BEIJING

def seed(server, now):
    tm = server.RequestHandlerClass.task_management
    for title in ('梳理本周项目里程碑', '完成年度阅读笔记', '户外慢跑', '整理家庭支出', '复盘上周目标', '晨间拉伸'):
        task = tm.create_task_from_idea(tm.create_idea(title)['id'])
        tm.set_task_planned_date(task['id'], now.date().isoformat())
        if task['id'] <= 2:
            tm.save_task_priority_override(task['id'], 'important_not_urgent')
        else:
            tm.set_task_due_at(task['id'], '2026-12-21T18:00')
    tm.create_completion_maintenance_rule('例行维护', now.date().isoformat(), 7, 0)
    tm.generate_maintenance_tasks(now)
    tm.generate_daily_plan(now)
    periods = tm.get_goal_period_context(now)
    tm.create_goal('week', periods['current_week'], '完成五次运动', '运动记录', 'quantitative', '5')
    tm.create_goal('month', periods['current_month'], '年度计划复盘', '完成复盘', 'qualitative')

def capture(page, label):
    if path := os.getenv('OUTPUT_DIR'):
        Path(path).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(path) / (label + '.png')), full_page=True)

@verified
def check_login_and_plan(page, base, secret):
    page.goto(base + 'daily-plan/')
    page.fill('#username', 'fixture')
    page.fill('#password', secret)
    page.get_by_role('button', name='登录').click()
    expect(page.get_by_role('heading', name='今日计划',exact=True)).to_be_visible()
    expect(page).to_have_url(base+'app/daily-plan/')
    page.get_by_role('button',name='完成：例行维护',exact=True).click()
    expect(page.get_by_text('下次到期日为 2026-12-28',exact=False)).to_be_visible()
    page.get_by_role('button',name='取消完成').click()
    page.reload()
    expect(page.get_by_role('button',name='完成：例行维护',exact=True)).to_be_enabled()
    remove=page.get_by_role('button',name='移出：户外慢跑',exact=True)
    page.route('**/api/task-data',lambda route: route.fulfill(status=503,json={'error':'计划读取失败'}),times=1)
    remove.click()
    expect(page.get_by_text('已保存，请重新加载计划核对结果。')).to_be_visible()
    expect(remove).to_be_disabled(timeout=1500)
    page.get_by_role('button',name='重新加载',exact=True).click()
    page.get_by_role('button',name='加入：户外慢跑',exact=True).click()
    expect(remove).to_be_enabled()


@verified
def check_dashboard(page, base):
    page.goto(base + 'app/')
    expect(page.get_by_role('heading', name='总驾驶舱')).to_be_visible()
    page.set_viewport_size({'width':768, 'height':900})
    menu = page.get_by_role('button', name='菜单', exact=True)
    menu.click()
    expect(page.get_by_role('navigation', name='主导航')).to_be_visible()
    page.keyboard.press('Escape')
    expect(menu).to_be_focused()
    page.set_viewport_size({'width':1440,'height':1040})

    expect(page.get_by_role('link', name='查看逆回购')).to_be_visible(timeout=1600)
    expect(page.get_by_role('link', name='今日大石头', exact=False)).to_be_visible()
    capture(page, 'dashboard')
    progress=page.locator('.home-metrics .summary-card').first.locator('strong')
    expect(progress).to_have_text('0 / 6')
    rocks = page.get_by_role('link', name='今日大石头', exact=False).locator('strong')
    before = rocks.inner_text()
    assert int(before.strip().removesuffix('项')) > 0
    page.get_by_role('button', name='完成：梳理本周项目里程碑', exact=True).click()
    expect(page.get_by_text('已保存，已重新读取实际计划。')).to_be_visible()
    expect(progress).to_have_text('1 / 6')
    expect(page.locator('.home-metrics .metric-ring')).to_have_text('17%')
    expect(rocks).to_have_text(before)
    expect(page.get_by_role('link', name='今日大石头', exact=False)).to_contain_text('已完成 1 项')
    page.reload()
    page.get_by_role('button', name='已完成', exact=True).click()
    page.get_by_role('button', name='撤销完成：梳理本周项目里程碑', exact=True).click()
    expect(page.get_by_text('今天还没有已完成任务。')).to_be_visible()
    expect(rocks).to_have_text(before)
    expect(progress).to_have_text('0 / 6')
    page.goto(base + 'app/daily-plan/')
    expect(page.locator('.daily-metrics .metric-ring')).to_have_text('0%')
    expect(page.locator('#content .task-title').first).to_be_visible()
    capture(page,'today')
    page.set_viewport_size({'width':768,'height':900})
    menu.click()
    expect(page.locator('#main-navigation a[aria-current="page"]')).to_be_focused()
    page.keyboard.press('Escape')
    expect(menu).to_be_focused()
    page.set_viewport_size({'width':1440,'height':1040})


@verified
def check_workspaces(page, base):
    page.goto(base+'app/tasks/')
    nav = page.locator('#main-navigation')
    nav.get_by_role('link', name='回收站', exact=True).click()
    expect(page.locator('#content h1')).to_have_text('回收站')
    nav.get_by_role('link', name='任务列表', exact=True).click()
    page.get_by_role('button', name='全部任务', exact=True).click()
    page.fill('#task-query','没有匹配的名字')
    page.get_by_role('button', name='重置搜索').click()
    expect(page.locator('#task-query')).to_have_value('')

    page.goto(base+'app/goals/')
    page.get_by_role('button', name='登记目标', exact=True).click(timeout=1700)
    expect(page.locator('#goal-title')).to_be_visible()
    page.keyboard.press('Escape')
    page.goto(base+'app/goals/#create-month-title')
    expect(page.locator('#goal-title')).to_be_visible()
    expect(page.locator('#goal-period')).to_have_value('2026-12')
    page.goto(base+'app/summaries/')
    page.get_by_role('button', name='自动总结设置').click()
    expect(page.locator('#summary-time')).to_be_visible()


@verified
def check_stock_filters(page, base):
    page.goto(base+'app/stock/trades/?cutoff=2026-12-15&start=2026-12-01&kind=buy')
    expect(page.locator('#export-start')).to_have_value('2026-12-01')
    page.get_by_role('button', name='重置筛选').click(timeout=1500)
    expect(page.locator('#export-start')).to_have_value('')
    assert 'cutoff=2026-12-15' in page.url and 'kind=' not in page.url
    page.goto(base+'app/stock/data/')
    page.get_by_role('button', name='指定导出').click()
    expect(page.locator('#export-start')).to_be_visible()
    page.get_by_role('button', name='操作追溯', exact=True).click()
    expect(page.locator('#export-start')).not_to_be_visible()


@verified
def check_model_changes(page, base):
    page.goto(base+'app/settings/ai/')
    page.get_by_role('button',name='新增模型',exact=True).click(timeout=1600)
    page.fill('#model-name','演示配置')
    page.fill('#model-url','https://fixture.invalid/v1')
    page.fill('#model-id','example')
    page.fill('#model-key',secrets.token_hex(14))
    page.get_by_role('button',name='保存模型').click()
    page.get_by_role('button',name='编辑 演示配置').click()
    expect(page.locator('#model-key')).to_have_value('')
    page.fill('#model-name','已调整配置')
    page.get_by_role('button',name='保存模型').click()
    undo=page.get_by_role('button',name='退回此次编辑')
    undo.click()
    page.get_by_role('button',name='取消退回').click()
    expect(page.get_by_role('button',name='编辑 已调整配置')).to_be_visible()
    undo.click()
    page.get_by_role('button',name='确认退回').click()
    expect(page.get_by_role('button',name='编辑 演示配置')).to_be_visible()
    page.get_by_role('button',name='新增模型',exact=True).click()
    page.fill('#model-name','备用配置')
    page.fill('#model-url','https://fixture.invalid/v1')
    page.fill('#model-id','fallback')
    page.fill('#model-key',secrets.token_hex(14))
    page.get_by_role('button',name='保存模型').click()
    page.get_by_role('button',name='编辑 备用配置').click()
    page.fill('#model-order','1')
    page.get_by_role('button',name='保存模型').click()
    expect(undo).to_be_visible()
    entry=page.locator('.model-audit li').first
    entry.locator('summary').click()
    expect(entry.locator('details p')).to_have_text('调用顺序')
    page.get_by_role('button',name='编辑 备用配置').click()
    page.fill('#model-name','新备用配置')
    page.get_by_role('button',name='保存模型').click()
    expect(undo).to_have_count(2)
    undo.last.click()
    expect(page.get_by_text('其他模型',exact=False)).to_be_visible()
    with page.expect_response('**/api/models/undo') as conflict:
        page.get_by_role('button',name='确认退回').click()
    assert conflict.value.status == 409
    expect(page.get_by_text('后续模型配置已变更',exact=False)).to_be_visible()
    expect(page.get_by_role('button',name='编辑 新备用配置')).to_be_visible()


@verified
def check_read_recovery(page, base):
    page.goto(base+'app/daily-plan/?focus=rocks')
    page.get_by_role('button',name='清除筛选').click()
    expect(page.get_by_role('heading',name='候选任务',exact=False)).to_be_visible()
    page.reload()
    expect(page.get_by_role('heading',name='候选任务',exact=False)).to_be_visible()
    page.goto(base+'app/goals/#create-week-title')
    page.fill('#goal-title','登记一个周目标')
    page.fill('#goal-criterion','完成一次回顾')
    def fail_read(route):
        route.fulfill(status=503, json={'error':'列表读取失败'})
    page.route('**/api/goals', fail_read, times=1)
    page.get_by_role('button',name='保存目标').click()
    expect(page.get_by_text('目标已保存',exact=True)).to_be_visible()
    expect(page.get_by_role('button',name='保存目标')).to_have_count(0)
    page.get_by_role('button',name='重试',exact=True).click()
    expect(page.get_by_role('heading',name='登记一个周目标')).to_be_visible()
    page.goto(base+'app/summaries/')
    page.fill('#summary-content','尚未提交的总结')
    page.get_by_role('button', name='自动总结设置').click()
    page.fill('#summary-time','21:05')
    page.route('**/api/summary?date=*', fail_read, times=1)
    page.get_by_role('button',name='保存生成时间').click()
    expect(page.get_by_text('自动总结时间已保存')).to_be_visible()
    expect(page.get_by_role('button',name='重试读取设置')).to_be_visible()
    page.get_by_role('button', name='自动总结设置').click()
    expect(page.locator('#summary-time')).to_have_value('21:05')
    page.keyboard.press('Escape')
    page.get_by_role('button',name='重试读取设置').click()
    expect(page.get_by_role('button',name='重试读取设置')).to_have_count(0)
    expect(page.locator('#summary-content')).to_have_value('尚未提交的总结')
    page.route('**/api/summary?date=*', fail_read, times=1)
    page.get_by_role('button',name='保存总结').click()
    expect(page.get_by_text('总结已保存，采用本人最后保存的版本')).to_be_visible()
    page.get_by_role('button',name='重试',exact=True).click()
    expect(page.locator('#summary-content')).to_have_value('尚未提交的总结')
    page.goto(base+'app/stock/data/?start=2026-12-01')
    expect(page.locator('#export-start')).to_have_value('2026-12-01')
    page.get_by_role('button', name='重置筛选').click()
    expect(page.locator('#export-start')).to_have_value('')
    page.goto(base+'app/unknown/')
    expect(page.get_by_role('heading',name='页面未找到')).to_be_visible()


@verified
def check_failed_reads(page, base):
    def fail_read(route):
        route.fulfill(status=503, json={'error': '读取失败'})

    page.goto(base+'app/summaries/2026-12-21/')
    expect(page.locator('#summary-content')).to_have_value('尚未提交的总结')
    page.fill('#summary-date', '2026-12-20')
    save = page.get_by_role('button', name='保存总结')
    expect(save).to_be_disabled()
    page.route('**/api/summary?date=2026-12-20', fail_read, times=1)
    page.get_by_role('button', name='查看日期').click()
    expect(page.get_by_role('button', name='重试', exact=True)).to_be_visible()
    expect(save).to_be_disabled()
    page.get_by_role('button', name='返回 2026-12-21').click()
    expect(page.locator('#summary-content')).to_have_value('尚未提交的总结')

    page.goto(base+'app/tasks/')
    page.locator('#main-navigation').get_by_role('link', name='想法管理').click()
    page.fill('#idea-text', '一次提交只应有一条记录')
    page.route('**/api/workspace', fail_read, times=1)
    page.get_by_role('button', name='保存想法').click()
    page.get_by_role('button', name='重试', exact=True).click()
    expect(page.locator('#idea-text')).to_have_value('')
    expect(page.get_by_text('一次提交只应有一条记录', exact=True)).to_have_count(1)


@verified
def check_responsive(page, base):
    sizes=(1440,768,390,320)
    pages={'':'今日主要任务','daily-plan/':'候选任务','tasks/':'全部任务','goals/':'周期目标',
           'summaries/':'补写草稿','settings/ai/':'模型改动日志','stock/':'持股价值',
           'stock/positions/':'持有股','stock/trades/':'筛选条件','stock/funds/':'现金收支明细',
           'stock/profit/':'区间股票盈亏','stock/data/':'六类工作簿导入'}
    for path,ready in pages.items():
        page.goto(base+'app/'+path)
        expect(page.locator('#content')).to_contain_text(ready)
        for width in sizes:
            page.set_viewport_size({'width':width,'height':960})
            page.evaluate('document.fonts.ready')
            page.evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
            size=page.evaluate('document.documentElement.scrollWidth')
            assert size <= width+1,(width,path,size)
            if width in (1440,320,390):
                capture(page,(path.strip('/').replace('/','-') or 'home')+'-'+str(width))
    print('Responsive checks',len(sizes)*len(pages))


def check(page, base, secret):
    page.set_default_timeout(4500)
    check_login_and_plan(page, base, secret)
    check_dashboard(page, base)
    check_workspaces(page, base)
    check_stock_filters(page, base)
    check_model_changes(page, base)
    check_read_recovery(page, base)
    check_failed_reads(page, base)
    check_responsive(page, base)


def main():
    now = datetime(2026,12,21,14,0,tzinfo=BEIJING)
    secret = secrets.token_urlsafe(20)
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        with create_server(port=0, account=Account('fixture', secret), now=now,
                           base_path='/nested/life/', data_file=Path(temp)/'test.json') as server:
            seed(server, now)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH'))
            try:
                page = browser.new_page()
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                check(page, f'http://127.0.0.1:{server.server_port}/nested/life/', secret)
                assert not errors, errors
                print('Workbench OK')
            finally:
                browser.close()
                server.shutdown()
                thread.join()

if __name__ == '__main__':
    main()
