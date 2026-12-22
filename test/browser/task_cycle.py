"""Cycle decisions with actual HTTP rereads and ambiguous delivery."""
from browser_fixture import NOW, button, login, local_app, inject
from outcome import verified
from playwright.sync_api import expect
from task_extensions import uncertain, saved, fits
from task_workflows import read


@verified
def carry(page,base,width):
    page.goto(base+'app/goals/1/')
    expect(page.locator('.cycle')).to_contain_text('期末结果')
    page.get_by_label('查看当前进展').check()
    button(page,'结转未完成任务').click()
    page.get_by_label('目标显示名').fill('接着做')
    inject(page,'workspace/action',400)
    button(page,'确认结转').click()
    expect(page.get_by_label('目标显示名')).to_have_value('接着做')
    page.get_by_text('模拟读取失败',exact=False).first.wait_for()
    fits(page,width)
    uncertain(page)
    button(page,'确认结转').click()
    button(page,'核实目标操作').click()
    page.get_by_role('link',name='查看结转目标').click()
    button(page,'编辑目标').click()
    page.get_by_label('目标显示名').fill('显示名')
    button(page,'保存目标修改').click()
    expect(page.locator('.goal-grid h2').first).to_have_text('显示名')
    assert read(page,base)['tasks'][0]['title']=='保留原名'
    page.once('dialog',lambda d:d.accept())
    button(page,'删除本期目标').click()
    page.get_by_role('link',name='前往回收站恢复目标').click()
    button(page,'恢复目标').click()
    saved(page)
    assert not read(page,base)['removed_goals']


@verified
def pause(page,base,width):
    page.goto(base+'app/maintenance-rules/1/')
    page.get_by_label('未来未开始的任务').select_option('pause')
    uncertain(page)
    button(page,'暂停规则').click()
    button(page,'核实保存结果').click()
    page.get_by_label('同时恢复本次联动暂停').check()
    fits(page,width)
    button(page,'启用规则').click()
    expect(button(page,'暂停规则')).to_be_visible()
    page.once('dialog',lambda d:d.accept())
    button(page,'删除规则').click()
    page.get_by_role('link',name='前往回收站恢复规则').click()
    button(page,'恢复规则并保持暂停').click()
    saved(page)
    assert read(page,base)['rules'][0]['paused']


@verified
def quadrants(page,base,width):
    page.goto(base+'app/tasks/?filter=all&q=保留')
    button(page,'四象限').press('Enter')
    move=page.locator('#move-1')
    expect(move).to_have_value('')
    move.select_option('important_urgent')
    expect(button(page,'恢复自动')).to_be_visible()
    expect(move).to_be_focused()
    fits(page,width)
    button(page,'恢复自动').click()
    expect(move).to_have_value('')
    if width==1440:
        page.locator('.grid article').drag_to(page.locator('.grid section').first)
        expect(button(page,'恢复自动')).to_be_visible()
    button(page,'列表视图').click()
    expect(page.locator('#task-query')).to_have_value('保留')
    assert read(page,base)['tasks'][0]['priority_override']==('important_urgent' if width==1440 else '')


@verified
def day(page,base,width):
    page.goto(base+'app/tasks/2/')
    button(page,'设为日目标').click()
    button(page,'取消').click()
    assert 2 not in read(page,base)['day_targets']
    button(page,'设为日目标').click()
    button(page,'仅设目标').click()
    expect(button(page,'移除日目标')).to_be_visible()
    assert 2 in read(page,base)['removed_ids']
    button(page,'移除日目标').click()
    button(page,'移除目标，保留计划').click()
    button(page,'设为日目标').click()
    fits(page,width)
    uncertain(page)
    button(page,'加入并设为日目标').click()
    button(page,'核实保存结果').click()
    expect(button(page,'移除日目标')).to_be_visible()
    assert read(page,base)['plan_ids'].count(2)==1
    page.goto(base+'app/tasks/')
    button(page,'新建任务').click()
    page.fill('#edit-title','同一项')
    page.get_by_label('设为日目标',exact=True).check()
    page.get_by_label('加入今日计划',exact=True).check()
    button(page,'保存任务').click()
    saved(page)
    data=read(page,base)
    ident=data['tasks'][-1]['id']
    assert data['plan_ids'].count(ident)==1 and ident in data['day_targets']


def main():
    for width in (1440,768,390,320):
        with local_app() as (server,browser,base,secret):
            tm=server.RequestHandlerClass.task_management
            tm.create_goal('day','2026-12-20','以前','完成','qualitative')
            tm.create_task('保留原名',goal_ids=[1])
            tm.create_task('手动移出',due_at='2026-12-21T11:00')
            tm.settle_goals(NOW)
            tm.save_schedule(NOW,dict(title='重复任务',frequency='daily',lead_days=2,due_time='15:00'))
            tm.generate_daily_plan(NOW)
            tm.remove_task_from_daily_plan('2026-12-21',2)
            page=browser.new_page(viewport=dict(width=width,height=860),has_touch=True,is_mobile=width<=768)
            page.set_default_timeout(5000)
            try:
                login(page,base+'app/tasks/',secret,mobile=width<=768)
                expect(button(page,'四象限')).to_be_visible()
                carry(page,base,width)
                pause(page,base,width)
                quadrants(page,base,width)
                day(page,base,width)
            finally:
                page.close()


if __name__=='__main__':
    main()
