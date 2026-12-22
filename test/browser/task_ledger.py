"""Workload totals, authorized audit details and undo with ambiguous responses."""
from browser_fixture import NOW,button,login,local_app,inject
from outcome import verified
from playwright.sync_api import expect
from task_extensions import uncertain,fits
from task_workflows import read


@verified
def totals(page,base,width):
    page.goto(base+'app/daily-plan/')
    panel=page.locator('.workload')
    expect(panel).to_contain_text('当日工作量 · 1 项')
    expect(panel).to_contain_text('已超出每日可用时间')
    panel.locator('summary').press('Enter')
    expect(panel.locator('details div')).to_have_count(3)
    for n in range(3):
        expect(panel.locator('details div').nth(n)).to_contain_text('实际 3 小时')
    fits(page,width)
    page.goto(base+'app/summaries/')
    expect(panel).to_contain_text('实际 3 小时')
    fits(page,width)


@verified
def changes(page,base,width,tm):
    page.goto(base+'app/settings/ai/')
    ledger=page.locator('.ledger')
    select=page.get_by_label('记录类型')
    select.select_option('effort')
    view=button(page,'核对影响').first
    inject(page,'workspace/changes?*',503)
    view.click()
    expect(ledger).to_contain_text('模拟读取失败')
    expect(select).to_have_value('effort')
    view.press('Enter')
    undo=button(page,'撤回此次变更')
    expect(undo).to_be_visible()
    fits(page,width)
    page.once('dialog',lambda d:d.dismiss())
    undo.click()
    assert read(page,base)['tasks'][0]['today_minutes']==180
    uncertain(page)
    page.once('dialog',lambda d:d.accept())
    undo.click()
    button(page,'核实撤回结果').click()
    expect(ledger).to_contain_text('已新增撤回记录')
    assert read(page,base)['tasks'][0]['today_minutes']==120
    tm.save_task_next_action(1,'待核对')
    page.reload()
    select.select_option('task')
    view.click()
    expect(undo).to_be_visible()
    tm.save_task_next_action(1,'其他窗口')
    page.once('dialog',lambda d:d.accept())
    undo.click()
    expect(ledger).to_contain_text('后续记录已变化')
    assert read(page,base)['tasks'][0]['next_action']=='其他窗口'
    page.context.clear_cookies()
    view.click()
    expect(page.locator('#username')).to_be_visible()
    expect(ledger).not_to_be_visible()


def main():
    for width in (1440,768,390,320):
        with local_app() as (server,browser,base,secret):
            tm=server.RequestHandlerClass.task_management
            for i in range(3):tm.save_tag('分类'+str(i)+'测'*50,'#AABBCC',i)
            tm.create_goal('day','2026-12-21','日目标','完成','qualitative')
            tm.create_task('一项',goal_ids=[1],tag_ids=[1,2,3],estimate_minutes=90)
            tm.save_daily_plan_settings(6,3,'06:00',60)
            tm.generate_daily_plan(NOW)
            for _ in range(3):tm.log_effort(1,'2026-12-21',60,'',NOW)
            page=browser.new_page(viewport=dict(width=width,height=850),is_mobile=width<=768,has_touch=True)
            page.set_default_timeout(5000)
            try:
                assert page.request.get(base+'api/workspace/changes').status==401
                login(page,base+'app/tasks/',secret,mobile=width<=768)
                expect(button(page,'四象限')).to_be_visible()
                totals(page,base,width)
                changes(page,base,width,tm)
            finally:page.close()


if __name__=='__main__':
    main()
