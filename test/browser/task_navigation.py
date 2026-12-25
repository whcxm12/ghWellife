"""Task navigation uses actual legacy URLs and the same shell at every width."""
from browser_fixture import NOW, button, inject, local_app, login
from outcome import verified
from playwright.sync_api import expect

COLUMNS = ["今日计划", "任务列表", "项目管理", "想法管理", "目标管理", "维护规则", "每日总结", "回收站", "设置"]


def seed_tasks(tm):
    for name in ("未排期", "明日到期", "逾期事项", "已完成事项", "回收事项"):
        tm.create_task_from_idea(tm.create_idea(name)["id"], NOW.isoformat())
    tm.set_task_due_at(2, "2026-12-22T14:00")
    tm.set_task_due_at(3, "2026-12-20T15:00")
    tm.set_task_status(4, "done", NOW.isoformat())
    tm.delete_task(5, NOW.isoformat())
    tm.create_project_from_idea(1, "项目详情样例", "用途", "成果")
    tm.create_maintenance_rule("每月例行", 1, 2)
    tm.create_goal("month", "2026-12", "目标详情样例", "成果", "qualitative")
    assert 3 in tm.generate_daily_plan(NOW)["task_ids"]


@verified
def check_columns(page, base, secret, width):
    login(page, base + "tasks/", secret, mobile=width <= 768)
    expect(page.locator("#content h1")).to_have_text("任务列表", timeout=2500)
    nav = page.locator("#main-navigation")
    if width <= 768:
        button(page, "菜单").tap()
    links = nav.locator("li").filter(has=button(page, "收起任务管理")).locator("ul a")
    expect(links).to_have_text(COLUMNS)
    if width <= 768:
        page.keyboard.press("Escape")
        expect(button(page, "菜单")).to_be_focused()
    titles = page.locator(".workspace-item .task-name")
    expect(titles).to_have_text(["逾期事项", "明日到期", "未排期"])
    button(page, "已完成").click()
    expect(titles).to_have_text(["已完成事项"])
    button(page, "逾期").click()
    expect(titles).to_have_text(["逾期事项"])
    page.fill("#task-query", "事项")
    button(page, "任务操作").click()
    expect(page.locator(".task-operations h2")).to_have_text("逾期事项")
    page.reload()
    button(page, "返回任务列表").click()
    expect(page.locator("#task-query")).to_have_value("事项")
    expect(titles).to_have_text(["逾期事项"])
    page.reload()
    expect(titles).to_have_text(["逾期事项"])
    titles.first.click()
    page.get_by_text("更多任务操作", exact=True).click()
    button(page, "返回任务列表").click()
    expect(page.locator("#task-query")).to_have_value("事项")
    expect(titles).to_have_text(["逾期事项"])
    expect(nav.locator('[aria-current="page"]')).to_have_text("任务列表")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    page.goto(base + "tasks/5/")
    expect(page.locator("#content h1")).to_have_text("该事项已删除")
    page.get_by_role("link", name="前往回收站").click()
    expect(page.locator("#content")).to_contain_text("回收事项")
    page.goto(base + "tasks/999/")
    expect(page.locator("#content h1")).to_have_text("页面未找到")
    inject(page, "workspace", 403)
    page.goto(base + "tasks/3/")
    expect(page.locator("#content h1")).to_have_text("无权访问")
    expect(page.locator("#content")).not_to_contain_text("逾期事项")


@verified
def check_unknown_result(page, base):
    sent = []
    def lose(route):
        sent.append(route.request.post_data_json)
        assert route.fetch().ok
        route.abort()
    page.goto(base + "app/ideas/")
    page.fill("#idea-text", "回执丢失的想法")
    page.route("**/api/workspace/action", lose, times=1)
    page.route("**/api/workspace/receipt?*", lambda r: r.abort(), times=1)
    save = button(page, "保存想法")
    save.click()
    retry = button(page, "核实保存结果")
    expect(retry).to_be_visible()
    expect(save).to_be_disabled()
    retry.click()
    expect(page.locator("#idea-text")).to_have_value("")
    expect(page.get_by_text("回执丢失的想法", exact=True)).to_have_count(1)
    assert len(sent) == 1
    assert page.request.post(base + "api/workspace/action", data=sent[0]).ok
    assert page.request.post(base + "api/workspace/action", data=dict(sent[0], text="变化")).status == 409
    items = page.request.get(base + "api/workspace").json()["ideas"]
    assert sum(item["text"] == "回执丢失的想法" for item in items) == 1


