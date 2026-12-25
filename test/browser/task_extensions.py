"""Cross-project, column, indicator and calendar UI on a temporary server."""
from browser_fixture import button, login, local_app, inject
from outcome import verified
from playwright.sync_api import expect


def uncertain(page):
    def save(route):
        assert route.fetch().ok
        route.abort()
    page.route('**/api/workspace/action',save,times=1)
    page.route('**/api/workspace/receipt?*',lambda route:route.abort(),times=1)


def saved(page):
    expect(page.locator('#content')).to_contain_text('已保存')


def fits(page, width):
    assert page.evaluate('document.documentElement.scrollWidth') <= width


@verified
def cross_project(page, base, width):
    page.goto(base+'app/projects/3/')
    select=page.get_by_label('关联已有任务')
    select.select_option('1')
    count=page.get_by_label('计入项目进度',exact=True)
    expect(count).not_to_be_checked()
    count.check()
    weight=page.get_by_label('关联权重')
    weight.fill('5')
    inject(page,'workspace/action',400)
    button(page,'保存关联').click()
    expect(page.locator('#content')).to_contain_text('模拟读取失败')
    expect(weight).to_have_value('5')
    uncertain(page)
    button(page,'保存关联').click()
    button(page,'核实保存结果').click()
    saved(page)
    page.reload()
    expect(page.locator('.progress')).to_contain_text('62.5%')
    fits(page,width)
    result=page.request.get(base+'api/workspace').json()
    assert [p['progress']['percent'] for p in result['projects']]==[40,100,62.5]
    assert result['tasks'][0]['project_id']==2


@verified
def tags(page, base, width):
    page.goto(base+'app/tasks/settings/')
    areas=page.get_by_role('navigation',name='设置分区')
    expect(page.get_by_label('计划件数')).to_be_visible()
    name=page.get_by_label('标签名称')
    expect(name).not_to_be_visible()
    nav=areas.bounding_box()
    title=page.get_by_role('heading',name='今日计划设置').bounding_box()
    assert title['y'] >= nav['y']+nav['height']+12
    button(areas,'标签管理').click()
    name.fill('草稿')
    button(areas,'列表偏好').click()
    expect(name).not_to_be_visible()
    button(areas,'标签管理').click()
    expect(name).to_have_value('草稿')
    fits(page,width)
    for label in ['学习','复盘']:
        name.fill(label)
        button(page,'新增标签').click()
        expect(button(page,label)).to_be_visible()
    page.goto(base+'app/tasks/')
    button(page,'新建任务').click()
    page.fill('#edit-title','两枚标签')
    for label in ['学习','复盘']:
        page.get_by_label(label,exact=True).check()
    button(page,'保存任务').click()
    expect(page.locator('.task-name',has_text='两枚标签')).to_be_visible()
    page.reload()
    row=page.locator('.workspace-item',has_text='两枚标签')
    expect(row.locator('.tag')).to_have_text(['学习','复盘'])
    fits(page,width)
    page.get_by_text('显示列与顺序').click()
    page.get_by_label('任务标签',exact=True).uncheck()
    page.get_by_label('权重',exact=True).check()
    button(page,'上移权重').click()
    page.reload()
    expect(row.locator('.tag')).to_have_count(0)
    expect(row.locator('.weight')).to_have_text('1')
    page.get_by_text('显示列与顺序').click()
    button(page,'恢复默认列').click()
    expect(row.locator('.tag')).to_have_count(2)
    if width>768:
        for selector in ('td:nth-child(2)','td:last-child'):
            expect(row.locator(selector)).to_have_css('position','sticky')
    else:
        assert row.locator('.tag').first.bounding_box()['y']>row.locator('.task-name').bounding_box()['y']
    fits(page,width)
    page.goto(base+'app/tasks/settings/')
    button(areas,'标签管理').click()
    button(page,'学习').click()
    page.get_by_label('合并到').select_option('2')
    token=page.request.get(base+'api/session').json()['csrf_token']
    assert page.request.post(base+'api/workspace/action',data=dict(
        action='tag-save',id=2,tag_version='1',name='新名称',order='1',color='#124aaa',csrf_token=token)).ok
    page.once('dialog',lambda d:d.accept())
    button(page,'合并标签').click()
    expect(page.locator('#content')).to_contain_text('合并目标已变化')
    page.reload()
    button(areas,'标签管理').click()
    button(page,'学习').click()
    page.get_by_label('合并到').select_option('2')
    page.once('dialog',lambda d:d.accept())
    uncertain(page)
    button(page,'合并标签').click()
    button(page,'核实保存结果').click()
    expect(page.locator('.tags')).to_contain_text('已停用')
    data=page.request.get(base+'api/workspace').json()
    assert [t['tag_ids'] for t in data['tasks'] if t['title']=='两枚标签']==[[2]]


