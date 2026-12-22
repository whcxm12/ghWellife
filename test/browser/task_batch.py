"""Exercise the second dependency frontier against a real isolated server."""
from browser_fixture import local_app, button, login, inject, NOW
from playwright.sync_api import expect
from outcome import verified


def lose_response(page):
    def save(route):
        assert route.fetch().ok
        route.abort()
    page.route('**/api/workspace/action',save,times=1)
    page.route('**/api/workspace/receipt?*',lambda route:route.abort(),times=1)


@verified
def project_tree(page, base, width):
    page.goto(base + "app/projects/")
    button(page, "新建项目").click()
    title = page.get_by_label("项目名称", exact=True)
    expect(title).to_be_focused()
    title.fill("   ")
    button(page, "保存项目").click()
    expect(page.locator("#content")).to_contain_text("请填写项目名称")
    name = f"四层项目{width}"
    title.fill(name)
    page.get_by_label("母项目", exact=False).select_option("3")
    button(page, "保存项目").click()
    page.get_by_role("link", name=name).click()
    expect(page.locator(".tree")).to_contain_text("未开始")
    button(page, "编辑项目").click()
    page.get_by_label("说明", exact=True).fill("说明" * 60)
    page.get_by_label("母项目", exact=False).select_option(label="顶层")
    button(page, "保存项目").click()
    expect(page.get_by_text("随同移动", exact=False)).to_be_visible()
    lose_response(page)
    button(page, "确认移动").click()
    button(page,'核实保存结果').click()
    expect(page.locator(".tree")).to_contain_text("母项目 · 顶层")
    page.reload()
    expect(page.locator(".tree")).to_contain_text("说明" * 60)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    button(page, "返回项目管理").click()
    expect(page.get_by_role("link", name=name)).to_be_visible()


@verified
def task_create(page, base, width):
    page.goto(base + 'app/tasks/')
    trigger = button(page, '新建任务')
    trigger.tap() if width <= 768 else trigger.click()
    title = page.locator('#edit-title')
    expect(title).to_be_focused()
    title.fill(' ')
    button(page, '保存任务').click()
    expect(page.locator('.arco-drawer')).to_contain_text('请填写任务名称')
    name = f'连续创建{width}'
    title.fill(name)
    page.select_option('#edit-project','1')
    page.fill('#edit-planned','2026-12-22')
    page.fill('#edit-due','2026-12-21T13:10')
    expect(page.locator('.arco-drawer')).to_contain_text('计划执行日晚于到期日')
    page.fill('#edit-weight','0')
    button(page,'保存并继续新建').click()
    expect(page.locator('.arco-drawer')).to_contain_text('权重须大于零')
    page.fill('#edit-weight','2.5')
    page.fill('#edit-next','下一项')
    page.get_by_label('即时响应',exact=True).check()
    inject(page,'workspace/action',400)
    button(page, '保存并继续新建').click()
    expect(page.locator('.arco-drawer [role=alert]').first).to_be_visible()
    expect(title).to_have_value(name)
    inject(page,'workspace',503)
    button(page,'保存并继续新建').click()
    expect(page.locator('.arco-drawer')).to_contain_text('上一项已保存，任务列表和详情刷新失败')
    page.locator('.arco-drawer').get_by_text('重试读取').click()
    expect(title).to_have_value('')
    expect(page.locator('#edit-project')).to_have_value('1')
    expect(page.locator('#edit-weight')).to_have_value('1')
    expect(page.locator('#edit-next')).to_have_value('')
    title.fill('暂存')
    button(page,'取消编辑').click()
    button(page,'继续填写').click()
    expect(title).to_have_value('暂存')
    button(page,'取消编辑').click()
    button(page,'放弃修改').click()
    expect(title).not_to_be_visible()
    rows = page.request.get(base+'api/workspace').json()['tasks']
    hits = [row for row in rows if row['title'] == name]
    assert len(hits)==1 and hits[0]['weight']==2.5 and hits[0]['immediate_response']
    assert hits[0]['project_id']==1 and hits[0]['entry']=='tasks'
    page.goto(base+'app/daily-plan/')
    button(page,'新建任务').click()
    expect(page.locator('#edit-planned')).to_have_value('2026-12-21')
    assert page.evaluate('document.documentElement.scrollWidth') <= width
    page.fill('#edit-weight','')
    title.fill('今日'+name)
    lose_response(page)
    button(page, '保存任务').click()
    button(page,'核实保存结果').click()
    expect(title).not_to_be_visible()
    rows=page.request.get(base+'api/workspace').json()['tasks']
    assert any(t['title']=='今日'+name and t['entry']=='today' for t in rows)


