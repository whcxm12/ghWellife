"""Synthetic pre-upgrade files, independent of the current writers."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mywellife.task_management import TaskManagement


def legacy_data():
    goal = dict(period_type="month", period="2026-11", kind="qualitative",
                completion_criterion="完成原始标准", monthly_goal_id=None,
                target_value="", actual_value="", achieved=True)
    return {
        "ideas": [{"id": 8, "text": "原想法"}],
        "projects": [dict(id=3, source_idea_id=8, status="active", title="原项目",
                          purpose="用途", expected_outcome="成果")],
        "next_project_id": 11,
        "tasks": [
            dict(id=4, project_id=3, title="现名", status="todo", source_idea_id=8,
                 revision=7, status_history=[
                     dict(at="2026-11-01T10:00:00+08:00", status="done"),
                     dict(at="2026-11-02T08:00:00+08:00", status="todo")]),
            dict(id=9, title="例行", status="done", source_idea_id=None,
                 maintenance_rule_id=5, maintenance_due_date="2026-11-01",
                 completed_at="2026-11-02T13:00:00", deleted_at="2026-11-03"),
        ],
        "maintenance_rules": [dict(id=5, title="例行", frequency="monthly",
                                   day_of_month=1, lead_days=0)],
        "daily_plans": {"2026-11-01": dict(date="2026-11-01", task_ids=[9, 4],
                                           big_rock_task_ids=[4], candidate_task_ids=[])},
        "goals": [
            dict(goal, id=1, title="单项", task_ids=[4]),
            dict(goal, id=2, title="多项", task_ids=[4, 9], achieved=False),
            dict(goal, id=3, title="指标", kind="quantitative", task_ids=[],
                 target_value="12.00", actual_value="9.20", achieved=False),
            dict(goal, id=4, title="定性", task_ids=[]),
        ],
        "summaries": {"2026-11-01": "  第一行\r\n原文，末尾空格  \n"},
        "extension": {"keep": True},
    }


class LegacyUpgradeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "tasks.json"
        self.old = legacy_data()
        self.file.write_text(json.dumps(self.old), encoding="utf8")

    def test_upgrade_twice_preserves_identity_and_progress(self):
        first = TaskManagement(self.file)
        first.save()
        once = self.file.read_bytes()
        second = TaskManagement(self.file)
        second.save()
        self.assertEqual(self.file.read_bytes(), once)
        stored = json.loads(once)
        for key in ("ideas", "tasks", "goals", "maintenance_rules", "daily_plans",
                    "summaries", "extension"):
            self.assertEqual(stored[key], self.old[key])
        self.assertEqual(list(second.list_projects()), [
            dict(self.old["projects"][0], parent_project_id=None)])
        self.assertEqual(list(second.list_goals()), self.old["goals"])
        self.assertEqual(second.get_summary("2026-11-01"), self.old["summaries"]["2026-11-01"])
        self.assertEqual(second.list_audit_events(), [])
        idea = second.create_idea("新想法")
        self.assertEqual(idea["id"], 9)
        self.assertEqual(second.create_task_from_idea(9)["id"], 10)
        self.assertEqual(second.create_project_from_idea(9, "新", "用途", "成果")["id"], 11)

    def test_interrupted_upgrade_reopens_original_and_retries(self):
        original = self.file.read_bytes()
        with patch.object(Path, "replace", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                TaskManagement(self.file).save()
        self.assertEqual(self.file.read_bytes(), original)
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])
        TaskManagement(self.file).save()
        self.assertEqual(TaskManagement(self.file).get_task(4), self.old["tasks"][0])

    def test_missing_references_are_never_reused_by_new_entities(self):
        self.old["daily_plans"]["2026-11-01"]["task_ids"].append(10)
        self.old["goals"][0]["task_ids"].append(11)
        self.file.write_text(json.dumps(self.old), encoding="utf8")
        tm = TaskManagement(self.file)
        new_task = tm.create_task_from_idea(tm.create_idea("独立事项")["id"])
        self.assertEqual(new_task["id"], 12)
        self.assertIsNone(tm.read_plan_history("2026-11-01")["tasks"][-1]["current"])

    def test_non_object_source_must_not_become_empty_workbench(self):
        self.file.write_bytes(b"[]")
        with self.assertRaises(ValueError):
            TaskManagement(self.file)
        self.assertEqual(self.file.read_bytes(), b"[]")

    def test_reopen_cannot_invent_old_plan_status(self):
        task = self.old["tasks"][1]
        task.pop("deleted_at")
        task["created_at"] = "2026-10-01T12:00:00"
        self.file.write_text(json.dumps(self.old), encoding="utf8")
        tm = TaskManagement(self.file)
        tm.set_task_status(9, "in_progress", "2026-11-04T10:00:00")
        self.assertIsNone(tm.read_plan_history("2026-11-01")["tasks"][0]["status"])

    def test_history_retains_missing_and_deleted_without_substituting_current(self):
        plan = self.old["daily_plans"]["2026-11-01"]
        plan["task_ids"].append(17)
        plan["task_snapshots"] = {"4": {"title": "原名", "weight": 2, "minutes": 0,
                                       "tags": [], "private": "internal"}}
        self.old["tasks"][1].update(weight=7, minutes=46, tags=["现标签"])
        self.file.write_text(json.dumps(self.old), encoding="utf8")
        original = self.file.read_bytes()
        tm = TaskManagement(self.file)
        history = tm.read_plan_history("2026-11-01")
        self.assertEqual([t["id"] for t in history["tasks"]], [9, 4, 17])
        deleted, reopened, missing = history["tasks"]
        self.assertEqual(deleted["current"], dict(title="例行", status="done", deleted=True))
        for key in ("title", "weight", "minutes", "tags", "status"):
            self.assertIsNone(deleted[key])
        self.assertEqual(reopened["status"], "done")
        self.assertEqual(reopened["title"], "原名")
        self.assertEqual(reopened["minutes"], 0)
        self.assertEqual(reopened["tags"], [])
        self.assertNotIn("private", reopened)
        self.assertIsNone(missing["current"])
        self.assertIsNone(history["summary"]["completed_count"])
        self.assertIsNone(history["summary"]["progress"])
        self.assertEqual(self.file.read_bytes(), original)

    def test_history_uses_beijing_cutoff_and_only_dated_evidence(self):
        self.old["tasks"][0]["status_history"] = [
            dict(at="", status="todo"), dict(at="2026-11-01T16:00:00Z", status="done")]
        self.old["tasks"][1]["completed_at"] = "2026-11-01T15:59:59Z"
        self.file.write_text(json.dumps(self.old), encoding="utf8")
        history = TaskManagement(self.file).read_plan_history("2026-11-01")
        self.assertEqual([t["status"] for t in history["tasks"]], ["done", None])