@verified
def check_bookmarks(browser, base, secret):
    for path, label, column in [("projects/1/", "项目详情样例", "项目管理"),
                                ("maintenance-rules/1/", "每月例行", "维护规则"),
                                ("goals/1/", "目标详情样例", "目标管理"),
                                ("tasks/3/", "逾期事项", "任务列表")]:
        page = browser.new_page()
        try:
            login(page, base + path, secret)
            expect(page).to_have_url(base + "app/" + path)
            expect(page.locator("#content")).to_contain_text(label)
            expect(page.locator('#main-navigation [aria-current="page"]')).to_have_text(column)
            page.locator("#main-navigation").get_by_role("link", name="任务管理", exact=True).click()
            expect(page.locator("#content h1")).to_have_text("今日计划")
        finally:
            page.close()


@verified
def check_task_layout(page, base, secret, tm):
    title = '季度整理' + 'ActionItem123' * 8
    project = tm.create_project(title)
    rule = tm.create_maintenance_rule(title, 2, 1)
    idea = tm.create_idea(title)
    login(page, base + 'app/daily-plan/', secret)
    expect(page.locator('.today-panel .task-title').first).to_be_visible()
    routes = [('daily-plan', '候选任务'), ('tasks', '全部任务'), ('ideas', '保存想法'),
              ('projects', '新建项目'), ('maintenance-rules', '新增维护规则'),
              ('goals', '周期目标'), ('summaries', '补写草稿'), ('tasks/recycle', '回收类型'),
              ('tasks/settings', '今日计划设置'), ('tasks/3', '详情与编辑'),
              ('projects/' + str(project['id']), title),
              ('maintenance-rules/' + str(rule['id']), title),
              ('ideas/' + str(idea['id']) + '/new-project', title), ('goals/1', '保存进度')]
    for path, marker in routes:
        page.goto(base + 'app/' + path + '/')
        expect(page.locator('#content')).to_contain_text(marker)
        for width in (1440, 900, 769, 768, 390, 320):
            page.set_viewport_size(dict(width=width, height=900))
            assert page.evaluate('document.documentElement.scrollWidth') <= width, (path, width)
            if path == 'daily-plan':
                row = page.locator('.today-panel .task-copy').first
                name = row.locator('.task-title').bounding_box()
                assert row.locator('small').bounding_box()['y'] >= name['y'] + name['height']
            if path == 'goals/1':
                save = button(page, '保存进度').bounding_box()
                parent = page.get_by_label('调整上级').bounding_box()
                assert parent['y'] >= save['y'] + save['height'] + 12
    page.set_viewport_size(dict(width=1440, height=900))
    page.goto(base + 'app/tasks/')
    button(page, '新建任务').click()
    expect(page.locator('#edit-title')).to_be_visible()
    page.set_viewport_size(dict(width=320, height=800))
    assert page.evaluate('document.documentElement.scrollWidth') <= 320
    expect(page.locator('#edit-title')).to_be_in_viewport()
    save_task = button(page, '保存任务')
    save_task.scroll_into_view_if_needed()
    expect(save_task).to_be_in_viewport()


@verified
def check_confirmation_layout(page, base, secret, tm):
    title = '例行维护' + 'ReportID2026' * 9
    tm.create_completion_maintenance_rule(title, NOW.date().isoformat(), 7, 0)
    tm.generate_maintenance_tasks(NOW)
    tm.generate_daily_plan(NOW)
    login(page, base + 'app/daily-plan/', secret)
    button(page, '完成：' + title).click()
    dialog = page.locator('.arco-modal-body:visible')
    expect(dialog).to_contain_text(title)
    for width in (1440, 769, 320):
        page.set_viewport_size(dict(width=width, height=800))
        assert dialog.evaluate('el => el.scrollWidth <= el.clientWidth'), width
        expect(button(page, '确认完成')).to_be_in_viewport()
        expect(button(page, '取消完成')).to_be_in_viewport()
    button(page, '取消完成').click()
    expect(dialog).to_have_count(0)


def main():
    with local_app() as (server, browser, base, secret):
        seed_tasks(server.RequestHandlerClass.task_management)
        for width in (1440, 768, 390, 320):
            page = browser.new_page(viewport={"width": width, "height": 820},
                                    is_mobile=width <= 768, has_touch=True)
            page.set_default_timeout(3500)
            try:
                check_columns(page, base, secret, width)
                if width == 320:
                    check_unknown_result(page, base)
            finally:
                page.close()
        check_bookmarks(browser, base, secret)
        page = browser.new_page()
        try:
            check_task_layout(page, base, secret, server.RequestHandlerClass.task_management)
        finally:
            page.close()
    with local_app() as (server, browser, base, secret):
        check_confirmation_layout(browser.new_page(), base, secret, server.RequestHandlerClass.task_management)


if __name__ == "__main__":
    main()