@verified
def goal_periods(page, base, width):
    page.goto(base+'app/goals/')
    period = page.get_by_label('查询周期')
    expect(period).to_have_value('day')
    period.select_option('year')
    page.reload()
    expect(period).to_have_value('year')
    button(page,'层级视图').click()
    page.locator('.periods summary').first.click()
    expect(page.locator('.periods')).to_contain_text('跨级日目标')
    page.get_by_label('目标名称查询').fill('不存在')
    button(page,'清除条件').click()
    period.select_option('day')
    button(page,'下一日').click()
    expect(page.locator('.periods')).to_contain_text('2026-12-22')
    button(page,'回到当前').click()
    page.get_by_label('目标名称查询').fill('核对分页')
    page.get_by_label('完成状态').select_option('open')
    page.get_by_label('排序').select_option('name')
    button(page,'下一页').click()
    expect(page.locator('.periods')).to_contain_text('核对分页11')
    page.locator('.periods').get_by_text('重置',exact=True).click()
    expect(page.get_by_label('目标名称查询')).to_have_value('')
    button(page,'登记目标').click()
    name = f'新建目标{width}'
    page.fill('#goal-title',name)
    page.fill('#goal-criterion','标准'*80)
    inject(page,'workspace/action',400)
    button(page,'保存目标').click()
    expect(page.locator('.arco-drawer [role=alert]').first).to_be_visible()
    expect(page.locator('#goal-title')).to_have_value(name)
    lose_response(page)
    button(page,'保存目标').click()
    button(page,'核实保存结果').click()
    expect(page.get_by_role('heading',name=name)).to_be_visible()
    page.get_by_label('调整上级').select_option('1')
    button(page,'保存上级').click()
    expect(page.locator('#content')).to_contain_text('上级目标已保存')
    result=page.request.get(base+'api/goals').json()
    assert [g['parent_goal_id'] for g in result['goals'] if g['title']==name]==[1]
    assert page.evaluate('document.documentElement.scrollWidth') <= width
    button(page,'目标总览').click()
    expect(period).to_have_value('day')


@verified
def weekly_schedule(page, base, width):
    page.goto(base+'app/maintenance-rules/')
    button(page,'新增维护规则').click()
    name=f'每周维护{width}'
    title=page.locator('#rule-title')
    expect(title).to_be_visible()
    title.fill(name)
    expect(page.locator('#rule-clock')).to_have_value('18:00')
    expect(page.locator('#rule-lead')).to_have_value('0')
    button(page,'预览期次').click()
    expect(page.get_by_text('请至少选择一个星期')).to_be_visible()
    expect(button(page,'保存维护规则')).to_be_disabled()
    for day in '一三五':
        page.get_by_label('星期'+day).check()
    button(page,'预览期次').click()
    expect(page.get_by_text('立即生成 1 项',exact=False)).to_be_visible()
    expect(page.locator('.arco-modal [role=status] p')).to_have_count(5)
    assert not any(r['title']==name for r in page.request.get(base+'api/workspace').json()['rules'])
    assert page.evaluate('document.documentElement.scrollWidth')<=width
    inject(page,'workspace/action',400)
    button(page,'保存维护规则').click()
    expect(page.locator('.arco-modal:visible [role=alert]')).to_contain_text('模拟读取失败')
    expect(title).to_have_value(name)
    lose_response(page)
    button(page,'保存维护规则').click()
    button(page,'重新核实结果').click()
    button(page,name).click()
    expect(page.locator('#content')).to_contain_text('2026-12-21 18:00')
    button(page,'修改规则').click()
    expect(page.get_by_label('星期三')).to_be_checked()
    button(page,'取消').click()
    data=page.request.get(base+'api/workspace').json()
    assert len([t for t in data['tasks'] if t['title']==name])==1


def main():
    with local_app() as (server, browser, base, secret):
        tm = server.RequestHandlerClass.task_management
        tm.create_goal('year','2026','年度目标','标准','qualitative')
        tm.create_goal('day','2026-12-21','跨级日目标','标准','qualitative',parent_goal_id=1)
        for i in range(1,12):
            tm.create_goal('day','2026-12-21',f'核对分页{i:02}','标准','qualitative')
        for i in range(3):
            tm.create_project(f"上级{i+1}", parent_project_id=i or None)
        for width in (1440, 768, 390, 320):
            page = browser.new_page(viewport={"width":width,"height":860},has_touch=True,is_mobile=width<=768)
            page.set_default_timeout(4000)
            try:
                login(page, base+"app/projects/", secret, mobile=width<=768)
                expect(page.locator(".tree")).to_be_visible()
                project_tree(page, base, width)
                task_create(page, base, width)
                goal_periods(page, base, width)
                weekly_schedule(page, base, width)
            finally:
                page.close()


if __name__ == "__main__":
    main()
