"""Exercise old records through a signed-in workbench, including read failures."""
import sys
from pathlib import Path
from playwright.sync_api import expect
from browser_fixture import local_app, login, button, inject
from outcome import verified

sys.path.insert(0, str(Path(__file__).parents[1]))
from test_task_upgrade import legacy_data


@verified
def check_plan_history(page, base, secret, width):
    endpoint = "task-data?date=2026-11-01"
    assert page.request.get(base + "api/" + endpoint).status == 401
    login(page, base + "app/daily-plan/?date=2026-11-01", secret, mobile=width <= 768)
    dialog = page.locator(".arco-modal").filter(has_text="历史计划（只读）")
    expect(dialog).to_be_visible()
    expect(dialog).to_contain_text("历史数据不完整")
    expect(dialog).to_contain_text("已完成")
    expect(dialog.get_by_text("例行", exact=True)).not_to_be_visible()
    assert page.request.get(base + "api/" + endpoint).json()["summary"]["completed_count"] is None
    assert page.request.get(base + "api/task-data?date=").status == 400
    disclosure = dialog.locator("summary").first
    if width <= 768:
        disclosure.tap()
    else:
        disclosure.focus()
        page.keyboard.press("Enter")
    expect(dialog).to_contain_text("已删除")
    expect(dialog.get_by_text("例行", exact=True)).to_be_visible()
    dialog.locator("summary").last.click()
    assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    date = page.locator("#history-date")
    date.fill("2026-11-02")
    expect(dialog).not_to_contain_text("例行")
    submit = button(page, "查看历史计划")
    submit.click()
    expect(dialog).to_contain_text("该日没有已生成计划")
    date.fill("2026-11-01")
    inject(page, endpoint, 503)
    submit.click()
    expect(dialog).to_contain_text("读取失败")
    expect(date).to_have_value("2026-11-01")
    submit.click()
    expect(dialog).to_contain_text("历史数据不完整")
    page.keyboard.press("Escape")
    expect(dialog).not_to_be_visible()
    trigger = button(page, "历史计划")
    expect(trigger).to_be_focused()
    assert "date=" not in page.url
    trigger.click()
    expect(date).to_be_focused()
    date.fill("2026-11-01")
    inject(page, endpoint, 403)
    submit.click()
    expect(dialog).not_to_be_visible()
    expect(page.locator("body")).not_to_contain_text("例行")


@verified
def check_legacy_details(page, base, width):
    original = legacy_data()
    workspace = page.request.get(base + "api/workspace").json()
    assert workspace["tasks"][0]["project_id"] == 3
    assert workspace["ideas"] == original["ideas"]
    assert workspace["rules"][0]["id"] == workspace["deleted"][0]["maintenance_rule_id"] == 5
    assert workspace["urgency_threshold_hours"] == 48
    assert workspace["projects"][0]["task_count"] == 1
    settings = page.request.get(base + "api/task-data").json()["settings"]
    assert settings == dict(daily_plan_limit=6, big_rock_limit=3, generation_time="06:00")
    goals = page.request.get(base + "api/goals").json()["goals"]
    for goal, expected in zip(goals, original["goals"], strict=True):
        assert {k: goal[k] for k in expected} == expected
    summary = page.request.get(base + "api/summary?date=2026-11-01").json()
    assert summary["content"] == original["summaries"]["2026-11-01"]
    for path, label in [("tasks/4/", "原想法"), ("goals/2/", "任务 #9"),
                        ("summaries/2026-11-01/", "来源未记录")]:
        page.goto(base + "app/" + path)
        expect(page.locator("#content")).to_contain_text(label, timeout=2200)
        assert page.evaluate("document.documentElement.scrollWidth") <= width, (path, width)
    expect(page.locator("#summary-content")).to_have_value(summary["content"].replace("\r\n", "\n"))


def main():
    old = legacy_data()
    old["tasks"][0]["title"] = "LongName" * 56
    with local_app(initial=old) as (_, browser, base, secret):
        for width in (1440, 768, 390, 320):
            page = browser.new_page(viewport={"width": width, "height": 850},
                                    has_touch=width <= 768, is_mobile=width <= 768)
            page.set_default_timeout(3500)
            try:
                check_plan_history(page, base, secret, width)
                check_legacy_details(page, base, width)
            finally:
                page.close()


if __name__ == "__main__":
    main()
