"""Concurrent editors, private audit details and unknown write outcomes."""
from browser_fixture import local_app, button, login, inject, NOW
from outcome import verified
from playwright.sync_api import expect


def start_edit(page, base, ident):
    page.goto(base + f"app/tasks/{ident}/")
    button(page, "详情与编辑").click()
    button(page, "编辑任务").click()
    expect(page.locator("#edit-title")).to_be_focused()


def lose_response(route):
    assert route.fetch().ok
    route.abort()


@verified
def check_edit_conflict(page, other, base, ident, width):
    start_edit(page, base, ident)
    start_edit(other, base, ident)
    other.fill("#edit-description", "保留输入")
    page.fill("#edit-title", "甲已保存")
    button(page, "保存任务").click()
    expect(page.locator(".task-details h2")).to_have_text("甲已保存")
    submit = button(other, "保存任务")
    submit.tap() if width <= 768 else submit.click()
    expect(other.locator("#edit-description")).to_have_value("保留输入")
    expect(other.locator(".task-difference")).to_contain_text("甲已保存", timeout=2200)
    expect(submit).to_be_disabled()
    assert other.evaluate("document.documentElement.scrollWidth") <= width
    button(other, "保留我的改动，载入最新版本").click()
    expect(other.locator("#edit-title")).to_have_value("甲已保存")
    expect(other.locator("#edit-description")).to_have_value("保留输入")
    other.route("**/api/tasks/edit", lose_response, times=1)
    inject(other, f"tasks/current?task_id={ident}", 503)
    submit.click()
    retry = button(other, "重新核实结果")
    expect(retry).to_be_visible()
    expect(submit).to_be_disabled()
    retry.click()
    expect(other.locator(".task-details")).to_contain_text("保留输入")
    events = other.locator(".audit-events li")
    expect(events).to_have_count(3)
    events.nth(1).get_by_text("查看前后值").click()
    expect(events.nth(1)).to_contain_text("修改前 · 原任务")
    expect(events.nth(1)).to_contain_text("修改后 · 甲已保存")
    expect(events.nth(1)).to_contain_text("本人")
    expect(events.nth(1)).to_contain_text("网页端")
    button(page, "退回此次编辑").click()
    button(page, "确认退回").click()
    expect(page.locator(".arco-drawer")).to_contain_text("后续记录已变化，无法直接撤回")
    button(other, "退回此次编辑").first.click()
    button(other, "取消退回").click()
    expect(events).to_have_count(3)
    data = page.request.get(base + f"api/tasks/current?task_id={ident}").json()["task"]
    assert (data["title"], data["description"]) == ("甲已保存", "保留输入")
    log = page.request.get(base + f"api/tasks/audit?task_id={ident}").json()["events"]
    assert [item["operation"] for item in log].count("edit") == 2
    assert "保留输入" not in str(log)
    other.route("**/api/tasks/undo", lose_response, times=1)
    inject(other, f"tasks/audit?task_id={ident}", 503)
    button(other, "退回此次编辑").first.click()
    button(other, "确认退回").click()
    expect(other.locator(".arco-drawer")).to_contain_text("退回结果待核实")
    button(other, "刷新日志").click()
    expect(other.locator(".arco-drawer")).to_contain_text("已核实退回")
    expect(events).to_have_count(4)
    assert page.request.get(base + f"api/tasks/current?task_id={ident}").json()["task"]["description"] == ""


@verified
def check_same_field_and_session(page, other, base, ident, secret):
    start_edit(page, base, ident)
    start_edit(other, base, ident)
    other.fill("#edit-title", "乙的标题")
    page.fill("#edit-title", "再次更新")
    button(page, "保存任务").click()
    expect(page.locator(".task-details h2")).to_have_text("再次更新")
    button(other, "保存任务").click()
    merge = button(other, "保留我的改动，载入最新版本")
    expect(merge).to_be_disabled()
    other.locator(".task-difference select").select_option("mine")
    merge.click()
    expect(other.locator("#edit-title")).to_have_value("乙的标题")
    other.context.clear_cookies()
    with other.expect_response("**/api/tasks/edit") as blocked:
        button(other, "保存任务").click()
    assert blocked.value.status == 401
    expect(other.locator("#username")).to_be_visible()
    other.fill("#username", "fixture")
    other.fill("#password", secret)
    button(other, "登录").click()
    expect(other).to_have_url(base + f"app/tasks/{ident}/")
    expect(other.locator(".task-operations h2")).to_have_text("再次更新")


def main():
    with local_app() as (server, browser, base, secret):
        tm = server.RequestHandlerClass.task_management
        for width in (1440, 768, 390, 320):
            task = tm.create_task_from_idea(tm.create_idea("原任务")["id"], NOW.isoformat())
            with browser.new_context(viewport={"width": width, "height": 850},
                                     has_touch=True, is_mobile=width <= 768) as context:
                context.set_default_timeout(3800)
                page, other = context.new_page(), context.new_page()
                login(page, base + "app/tasks/", secret)
                expect(page.locator("#task-query")).to_be_visible()
                check_edit_conflict(page, other, base, task["id"], width)
                if width == 320:
                    check_same_field_and_session(page, other, base, task["id"], secret)


if __name__ == "__main__":
    main()