@verified
def indicator(page, base, width):
    page.goto(base+'app/goals/')
    button(page,'登记目标').click()
    page.fill('#goal-title','年度阅读')
    page.fill('#goal-criterion','阅读进展')
    page.locator('#goal-kind').click()
    page.get_by_text('量化目标',exact=True).last.click()
    page.get_by_label('计量单位').fill('章')
    page.fill('#goal-target','100')
    page.get_by_label('本期要求新增').fill('20')
    page.get_by_label('登记时实际值').fill('55')
    button(page,'保存目标').click()
    expect(page.locator('.arco-drawer')).to_contain_text('找不到唯一的上期末记录')
    page.get_by_label('期初值来源').select_option('manual')
    page.get_by_label('期初值',exact=True).fill('40')
    button(page,'保存目标').click()
    expect(page.get_by_role('heading',name='年度阅读')).to_be_visible()
    page.reload()
    expect(page.locator('#content')).to_contain_text('本期新增 15/20')
    expect(page.locator('progress')).to_have_attribute('value','75')
    page.fill('#goal-actual','65')
    uncertain(page)
    button(page,'保存进度').click()
    button(page,'核实保存结果').click()
    expect(page.locator('#content')).to_contain_text('125%')
    expect(page.locator('progress')).to_have_attribute('value','100')
    fits(page,width)


@verified
def calendar(page, base, width):
    page.goto(base+'app/maintenance-rules/')
    button(page,'新增维护规则').click()
    page.fill('#rule-title','每月月末')
    page.select_option('#rule-frequency','monthly')
    for n in (10,30,31):
        page.get_by_label(str(n)+'日',exact=True).click()
    page.get_by_label('生效日',exact=True).fill('2027-04-01')
    button(page,'预览期次').click()
    rows=page.locator('.arco-modal [role=status] p')
    expect(rows).to_have_count(5)
    for i,day in enumerate(['04-30','05-30','05-31','06-30','07-30']):
        expect(rows.nth(i)).to_contain_text('2027-'+day)
    fits(page,width)
    uncertain(page)
    button(page,'保存维护规则').click()
    button(page,'重新核实结果').click()
    button(page,'每月月末').click()
    page.reload()
    expect(page.locator('#content')).to_contain_text('未生效')
    expect(page.locator('#content')).to_contain_text('每月 30、31 日')
    assert not page.request.get(base+'api/workspace').json()['rules'][0]['skipped']


def main():
    for width in (1440,768,390,320):
        with local_app() as (server,browser,base,secret):
            tm=server.RequestHandlerClass.task_management
            for title,parent in [('母',None),('甲',1),('乙',1)]:
                tm.create_project(title,parent_project_id=parent)
            tm.create_task('完成项',project_id=2,weight=2)
            tm.set_task_status(1,'done')
            tm.create_task('待办项',project_id=3,weight=3)
            page=browser.new_page(viewport=dict(width=width,height=860),has_touch=True,is_mobile=width<=768)
            page.set_default_timeout(4500)
            try:
                login(page,base+'app/projects/',secret,mobile=width<=768)
                expect(button(page,'新建项目')).to_be_visible()
                cross_project(page,base,width)
                tags(page,base,width)
                indicator(page,base,width)
                calendar(page,base,width)
            finally:
                page.close()


if __name__=='__main__':
    main()
