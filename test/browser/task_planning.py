"""Exercise real task, project, goal and rule writes with independent re-reads."""
from browser_fixture import NOW, button, login, local_app, inject
from outcome import verified
from playwright.sync_api import expect
from task_extensions import uncertain, saved, fits
from task_workflows import read


@verified
def bulk(page,base,width,tm):
    page.goto(base+'app/tasks/')
    button(page,'批选本页').press('Enter')
    page.get_by_label('批量操作').select_option('project')
    page.get_by_label('新归属').select_option('1')
    button(page,'预览批量影响').click()
    expect(page.locator('.bulk')).to_contain_text('有效 2 项')
    expect(button(page,'确认有效清单')).to_be_disabled()
    button(page,'取消预览').click()
    assert all(not t['project_id'] for t in read(page,base)['tasks'])
    button(page,'预览批量影响').click()
    page.get_by_label('我已核对以上影响').check()
    tm.transition(2,'in_progress',NOW)
    button(page,'确认有效清单').click()
    expect(page.locator('#content')).to_contain_text('本批未保存')
    expect(page.get_by_label('新归属')).to_have_value('1')
    assert not read(page,base)['tasks'][0]['project_id']
    button(page,'预览批量影响').click()
    page.get_by_label('我已核对以上影响').check()
    fits(page,width)
    uncertain(page)
    button(page,'确认有效清单').click()
    button(page,'核实保存结果').click()
    expect(button(page,'取消批选')).not_to_be_visible()
    assert all(t['project_id']==1 for t in read(page,base)['tasks'])


@verified
def effort(page,base,width):
    page.goto(base+'app/tasks/1/')
    page.get_by_label('本次投入分钟').fill('90')
    page.get_by_label('投入说明').fill('工作记录'*45)
    inject(page,'workspace/action',400)
    button(page,'登记投入').click()
    expect(page.locator('#content')).to_contain_text('模拟读取失败')
    expect(page.get_by_label('本次投入分钟')).to_have_value('90')
    uncertain(page)
    button(page,'登记投入').click()
    button(page,'核实保存结果').click()
    expect(page.locator('#content')).to_contain_text('预计 2 小时 · 累计 1 小时 30 分钟')
    page.get_by_text('投入明细 · 1 笔').click()
    fits(page,width)
    button(page,'完成并记录').click()
    page.get_by_label('尚未登记的投入分钟').fill('30')
    button(page,'提交完成记录').click()
    expect(button(page,'撤销完成')).to_be_visible()
    page.reload()
    expect(page.locator('#content')).to_contain_text('累计 2 小时')
    assert len(read(page,base)['tasks'][0]['effort'])==2


@verified
def closure(page,base,width):
    page.goto(base+'app/projects/1/')
    expect(page.locator('.tree')).to_contain_text('结项前')
    page.goto(base+'app/tasks/2/')
    button(page,'快速完成').click()
    expect(button(page,'撤销完成')).to_be_visible()
    page.goto(base+'app/projects/1/')
    expect(page.locator('.tree')).to_contain_text('待确认')
    page.get_by_label('我确认预期成果已经达成').check()
    button(page,'完成项目').click()
    expect(button(page,'重新打开项目')).to_be_visible()
    button(page,'新建项目任务').tap()
    page.fill('#edit-title','重开测试')
    messages=[]
    def cancel(d):
        messages.append(d.message)
        d.dismiss()
    page.once('dialog',cancel)
    button(page,'保存任务').click()
    expect(page.locator('.arco-drawer')).to_contain_text('已取消')
    assert '一并重开' in messages[0] and '执行项目' in messages[0]
    assert len(read(page,base)['tasks'])==2
    expect(page.locator('#edit-title')).to_have_value('重开测试')
    page.once('dialog',lambda d:d.accept())
    button(page,'保存任务').click()
    expect(button(page,'完成项目')).to_be_visible()
    fits(page,width)
    assert read(page,base)['projects'][0]['status']=='active'


