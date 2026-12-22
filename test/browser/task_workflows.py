"""Real workspace writes, navigation, negative paths and saved query defaults."""
from datetime import timedelta
from browser_fixture import NOW, button, login, local_app, inject
from outcome import verified
from playwright.sync_api import expect
from task_extensions import uncertain, saved, fits


def read(page,base):
    response=page.request.get(base+'api/workspace')
    assert response.ok
    return response.json()


@verified
def lifecycle(page,base,width,handler):
    page.goto(base+'app/tasks/1/')
    page.select_option('#op-status','waiting')
    page.get_by_label('恢复日（可选）').fill('2026-12-24')
    inject(page,'workspace/action',400)
    button(page,'保存执行状态').click()
    expect(page.locator('#content')).to_contain_text('模拟读取失败')
    expect(page.get_by_label('恢复日（可选）')).to_have_value('2026-12-24')
    button(page,'保存执行状态').click()
    expect(page.locator('.actions')).to_contain_text('自动恢复日 2026-12-24')
    page.get_by_label('延期至').select_option('monday')
    expect(page.locator('.actions')).to_contain_text('排期冲突')
    uncertain(page)
    button(page,'确认延期').click()
    button(page,'核实保存结果').click()
    expect(page.locator('.actions')).to_contain_text('延期历史 · 1 次')
    t=read(page,base)['tasks'][0]
    assert t['planned_date']=='2026-12-28' and t['due_at']=='2026-12-22T12:00'
    button(page,'完成并记录').click()
    page.get_by_label('实际完成时间（北京时间）').fill('2026-12-20T12:30')
    page.get_by_label('完成说明').fill('确认'*60)
    page.once('dialog',lambda d:d.accept())
    button(page,'提交完成记录').press('Enter')
    expect(button(page,'撤销完成')).to_be_visible()
    fits(page,width)
    button(page,'撤销完成').click()
    expect(page.locator('.actions')).to_contain_text('执行状态 · 待办')
    page.goto(base+'app/tasks/3/')
    button(page,'快速完成').click()
    modal=page.locator('.arco-modal',has_text='确认维护任务完成')
    expect(modal).to_contain_text('2026-12-28')
    page.keyboard.press('Escape')
    expect(modal).not_to_be_visible()
    assert read(page,base)['tasks'][2]['status']=='todo'
    button(page,'完成并记录').click()
    page.get_by_label('完成说明').fill('重读后保留')
    button(page,'提交完成记录').click()
    expect(modal).to_be_visible()
    handler.task_management.save_task_next_action(3,'异处更新')
    modal.locator('.arco-btn-primary').click()
    expect(page.locator('#content [role=alert]').first).to_be_visible()
    expect(page.get_by_label('完成说明')).to_have_value('重读后保留')
    button(page,'提交完成记录').click()
    modal.locator('.arco-btn-primary').click()
    expect(page.locator('.actions')).to_contain_text('不能直接撤销完成')


@verified
def filters(page,base,width,handler):
    url=base+'app/tasks/'
    page.goto(url)
    page.fill('#task-query','无匹配')
    expect(button(page,'清除条件')).to_be_visible()
    page.fill('#task-query','复查')
    page.get_by_text('组合查询与我的筛选',exact=True).click()
    page.get_by_label('筛选项目').select_option('1')
    page.get_by_label('项目范围').select_option('linked')
    page.get_by_label('筛选状态').select_option('todo')
    page.get_by_label('到期区间').select_option('week')
    titles=page.locator('.workspace-item .task-name')
    for i in ('2','1'):
        page.get_by_label('筛选标签').select_option(i)
        expect(titles).to_have_text(['本周事项'])
    page.get_by_label('筛选名称').fill('本周已关联')
    inject(page,'workspace/action',400)
    button(page,'保存当前筛选').click()
    expect(page.locator('#content')).to_contain_text('模拟读取失败')
    expect(page.get_by_label('筛选名称')).to_have_value('本周已关联')
    uncertain(page)
    button(page,'保存当前筛选').click()
    button(page,'核实保存结果').click()
    saved(page)
    page.get_by_label('我的筛选').select_option('1')
    button(page,'设为默认').click()
    expect(page.get_by_label('我的筛选')).to_contain_text('默认')
    page.goto(url)
    expect(titles).to_have_text(['本周事项'])
    fits(page,width)
    handler.now=NOW+timedelta(days=7)
    page.get_by_label('我的筛选').select_option('0')
    page.get_by_label('我的筛选').select_option('1')
    expect(titles).to_have_text(['下周事项'])
    handler.now=NOW
    page.goto(url+'?filter=done')
    expect(titles).to_have_text(['循环复核'])
    button(page,'重置筛选').click()
    expect(titles).to_have_count(2)
    expect(page.locator('.tag')).to_have_count(4)
    page.goto(url)
    expect(titles).to_have_text(['本周事项'])
    page.get_by_label('筛选名称').fill('日历周')
    button(page,'改名').click()
    expect(page.get_by_label('我的筛选')).to_contain_text('日历周')
    page.once('dialog',lambda d:d.accept())
    button(page,'删除筛选').click()
    expect(page.get_by_label('我的筛选')).not_to_contain_text('日历周')
    assert read(page,base)['default_filter'] is None


