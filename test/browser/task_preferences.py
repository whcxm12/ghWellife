"""Section-only reset, read-only suggestions and manual draft conflict handling."""
import secrets
from unittest.mock import patch
from browser_fixture import NOW,button,login,local_app,inject
from outcome import verified
from playwright.sync_api import expect
from task_extensions import fits,uncertain


@verified
def settings(page,base,width,tm):
    page.goto(base+'app/tasks/settings/')
    panel=page.locator('.preferences')
    expect(panel.locator('nav button')).to_have_count(8)
    def area(name):
        panel.get_by_role('button',name=name,exact=True).click()
    def apply(reset=False):
        if not reset:button(page,'预览修改').click()
        with page.expect_response('**/api/workspace') as read:
            button(page,'确认本区变化').click()
        assert read.value.ok
        expect(button(page,'确认本区变化')).not_to_be_visible()
    expect(page.get_by_label('计划件数')).to_have_value('6')
    page.get_by_label('每日可用时间（分钟）').fill('45')
    uncertain(page)
    button(page,'预览修改').click()
    button(page,'确认本区变化').click()
    button(page,'核实保存结果').click()
    expect(page.get_by_label('计划件数')).to_be_enabled()
    assert tm.get_daily_plan_settings()['capacity']==45
    area('任务管理')
    page.get_by_label('默认到期时间（创建当天）').fill('17:30')
    page.get_by_label('默认预计分钟').fill('30')
    page.get_by_label('默认权重').fill('2')
    button(page,'预览修改').click()
    tm.set_urgency_threshold('24')
    button(page,'确认本区变化').click()
    expect(panel).to_contain_text('当前输入已保留')
    expect(page.get_by_label('默认权重')).to_have_value('2')
    apply()
    area('维护规则')
    page.get_by_label('默认提前天数').fill('2')
    page.get_by_label('规则默认到期时间').fill('17:30')
    apply()
    area('目标管理')
    page.get_by_label('目标默认周期').select_option('month')
    page.get_by_label('期末当天在目标页提醒').check()
    apply()
    area('列表偏好')
    page.get_by_label('默认视图').select_option('quadrants')
    apply()
    page.goto(base+'app/tasks/')
    expect(button(page,'四象限')).to_have_attribute('aria-pressed','true')
    button(page,'列表视图').click()
    expect(button(page,'列表视图')).to_have_attribute('aria-pressed','true')
    expect(page.locator('.workspace-item .tag').first).to_be_visible()
    page.goto(base+'app/tasks/settings/')
    area('列表偏好')
    button(page,'恢复本区默认').click()
    expect(panel).to_contain_text('四象限 → 列表')
    fits(page,width)
    button(page,'取消变更').click()
    expect(page.get_by_label('默认视图')).to_have_value('quadrants')
    button(page,'恢复本区默认').click()
    apply(True)
    assert tm.get_daily_plan_settings()['capacity']==45
    page.goto(base+'app/tasks/')
    expect(page.locator('.workspace-item .tag').first).to_be_visible()
    button(page,'新建任务').click()
    expect(page.locator('#edit-weight')).to_have_value('2')
    expect(page.locator('#edit-due')).to_have_value('2026-12-21T17:30')
    page.goto(base+'app/maintenance-rules/')
    button(page,'新增维护规则').click()
    expect(page.locator('#rule-clock')).to_have_value('17:30')
    expect(page.locator('#rule-lead')).to_have_value('2')
    page.goto(base+'app/goals/')
    expect(page.get_by_label('查询周期')).to_have_value('month')
    expect(page.locator('#content')).to_contain_text('今日到期目标')


@verified
def advice(page,base,width,tm):
    for path,expected in [('daily-plan/','可用'),('projects/1/','延期')]:
        page.goto(base+'app/'+path)
        panel=page.locator('.advice')
        panel.locator('summary').press('Enter')
        panel.get_by_label('建议模型').select_option('1')
        inject(page,'work/advice',502)
        button(page,'获取建议').click()
        expect(panel).to_contain_text('模拟读取失败')
        button(page,'获取建议').click()
        expect(panel).to_contain_text(expected)
        expect(panel).to_contain_text('隔离建议')
        fits(page,width)
        button(page,'放弃建议').click()
        expect(panel).not_to_contain_text('隔离建议')
    page.goto(base+'app/summaries/')
    page.locator('#summary-model').click()
    page.get_by_text('隔离模型',exact=True).last.click()
    button(page,'生成总结草稿').click()
    button(page,'取消总结草稿').click()
    expect(page.locator('.summary-draft')).not_to_be_visible()
    assert tm.get_summary('2026-12-21')=='手稿'
    button(page,'生成总结草稿').click()
    expect(page.locator('.summary-draft')).to_contain_text('隔离建议')
    tm.save_summary('2026-12-21','他处新版')
    button(page,'确认保存草稿').click()
    expect(page.locator('#content')).to_contain_text('他处新版')
    expect(page.locator('.summary-draft')).to_contain_text('隔离建议')
    assert tm.get_summary('2026-12-21')=='他处新版'
    fits(page,width)
    button(page,'放弃本页输入并采用最新稿').click()
    expect(page.locator('#summary-content')).to_have_value('他处新版')


def main():
    for width in (1440,768,390,320):
        with local_app() as (server,browser,base,secret):
            tm=server.RequestHandlerClass.task_management
            tm.save_tag('测试标签','#AABBCC',0)
            tm.create_project('项目')
            tm.create_goal('day','2026-12-21','日目标','当天','qualitative')
            tm.create_task('计划任务',goal_ids=[1],project_id=1,tag_ids=[1],estimate_minutes=90)
            tm.postpone(1,NOW,'tomorrow')
            tm.save_summary('2026-12-21','手稿')
            tm.save_ai_model('隔离模型','https://fixture.invalid',secrets.token_hex(12),'fixture')
            page=browser.new_page(viewport=dict(width=width,height=850),is_mobile=width<=768,has_touch=True)
            page.set_default_timeout(5000)
            try:
                login(page,base+'app/tasks/',secret,mobile=width<=768)
                expect(button(page,'四象限')).to_be_visible()
                settings(page,base,width,tm)
                with patch('mywellife.ai.request_model_content',return_value='隔离建议'):
                    advice(page,base,width,tm)
            finally:page.close()


if __name__=='__main__':
    main()