@verified
def ideas(page,base,width):
    page.goto(base+'app/ideas/')
    page.fill('#idea-text','原始想法')
    button(page,'保存想法').click()
    for n in ('一','二'):
        button(page,'建立任务').click()
        expect(page.locator('#edit-title')).to_have_value('原始想法')
        page.fill('#edit-title','衍生任务'+n)
        if n=='一':uncertain(page)
        button(page,'保存任务').click()
        if n=='一':button(page,'核实保存结果').click()
        expect(page.locator('#edit-title')).not_to_be_visible()
        page.get_by_role('link',name='建立项目').click()
        page.fill('#project-title','衍生项目'+n)
        button(page,'建立项目').click()
        expect(page.get_by_role('link',name='衍生项目'+n)).to_be_visible()
        page.goto(base+'app/ideas/')
    button(page,'想法详情').click()
    page.get_by_label('已有事项').select_option('1')
    button(page,'添加关联').click()
    expect(page.locator('.ideas')).to_contain_text('任务 3 · 项目 2')
    fits(page,width)
    page.once('dialog',lambda d:d.accept())
    button(page,'删除想法').click()
    expect(page.locator('.ideas article')).to_have_count(0)
    page.goto(base+'app/tasks/recycle/')
    button(page,'恢复想法').click()
    saved(page)
    state=read(page,base)
    assert len(state['tasks'])==5 and len(state['projects'])==3
    assert state['idea_records'][0]['projects']==[2,3]


@verified
def composition(page,base,width):
    page.goto(base+'app/goals/1/')
    page.locator('.work:visible summary').click()
    button(page,'从目标新建任务').click()
    page.fill('#edit-title','取消项')
    button(page,'加入目标草稿').click()
    expect(page.locator('#edit-title')).not_to_be_visible()
    button(page,'取消组合').click()
    assert len(read(page,base)['tasks'])==5
    page.locator('.work:visible').get_by_label('重开测试',exact=False).first.check()
    button(page,'从目标新建项目').click()
    page.get_by_label('新项目名称').fill('目标下级')
    page.get_by_label('组合项目名称').fill('组合成果')
    expect(page.locator('.work:visible')).to_contain_text('保留所属')
    fits(page,width)
    uncertain(page)
    button(page,'确认关联工作').click()
    button(page,'核实关联结果').click()
    expect(page.get_by_role('link',name='组合成果')).to_be_visible()
    page.reload()
    page.get_by_role('link',name='组合成果').click()
    expect(button(page,'目标 · 1')).to_be_visible()
    projects=read(page,base)['projects']
    assert len(projects)==5 and projects[-1]['goal_ids']==[1]
    assert projects[-1]['task_links'][0]['counted']


@verified
def backlog(page,base,width):
    page.goto(base+'app/maintenance-rules/')
    button(page,'新增维护规则').click()
    page.fill('#rule-title','限制积压')
    page.select_option('#rule-frequency','completion_based')
    page.fill('#rule-clock','14:00')
    button(page,'预览期次').click()
    expect(page.locator('.arco-modal:visible')).to_contain_text('请重选未来的到期时间')
    page.select_option('#rule-frequency','daily')
    page.fill('#rule-clock','15:00')
    page.fill('#rule-lead','5')
    page.get_by_label('上一期未完成时').check()
    button(page,'预览期次').click()
    expect(page.locator('.arco-modal:visible')).to_contain_text('立即生成 1 项')
    fits(page,width)
    uncertain(page)
    button(page,'保存维护规则').click()
    button(page,'重新核实结果').click()
    button(page,'限制积压').click()
    expect(page.locator('#content')).to_contain_text('积压 1 期')
    assert read(page,base)['rules'][0]['limit_backlog']


def main():
    for width in (1440,768,390,320):
        with local_app() as (server,browser,base,secret):
            tm=server.RequestHandlerClass.task_management
            tm.create_project('执行项目')
            tm.create_task('首项',estimate_minutes=120)
            tm.create_task('次项')
            tm.create_goal('month','2026-12','月目标','验收','qualitative')
            page=browser.new_page(viewport=dict(width=width,height=860),has_touch=True,is_mobile=width<=768)
            page.set_default_timeout(5000)
            try:
                login(page,base+'app/projects/',secret,mobile=width<=768)
                expect(button(page,'新建项目')).to_be_visible()
                bulk(page,base,width,tm)
                effort(page,base,width)
                closure(page,base,width)
                ideas(page,base,width)
                composition(page,base,width)
                backlog(page,base,width)
            finally:
                page.close()


if __name__=='__main__':
    main()
