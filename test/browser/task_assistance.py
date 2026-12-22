"""Isolated web flows with fake model and bound local command service."""
from browser_fixture import NOW,button,login,local_app,inject
from outcome import verified
from playwright.sync_api import expect
from task_extensions import fits
from unittest.mock import patch
from mywellife.feishu import FeishuQuery,FeishuConfig
import json
import secrets


def lost(page,path):
    def send(route):
        assert route.fetch().ok
        route.abort()
    page.route('**/api/'+path,send,times=1)
    page.route('**/api/workspace/receipt?*',lambda r:r.abort(),times=1)


@verified
def bridge(page,base,width,tm,secret):
    api=FeishuQuery(tm,FeishuConfig(secrets.token_urlsafe(32),'fixture','fixture-dm'),now=NOW)
    def call(**data):
        code,result=api.command(dict(request_id=secrets.token_hex(8),sender_id='fixture',chat_id='fixture-dm',chat_type='p2p',**data))
        assert code==200
        return result
    preview=call(action='task-create',payload=dict(title='来自会话',description='',project_id=1,tag_ids=[1],due_at='',planned_date=''))
    saved=call(confirm=preview['preview_id'])
    assert saved['result']==call(confirm=preview['preview_id'])['result']
    path=call(action='web.query',payload=dict(id=1,kind='project'))['result']['path']
    login(page,base+path.lstrip('/'),secret,mobile=width<=768)
    expect(page.locator('#content')).to_contain_text('项目示例')
    expect(page.locator('#content')).to_contain_text('来自会话')
    fits(page,width)
    assert page.request.get(base+'api/workspace').json()['tasks'][-1]['tag_ids']==[1]


@verified
def overview(page,base,width):
    page.goto(base+'app/')
    expect(page.locator('.work-link')).to_contain_text('今日预计')
    expect(page.locator('.goals-aside')).to_contain_text('今日目标')
    expect(page.locator('.portfolio')).to_be_visible()
    fits(page,width)
    for key in ['ideas','late','soon','pending','focus','carry']:
        link=page.locator('#queue-'+key)
        link.press('Enter')
        expect(page.locator('#queue-heading')).to_be_focused()
        assert 'queue='+key in page.url
        if key=='late':
            expect(page.locator('.queues')).to_contain_text('已逾期')
            expect(page.locator('.queues')).not_to_contain_text('七日内')
        fits(page,width)
        page.get_by_role('link',name='返回驾驶舱').click()
        expect(link).to_be_focused()
    page.locator('.goals-aside a[href$="goals/day/"]').click()
    expect(page.locator('#content')).to_contain_text('目标管理')
    page.goto(base+'app/goals/#create-day-title')
    expect(page.locator('#goal-period')).to_have_value('2026-12-21')


@verified
def writing(page,base,width,tm):
    page.goto(base+'app/summaries/')
    content=page.locator('#summary-content')
    expect(content).to_have_value('初稿')
    text='文🌻'*1000
    content.fill(text+'尾')
    button(page,'保存总结').click()
    expect(page.locator('#content')).to_contain_text('总结最多 2000 字，请精简后保存')
    expect(content).to_have_value(text+'尾')
    content.fill(text)
    lost(page,'summary/save')
    button(page,'保存总结').click()
    button(page,'核实保存结果').click()
    expect(page.locator('#content')).to_contain_text('总结已保存')
    page.locator('summary').filter(has_text='查看旧稿').press('Enter')
    expect(page.locator('details .draft-content')).to_have_text('初稿')
    expect(content).to_have_value(text)
    assert tm.get_summary('2026-12-21')==text
    fits(page,width)
    inject(page,'summary?*',503)
    page.fill('#summary-date','2026-12-20')
    button(page,'查看日期').click()
    expect(page.locator('#content')).to_contain_text('模拟读取失败')
    expect(button(page,'保存总结')).to_be_disabled()
    expect(content).to_have_value(text)


@verified
def proposal(page,base,width,tm):
    page.goto(base+'app/goals/')
    page.locator('#draft-model').click()
    page.get_by_text('隔离模型',exact=True).last.click()
    page.get_by_label('建议类型').select_option('idea-task')
    page.get_by_label('选择转化想法').select_option('1')
    count=len(tm.list_tasks())
    draft=page.get_by_test_id('goal-draft')
    button(page,'生成目标草稿').click()
    expect(draft).to_contain_text('关联想法 #1')
    button(page,'取消草稿').click()
    expect(draft).not_to_be_visible()
    assert len(tm.list_tasks())==count
    button(page,'生成目标草稿').click()
    button(page,'确认草稿').click()
    tm.save_task_next_action(1,'另一窗口')
    button(page,'确认并应用全部变更').click()
    expect(page.locator('.arco-modal')).to_contain_text('整组未执行')
    assert len(tm.list_tasks())==count
    button(page,'返回检查').click()
    fits(page,width)
    button(page,'取消草稿').click()
    expect(draft).not_to_be_visible()
    button(page,'生成目标草稿').click()
    button(page,'确认草稿').click()
    lost(page,'goals/confirm')
    button(page,'确认并应用全部变更').click()
    button(page,'核实应用结果').click()
    expect(page.locator('.task-operations h2')).to_have_text('来自建议')
    assert len(tm.list_tasks())==count+1


def main():
    for width in (1440,768,390,320):
        with local_app() as (server,browser,base,secret):
            tm=server.RequestHandlerClass.task_management
            tm.save_tag('分类','#AABBCC',0)
            tm.create_project('项目示例')
            tm.create_idea('待整理'+'长'*90)
            tm.create_task('已逾期',due_at='2026-12-21T10:00')
            tm.create_task('七日内',due_at='2026-12-22T12:00')
            tm.save_summary('2026-12-21','初稿')
            tm.save_ai_model('隔离模型','https://fixture.invalid','fictional-model-credential','fake')
            page=browser.new_page(viewport=dict(width=width,height=850),is_mobile=width<=768,has_touch=True)
            page.set_default_timeout(5000)
            try:
                bridge(page,base,width,tm,secret)
                overview(page,base,width)
                writing(page,base,width,tm)
                with patch('mywellife.ai.request_model_content',return_value=json.dumps(dict(
                        title='来自建议',kind='qualitative',completion_criterion='完成'))):
                    proposal(page,base,width,tm)
            finally:page.close()


if __name__=='__main__':
    main()