@verified
def projects(page,base,width):
    page.goto(base+'app/projects/')
    button(page,'收起').click()
    expect(page.locator('#project-2')).to_have_count(0)
    button(page,'列表视图').click()
    page.get_by_label('查询目的').fill('归档')
    expect(page.locator('.tree article')).to_have_count(1)
    button(page,'重置查询').click()
    page.get_by_label('定位项目').select_option('1')
    expect(page.locator('#project-1')).to_be_focused()
    page.keyboard.press('Enter')
    button(page,'新建子项目').click()
    expect(page.get_by_label('母项目')).to_have_value('1')
    page.get_by_label('项目名称',exact=True).fill('新下级')
    button(page,'保存项目').click()
    expect(button(page,'子项目 · 2')).to_be_visible()
    page.get_by_label('关联已有任务').select_option('3')
    expect(page.locator('.progress')).to_contain_text('关联预览')
    button(page,'取消关联预览').click()
    assert len(read(page,base)['projects'][0]['task_links'])==2
    button(page,'新建项目任务').tap()
    expect(page.locator('#edit-project')).to_have_value('1')
    page.fill('#edit-title','连续第一项')
    page.fill('#edit-description','复查'*50)
    page.fill('#edit-due','2026-12-23T15:25')
    page.fill('#edit-weight','2')
    page.get_by_label('蓝色',exact=True).check()
    inject(page,'workspace/action',400)
    button(page,'保存并继续新建').click()
    expect(page.locator('.arco-drawer')).to_contain_text('模拟读取失败')
    expect(page.locator('#edit-title')).to_have_value('连续第一项')
    button(page,'保存并继续新建').click()
    expect(page.locator('#edit-title')).to_have_value('')
    expect(page.locator('#edit-project')).to_have_value('1')
    page.fill('#edit-title','外部关联')
    page.select_option('#edit-project','2')
    page.get_by_label('计入来源项目进度').check()
    page.get_by_label('来源项目关联权重').fill('4')
    button(page,'保存任务').click()
    button(page,'仅关联任务 · 3').click()
    expect(button(page,'外部关联')).to_be_visible()
    fits(page,width)
    data=read(page,base)
    assert len(data['tasks'])==5
    assert data['tasks'][-1]['context_project_id']==1 and data['tasks'][-1]['project_id']==2
    assert data['projects'][0]['task_links'][-1]['weight']==4
    page.goto(base+'app/tasks/?source=project')
    expect(page.locator('.task-name')).to_have_count(2)
    inject(page,'workspace',503)
    page.reload()
    button(page,'重试').click()
    expect(page.locator('.task-name')).to_have_count(2)
    inject(page,'workspace',403)
    page.goto(base+'app/projects/')
    expect(page.locator('#content')).to_contain_text('无权访问')


def main():
    for width in (1440,768,390,320):
        with local_app() as (server,browser,base,secret):
            handler=server.RequestHandlerClass
            tm=handler.task_management
            tm.create_project('总项目',purpose='归档')
            tm.create_project('下级',parent_project_id=1)
            for i,name in enumerate(['蓝色','绿色']):
                tm.save_tag(name,'#456abc',i)
            for i,name in enumerate(['本周事项','下周事项']):
                tm.create_task(name,description='复查',tag_ids=[1,2],project_id=2,
                               due_at=['2026-12-22T12:00','2026-12-29T15:00'][i])
                tm.link_project_task(1,i+1)
            tm.create_completion_maintenance_rule('循环复核','2026-12-21',7,0)
            tm.generate_maintenance_tasks(NOW)
            page=browser.new_page(viewport=dict(width=width,height=860),has_touch=True,is_mobile=width<=768)
            page.set_default_timeout(5000)
            try:
                login(page,base+'app/projects/',secret,mobile=width<=768)
                expect(button(page,'新建项目')).to_be_visible()
                lifecycle(page,base,width,handler)
                filters(page,base,width,handler)
                projects(page,base,width)
            finally:
                page.close()


if __name__=='__main__':
    main()
