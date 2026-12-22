"""Recovery, preflight, scope and template acceptance over a local browser."""
from browser_fixture import button, login, local_app, inject
from outcome import verified
from playwright.sync_api import expect
from task_extensions import uncertain, saved, fits
from task_workflows import read


def confirm(page):
    page.once('dialog',lambda d:d.accept())
    button(page,'确认变更').click()


@verified
def recycle(page,base,width):
    page.goto(base+'app/projects/1/')
    page.get_by_text('删除或转换项目',exact=True).click()
    scope=page.get_by_label('操作范围')
    expect(scope).to_have_value('single')
    scope.select_option('cascade')
    button(page,'预览变更').click()
    expect(page.locator('.change')).to_contain_text('影响目标 1 项')
    page.once('dialog',lambda d:d.dismiss())
    button(page,'确认变更').click()
    assert len(read(page,base)['projects'])==3
    fits(page,width)
    uncertain(page)
    confirm(page)
    button(page,'核实保存结果').click()
    expect(page.locator('h1')).to_have_text('该事项已删除')
    page.goto(base+'app/tasks/1/')
    expect(page.locator('h1')).to_have_text('该事项已删除')
    page.get_by_role('link',name='前往回收站').click()
    page.get_by_label('回收类型').select_option('project')
    page.get_by_label('回收关键词').fill('整卷')
    page.get_by_label('删除日期').fill('2026-12-21')
    page.get_by_text('恢复选项',exact=True).click()
    scope.select_option('group')
    button(page,'预览变更').click()
    inject(page,'workspace/action',400)
    confirm(page)
    expect(page.locator('#content')).to_contain_text('模拟读取失败')
    expect(scope).to_have_value('group')
    confirm(page)
    saved(page)
    data=read(page,base)
    assert len(data['projects'])==3 and not data['deleted']
    assert data['tasks'][0]['project_id']==1


@verified
def outcome(page,base,width):
    page.goto(base+'app/goals/1/')
    page.get_by_label('执行范围').select_option('selected')
    page.get_by_label('指定任务 · 第一章').check()
    uncertain(page)
    button(page,'保存本期范围').click()
    button(page,'核实范围').click()
    expect(page.locator('.scope')).to_contain_text('本期 0 / 1')
    page.locator('.scope').get_by_role('button',name='第一章',exact=True).tap()
    expect(button(page,'编辑任务')).to_be_visible()
    button(page,'完成本项').press('Enter')
    expect(page.locator('.scope')).to_contain_text('本期 1 / 1 · 整体 1 / 2')
    expect(page.locator('#content')).to_contain_text('已达成')
    page.reload()
    expect(page.locator('.scope')).to_contain_text('本期 1 / 1 · 整体 1 / 2')
    fits(page,width)
    assert read(page,base)['projects'][0]['progress']['percent']==50


@verified
def convert(page,base,width):
    page.goto(base+'app/projects/1/')
    page.get_by_text('删除或转换项目',exact=True).click()
    page.get_by_label('操作范围').select_option('demote')
    button(page,'预览变更').click()
    expect(page.locator('.change')).to_contain_text('子章节')
    expect(button(page,'确认变更')).to_be_disabled()
    page.goto(base+'app/tasks/1/')
    page.get_by_text('升级为项目',exact=True).click()
    page.get_by_label('保留原任务作为首项').check()
    button(page,'预览变更').click()
    button(page,'取消变更').click()
    assert len(read(page,base)['projects'])==3
    button(page,'预览变更').click()
    uncertain(page)
    confirm(page)
    button(page,'核实保存结果').click()
    saved(page)
    data=read(page,base)
    assert data['tasks'][0]['project_id']==4
    page.goto(base+'app/projects/4/')
    expect(page.locator('#content')).to_contain_text('来源任务 #1')
    fits(page,width)


@verified
def template(page,base,width,tm):
    page.goto(base+'app/maintenance-rules/')
    button(page,'新增维护规则').click()
    page.fill('#rule-title','模板周规则')
    page.get_by_label('星期四').check()
    page.fill('#rule-clock','')
    button(page,'预览期次').click()
    expect(page.locator('.arco-modal:visible')).to_contain_text('请填写到期时间')
    page.fill('#rule-clock','15:30')
    page.get_by_text('任务模板与计划日',exact=True).click()
    page.get_by_label('计划提前天数').fill('2')
    button(page,'预览期次').click()
    expect(page.locator('.arco-modal:visible')).to_contain_text('请先提前生成任务')
    page.fill('#rule-lead','3')
    page.get_by_label('任务说明',exact=True).fill('保留个人修改')
    page.get_by_label('任务权重').fill('2')
    button(page,'预览期次').click()
    expect(page.locator('.arco-modal:visible')).to_contain_text('计划 2026-12-22')
    button(page,'保存维护规则').click()
    button(page,'模板周规则').click()
    task=tm.get_task(3)
    tm.edit_task(3,tm.daily_plan_task_version(3),'个人名称',task['description'],None,
                 task['planned_date'],task['due_at'])
    button(page,'修改规则').click()
    page.get_by_text('任务模板与计划日',exact=True).click()
    page.get_by_label('任务权重').fill('5')
    page.get_by_label('同步未完成任务').check()
    button(page,'预览期次').click()
    expect(page.locator('.arco-modal:visible')).to_contain_text('保留个人修改 名称')
    expect(button(page,'保存维护规则')).to_be_disabled()
    page.get_by_label('已核对同步范围').check()
    fits(page,width)
    uncertain(page)
    button(page,'保存维护规则').click()
    button(page,'重新核实结果').click()
    saved(page)
    item=read(page,base)['tasks'][-1]
    assert item['title']=='个人名称' and item['weight']==5


def main():
    for width in (1440,768,390,320):
        with local_app() as (server,browser,base,secret):
            tm=server.RequestHandlerClass.task_management
            tm.create_project('整卷')
            tm.create_project('子章节',parent_project_id=1)
            tm.create_project('外部')
            tm.create_task('第一章',project_id=1)
            tm.create_task('下一章',project_id=2)
            tm.create_goal('day','2026-12-21','阅读','验收','qualitative')
            tm.update_goal_member(1,'project_ids',1,True)
            page=browser.new_page(viewport=dict(width=width,height=860),has_touch=True,is_mobile=width<=768)
            page.set_default_timeout(5000)
            try:
                login(page,base+'app/projects/',secret,mobile=width<=768)
                expect(button(page,'新建项目')).to_be_visible()
                recycle(page,base,width)
                outcome(page,base,width)
                convert(page,base,width)
                template(page,base,width,tm)
            finally:
                page.close()


if __name__=='__main__':
    main()
