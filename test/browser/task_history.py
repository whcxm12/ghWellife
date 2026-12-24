"""Correction preview, rule instance ownership and plan order via real local HTTP."""
from datetime import timedelta
from browser_fixture import NOW,button,login,local_app,inject
from outcome import verified
from playwright.sync_api import expect
from task_extensions import uncertain,saved,fits
from task_workflows import read


@verified
def history(page,base,width):
    page.goto(base+'app/tasks/1/')
    page.get_by_label('投入日期').fill('2026-12-20')
    page.get_by_label('本次投入分钟').fill('15')
    page.once('dialog',lambda d:d.dismiss())
    button(page,'登记投入').click()
    expect(page.locator('#content')).to_contain_text('已取消，本次未保存。')
    assert not read(page,base)['tasks'][0]['effort']
    page.once('dialog',lambda d:d.accept())
    button(page,'登记投入').click()
    expect(page.locator('#content')).to_contain_text('累计 15 分钟')
    page.get_by_text('更正历史记录',exact=True).click()
    page.get_by_label('更正日期').fill('2026-12-20')
    button(page,'预览历史差异').click()
    page.get_by_label('当日计划 ·').check()
    page.get_by_label('更正原因').fill('复核原始记录')
    fits(page,width)
    page.once('dialog',lambda d:d.accept())
    uncertain(page)
    button(page,'确认更正所选记录').click()
    button(page,'核实保存结果').click()
    expect(page.locator('.correction h4')).to_contain_text('复核原始记录')
    history=page.request.get(base+'api/task-data?date=2026-12-20').json()
    assert history['tasks'][0]['minutes']==15
    assert read(page,base)['corrections'][0]['goals']==[]


@verified
def occurrence(page,base,width):
    page.goto(base+'app/maintenance-rules/1/')
    expect(page.locator('#content')).to_contain_text('下次生成')
    page.get_by_text('已生成 1 期',exact=True).click()
    fits(page,width)
    page.goto(base+'app/tasks/3/')
    page.get_by_text('解除本次执行关联',exact=True).click()
    page.once('dialog',lambda d:d.dismiss())
    button(page,'确认解除关联').press('Enter')
    assert read(page,base)['tasks'][2]['maintenance_rule_id']==1
    inject(page,'workspace/action',400)
    page.once('dialog',lambda d:d.accept())
    button(page,'确认解除关联').click()
    expect(page.locator('#content')).to_contain_text('模拟读取失败')
    page.once('dialog',lambda d:d.accept())
    button(page,'确认解除关联').click()
    expect(page.locator('#content')).to_contain_text('已解除执行关联')
    page.reload()
    expect(page.locator('#content')).to_contain_text('原维护规则')
    assert read(page,base)['rules'][0]['history']['rows'][0]['detached']


@verified
def ordered(page,base,width):
    page.goto(base+'app/daily-plan/')
    expect(page.locator('.today-panel .task-title')).to_have_text(['急项','昨日工作','维护'])
    expect(page.locator('.today-panel')).to_contain_text('已超出可用时间')
    fits(page,width)
    button(page,'昨日未完成').click()
    expect(page.locator('.previous h3')).to_have_text('昨日工作')
    page.once('dialog',lambda d:d.accept())
    button(page,'重排到今天').click()
    saved(page)
    row=read(page,base)['tasks'][0]
    assert row['planned_date']=='2026-12-21' and row['due_at']=='2026-12-21T16:00'
    page.get_by_label('搜索任务',exact=True).fill('不存在')
    button(page,'重置查询').click()
    expect(page.locator('.today-panel .task-title')).to_have_count(3)
    fits(page,width)


def main():
    for width in (1440,768,390,320):
        with local_app() as (server,browser,base,secret):
            tm=server.RequestHandlerClass.task_management
            tm.create_goal('day','2026-12-20','上期','完成','qualitative')
            tm.create_task('昨日工作',goal_ids=[1],due_at='2026-12-21T16:00',estimate_minutes=45)
            tm.generate_daily_plan(NOW-timedelta(days=1))
            tm.settle_goals(NOW)
            tm.create_task('急项',immediate_response=True)
            tm.save_schedule(NOW,dict(title='维护',frequency='daily',lead_days=0,due_time='18:00'))
            tm.save_daily_plan_settings(2,1,'06:00',30)
            tm.generate_daily_plan(NOW)
            page=browser.new_page(viewport=dict(width=width,height=850),is_mobile=width<=768,has_touch=True)
            page.set_default_timeout(5000)
            try:
                login(page,base+'app/tasks/',secret,mobile=width<=768)
                expect(button(page,'四象限')).to_be_visible()
                history(page,base,width)
                occurrence(page,base,width)
                ordered(page,base,width)
            finally:page.close()


if __name__=='__main__':
    main()
