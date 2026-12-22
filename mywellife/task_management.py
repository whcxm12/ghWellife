from copy import deepcopy
from contextlib import contextmanager
from .audit import make_event
from .goal_audit import audited, undo_goal_edit
from .goal_periods import BEIJING, validated_parent, goal_view
from .task_audit import journal
from .task_tags import TaskTags
from .task_lifecycle import TaskLifecycle
from .task_filters import TaskFilters
from .effort import Effort, validate_minutes
from .ideas import Ideas
from .task_bulk import TaskBulk
from .goal_work import GoalWork
from .goal_scope import Scope
from .goal_cycle import GoalCycle
from .rule_cycle import RuleCycle
from .day_targets import DayTargets
from .work_archive import WorkArchive
from .project_state import reconcile, guarded, blockers, members
from .plan_history import plan_history
from .project_tree import project_fields, tree_version, progress
from .model_audit import audited_model, undo_model_edit
from . import maintenance_schedule
from . import indicators
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import json
import math
import hashlib
from tempfile import NamedTemporaryFile
from pathlib import Path
import threading
from urllib.parse import urlsplit

STATUS_LABELS = {"todo": "待办", "in_progress": "进行中", "waiting": "等待中",
                 "paused": "已暂停", "done": "已完成", "cancelled": "已取消"}
GOAL_KIND_LABELS = {"quantitative": "量化", "qualitative": "定性"}
PROJECT_STATUS_LABELS = {"not_started": "未开始", "active": "进行中", "completed": "已完成",
                         "pending": "待确认", "paused": "已暂停", "cancelled": "已取消"}
QUADRANT_LABELS = {
    "important_urgent": "重要且紧急（第一象限）",
    "important_not_urgent": "重要但不紧急（第二象限）",
    "not_important_urgent": "不重要但紧急（第三象限）",
    "not_important_not_urgent": "不重要也不紧急（第四象限）",
}


def _reserve_existing_ids(data):
    """Never reuse an identity still referenced by a plan, goal or journal."""
    def reserve(kind, ident):
        counter = f"next_{kind}_id"
        if counter in data and type(ident) is int:
            data[counter] = max(data[counter], ident + 1)

    for kind in ("idea", "task", "goal", "project", "maintenance_rule", "ai_model"):
        for item in data[kind + "s"]:
            reserve(kind, item["id"])
            reserve("idea", item.get("source_idea_id"))
            reserve("project", item.get("project_id"))
            reserve("project", item.get("parent_project_id"))
            reserve("maintenance_rule", item.get("maintenance_rule_id"))
            reserve("goal", item.get("monthly_goal_id"))
            reserve("goal", item.get("parent_goal_id"))
    for record in (*data["daily_plans"].values(), *data["goals"]):
        for field, values in record.items():
            if field.endswith("task_ids"):
                for ident in values:
                    reserve("task", ident)
    for event in data.get("audit_events", ()):
        reserve(event.get("object_type"), event.get("object_id"))


class StaleTaskError(ValueError):
    pass


class TaskManagement(TaskTags, TaskLifecycle, TaskFilters, Effort, Ideas, TaskBulk, GoalWork, Scope, WorkArchive, GoalCycle, RuleCycle, DayTargets):
    def __init__(self, data_file=None):
        self.data_file = (
            Path(data_file)
            if data_file
            else Path.cwd() / "data" / "mywellife.json"
        )
        self.lock = threading.RLock()
        self.data = {
            "ideas": [],
            "tasks": [],
            "task_tags": [],
            "task_filters": [],
            "next_filter_id": 1,
            "default_filter": None,
            "goals": [],
            "projects": [],
            "maintenance_rules": [],
            "daily_plans": {},
            "daily_plan_limit": 6,
            "big_rock_limit": 3,
            "daily_plan_generation_time": "06:00",
            "summaries": {},
            "summary_states": {},
            "daily_summary_generation_time": "22:00",
            "ai_model": None,
            "ai_models": [],
            "next_ai_model_id": 1,
            "goal_draft": None,
            "next_idea_id": 1,
            "next_task_id": 1,
            "next_goal_id": 1,
            "next_project_id": 1,
            "next_maintenance_rule_id": 1,
            "urgency_threshold_hours": 48,
        }
        if self.data_file.exists():
            # Upgrade in memory. Opening a copy never rewrites the source file.
            stored = json.loads(self.data_file.read_text(encoding="utf-8"))
            if not isinstance(stored, dict):
                raise ValueError("Invalid workbench data")
            self.data.update(stored)
            _reserve_existing_ids(self.data)
            for project in self.data["projects"]:
                project.setdefault("parent_project_id", None)
        if self.data["ai_model"] and not self.data["ai_models"]:
            legacy_model = dict(self.data["ai_model"])
            legacy_model.update(
                {
                    "id": self.data["next_ai_model_id"],
                    "sort_order": 1,
                    "auto_summary_allowed": False,
                }
            )
            self.data["next_ai_model_id"] += 1
            self.data["ai_models"].append(legacy_model)
        self.data.setdefault("audit_events", [])
        self.data.setdefault("task_edit_recovery", {})
        self._revision_snapshots = {}
        self._business_transaction_depth = 0
        for collection in ('tasks', 'maintenance_rules'):
            for item in self.data[collection]:
                self._revision_snapshots[(collection, item['id'])] = self._revision_payload(item)

    def validate_ai_model(self, name, base_url, api_key, model):
        name = name.strip()
        base_url = base_url.strip()
        api_key = api_key.strip()
        model = model.strip()
        if not all((name, base_url, api_key, model)):
            raise ValueError("Model configuration fields are required")
        parsed_url = urlsplit(base_url)
        if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
            raise ValueError("Model endpoint must be an HTTP(S) URL")
        return name, base_url, api_key, model

    @audited_model(create=True)
    def save_ai_model(self, name, base_url, api_key, model, auto_summary_allowed=False):
        name, base_url, api_key, model = self.validate_ai_model(
            name, base_url, api_key, model
        )
        with self.lock:
            configuration = {
                "id": self.data["next_ai_model_id"],
                "name": name,
                "base_url": base_url,
                "api_key": api_key,
                "model": model,
                "sort_order": len(self.data["ai_models"]) + 1,
                "auto_summary_allowed": bool(auto_summary_allowed),
            }
            self.data["next_ai_model_id"] += 1
            self.data["ai_models"].append(configuration)
            self.save()
            return configuration

    @audited_model()
    def update_ai_model(
        self,
        model_id,
        name,
        base_url,
        api_key,
        model,
        auto_summary_allowed=False,
        sort_order=None,
    ):
        with self.lock:
            configuration = self.get_ai_model(model_id)
            api_key = api_key.strip() or configuration["api_key"]
            name, base_url, api_key, model = self.validate_ai_model(
                name, base_url, api_key, model
            )
            if sort_order is not None:
                sort_order = int(sort_order)
                if sort_order < 1:
                    raise ValueError("Model order must be positive")
            configuration.update(
                {
                    "name": name,
                    "base_url": base_url,
                    "api_key": api_key,
                    "model": model,
                    "auto_summary_allowed": bool(auto_summary_allowed),
                }
            )
            if sort_order is not None:
                ordered_models = list(self.list_ai_models())
                ordered_models.remove(configuration)
                ordered_models.insert(
                    min(sort_order - 1, len(ordered_models)), configuration
                )
                for index, item in enumerate(ordered_models, start=1):
                    item["sort_order"] = index
                self.data["ai_models"] = ordered_models
            self.save()
            return configuration

    def list_ai_models(self):
        return tuple(
            sorted(self.data["ai_models"], key=lambda item: item["sort_order"])
        )

    def list_public_ai_models(self):
        from .dashboard_pages import public_endpoint
        with self.lock:
            return [{**{k: m[k] for k in ('id', 'name', 'model', 'sort_order', 'auto_summary_allowed')},
                     'base_url': public_endpoint(m['base_url']), 'has_api_key': bool(m.get('api_key'))}
                    for m in self.list_ai_models()]

    def update_ai_model_public(self, model_id, name, base_url, model, auto_summary_allowed, sort_order):
        endpoint = urlsplit(base_url)
        if endpoint.username or endpoint.password or endpoint.query or endpoint.fragment:
            raise ValueError('凭据只能通过网页密钥字段配置。')
        self.update_ai_model(model_id, name, base_url, '', model, auto_summary_allowed, sort_order)
        return next(m for m in self.list_public_ai_models() if m['id'] == model_id)

    def undo_ai_model_edit(self, event_id):
        return undo_model_edit(self, event_id)

    def get_ai_model(self, model_id=None):
        models = self.list_ai_models()
        if model_id in (None, ""):
            return models[0] if models else None
        for configuration in models:
            if configuration["id"] == int(model_id):
                return configuration
        raise KeyError(model_id)

    @journal('create_idea')
    def create_idea(self, text, created_at=None):
        text = text.strip()
        if not text:
            raise ValueError("Idea text is required")
        with self.lock:
            idea = {"id": self.data["next_idea_id"], "text": text}
            if created_at:
                idea['created_at']=created_at
            self.data["next_idea_id"] += 1
            self.data["ideas"].append(idea)
            self.save()
            return idea

    @journal('create_task_from_idea')
    def create_task_from_idea(self, idea_id, created_at=None):
        with self.lock:
            idea = self.get_idea(idea_id)
            for existing_task in self.data["tasks"]:
                if existing_task["source_idea_id"] == idea["id"]:
                    return existing_task
            task = {
                "id": self.data["next_task_id"],
                "title": idea["text"],
                "status": "todo",
                "source_idea_id": idea["id"],
                "created_at": created_at or datetime.now().isoformat(),
                "planned_date": "",
                "due_at": "",
                "next_action": "",
            }
            self.data["next_task_id"] += 1
            self.data["tasks"].append(task)
            self.save()
            return task

    @journal('create_project_from_idea')
    def create_project_from_idea(
        self, idea_id, title, purpose, expected_outcome
    ):
        title = title.strip()
        purpose = purpose.strip()
        expected_outcome = expected_outcome.strip()
        if not title or not purpose or not expected_outcome:
            raise ValueError("Project title, purpose and expected outcome are required")
        with self.lock:
            idea = self.get_idea(idea_id)
            for existing_project in self.data["projects"]:
                if existing_project["source_idea_id"] == idea["id"]:
                    return existing_project
            project = {
                "id": self.data["next_project_id"],
                "parent_project_id": None,
                "title": title,
                "purpose": purpose,
                "expected_outcome": expected_outcome,
                "source_idea_id": idea["id"],
                "status": "active",
            }
            self.data["next_project_id"] += 1
            self.data["projects"].append(project)
            self.save()
            return project

    def project_tree_version(self):
        with self.lock:
            return tree_version(self.data)

    @journal('create_project')
    def create_project(self, title, goal_ids=None, **fields):
        ident = self.data['next_project_id']
        values = project_fields(self.list_projects(), ident, title, **fields)
        project = dict(values, id=ident, source_idea_id=None, status='not_started')
        self.data['projects'].append(project)
        self.data['next_project_id'] += 1
        if goal_ids is not None:
            self.set_memberships('project_ids',ident,goal_ids)
        return project

    @journal('edit_project')
    def edit_project(self, project_id, version, title, goal_ids=None, **fields):
        if version != self.project_tree_version():
            raise StaleTaskError('Project hierarchy changed')
        project = self.get_project(project_id)
        editable = ('purpose', 'description', 'expected_outcome', 'parent_project_id',
                    'planned_start', 'planned_end')
        prior = {k: project[k] for k in editable if k in project}
        project.update(project_fields(self.list_projects(), project_id, title, **(prior | fields)))
        if goal_ids is not None:
            self.set_memberships('project_ids',project_id,goal_ids)
        return project

    def list_projects(self):
        return tuple(p for p in self.data["projects"] if not p.get('deleted_at'))

    def get_project(self, project_id):
        for project in self.data["projects"]:
            if project["id"] == project_id:
                return project
        raise KeyError(project_id)

    @journal('complete_project')
    def complete_project(self, project_id, expected_outcome_achieved, completed_at=None):
        if not expected_outcome_achieved:
            raise ValueError("Expected outcome must be confirmed")
        with self.lock:
            project = self.get_project(project_id)
            if project["status"] != "completed":
                if any(blockers(members(self.data)[project_id])):
                    raise ValueError("Unfinished project work")
                project["completed_at"] = completed_at or datetime.now().isoformat()
                project.setdefault("started_at",project["completed_at"])
            project["status"] = "completed"
            self.save()
            return project

    @journal('reopen_project')
    def reopen_project(self, project_id):
        with self.lock:
            project = self.get_project(project_id)
            project["status"] = "active"
            project.pop("completed_at", None)
            self.save()
            return project

    @journal('project_state')
    def set_project_state(self,ident,status):
        p=self.get_project(ident)
        if status not in ('paused','cancelled','active') or p['status']=='completed':
            raise ValueError('Invalid state')
        p['status']=status
        return p

    @journal('create_project_task')
    def create_project_task(self, project_id, title, created_at=None):
        title = title.strip()
        if not title:
            raise ValueError("Task title is required")
        with self.lock:
            project = self.get_project(project_id)
            task = {
                "id": self.data["next_task_id"],
                "title": title,
                "status": "todo",
                "source_idea_id": project["source_idea_id"],
                "entry": "project",
                "context_project_id": project_id,
                "project_id": project["id"],
                "created_at": created_at or datetime.now().isoformat(),
                "planned_date": "",
                "due_at": "",
                "next_action": "",
            }
            self.data["next_task_id"] += 1
            self.data["tasks"].append(task)
            self.save()
            return task

    def list_project_tasks(self, project_id):
        return tuple(
            task
            for task in self.list_tasks()
            if task.get("project_id") == project_id
        )

    def get_project_task_counts(self, project_id):
        tasks = [t for t in self.list_project_tasks(project_id) if t['status']!='cancelled']
        return sum(task["status"] == "done" for task in tasks), len(tasks)

    def project_progress(self, project_id):
        with self.lock:
            return progress(self.data, project_id)

    @journal('project_link')
    def link_project_task(self, project_id, task_id, counted=False, link_weight='', remove=False):
        project = self.get_project(project_id)
        task = self.get_task(task_id)
        if not remove and (task.get('deleted_at') or task.get('project_id') == project_id):
            raise ValueError('Only link active external tasks')
        weight = None if not link_weight else float(link_weight)
        if weight is not None and (not math.isfinite(weight) or weight <= 0):
            raise ValueError('Invalid link weight')
        links = [link for link in project.get('task_links', []) if link['task_id'] != task_id]
        if not remove:
            links.append(dict(task_id=task_id, counted=counted, weight=weight))
        project['task_links'] = links
        return project

    @journal('set_task_status')
    def set_task_status(self, task_id, status, changed_at=None, *, persist=True):
        if status not in STATUS_LABELS:
            raise ValueError("Unknown task status")
        with self.lock:
            task = self.get_task(task_id)
            previous_status = task["status"]
            if (previous_status=='done' and status!='done' and task.get('maintenance_rule_id')
                    and self.get_maintenance_rule(task['maintenance_rule_id'])['frequency']=='completion_based'):
                raise ValueError('Cannot undo a confirmed recurring completion')
            if status not in ('paused','waiting'):
                task.pop('resume_date',None)
            task['status_revision'] = task.get('status_revision', 0) + 1
            changed_at = changed_at or datetime.now().isoformat()
            if previous_status != status:
                history = task.setdefault("status_history", [])
                if not history:
                    history.append({
                        "at": task.get("created_at", ""),
                        "inferred": True,
                        "status": "todo" if previous_status == "done" else previous_status,
                    })
                    if previous_status == "done" and task.get("completed_at"):
                        history.append({"at": task["completed_at"], "status": "done"})
                history.append({"at": changed_at, "status": status})
            task["status"] = status
            if status == "done":
                if previous_status != "done" or not task.get("completed_at"):
                    task["completed_at"] = changed_at or datetime.now().isoformat()
            else:
                task["completed_at"] = ""
            if status == "done" and previous_status != "done":
                task.pop("completion_note",None)
                rule_id = task.get("maintenance_rule_id")
                if rule_id is not None:
                    rule = self.get_maintenance_rule(rule_id)
                    if rule.get("frequency") == "completion_based":
                        rule['cycle']=rule.get('cycle',0)+1
                        completion_date = datetime.fromisoformat(
                            task["completed_at"]
                        ).date()
                        rule["next_due_date"] = (
                            completion_date + timedelta(days=rule["interval_days"])
                        ).isoformat()
            if persist:
                self.save()
            return task

    @journal('delete_task')
    def delete_task(self, task_id, deleted_at=None):
        deleted_at = deleted_at or datetime.now().isoformat()
        with self.lock:
            task = self.get_task(task_id)
            task["deleted_at"] = deleted_at
            plan = self.data["daily_plans"].get(deleted_at[:10])
            if plan is not None:
                for field in (
                    "task_ids",
                    "big_rock_task_ids",
                    "required_task_ids",
                    "candidate_task_ids",
                    "manually_removed_task_ids",
                ):
                    plan[field] = [
                        current_id
                        for current_id in plan.get(field, ())
                        if current_id != task_id
                    ]
                self._update_daily_plan_over_limit(plan)
            self.save()
            return task

    @journal('restore_task')
    def restore_task(self, task_id):
        with self.lock:
            task = self.get_task(task_id)
            task["deleted_at"] = ""
            self.save()
            return task

    def list_deleted_tasks(self):
        return tuple(task for task in self.data["tasks"] if task.get("deleted_at"))

    def _task_fields(self, title, description, project_id, planned_date, due_at, **extra):
        if extra.get('estimate_minutes') is not None:
            validate_minutes(extra['estimate_minutes'])
        if extra.keys() - {'weight', 'immediate_response', 'value_basis', 'next_action','tag_ids','estimate_minutes'}:
            raise ValueError('Unknown task field')
        weight = extra.get('weight', 1)
        if type(weight) not in (int, float) or not math.isfinite(weight) or weight <= 0:
            raise ValueError('请输入大于零的任务权重')
        if type(extra.get('immediate_response', False)) is not bool:
            raise ValueError('Invalid immediate response')
        for key in ('value_basis', 'next_action'):
            value = extra.get(key, '')
            if not isinstance(value, str) or len(value) > 10000:
                raise ValueError('Invalid details')
            value.encode('utf8')
        if any(not isinstance(value, str) for value in (title, description, planned_date, due_at)):
            raise ValueError("Text fields must be strings")
        title.encode("utf-8")
        description.encode("utf-8")
        title = title.strip()
        if not title or len(title) > 500 or len(description) > 10000:
            raise ValueError("Title must be 1-500 characters; description at most 10000 characters")
        if any(ord(char) < 32 and char not in "\n\r\t" for char in title + description):
            raise ValueError("Invalid text control character")
        if project_id is not None and (type(project_id) is not int or project_id <= 0):
            raise ValueError("Invalid project identifier")
        if planned_date and (len(planned_date) != 10 or date.fromisoformat(planned_date).isoformat() != planned_date):
            raise ValueError("Invalid planned date")
        if due_at:
            if len(due_at) != 16:
                raise ValueError("Invalid due time")
            datetime.strptime(due_at, "%Y-%m-%dT%H:%M")
        if project_id is not None:
            try:
                if self.get_project(project_id).get('deleted_at'):
                    raise ValueError('Project deleted')
            except KeyError:
                raise ValueError("Project does not exist") from None
        return dict(title=title, description=description, project_id=project_id,
                    planned_date=planned_date, due_at=due_at, **extra)

    @journal('create_task')
    def create_task(self, title, description='', project_id=None, planned_date='', due_at='',
                    weight=1, value_basis='', next_action='', immediate_response=False,
                    entry='tasks', created_at=None, tag_ids=None,
                    context_project_id=None, counted=False, link_weight='',estimate_minutes=None,source_idea_id=None,goal_ids=None):
        if entry=='idea':
            self.live_idea(source_idea_id)
        elif source_idea_id is not None:
            raise ValueError('Invalid source')
        if entry=='project':
            self.get_project(context_project_id)
            if context_project_id==project_id and (counted or link_weight):
                raise ValueError('Direct tasks use their own weight')
        elif entry not in ('today', 'tasks','idea','goal') or context_project_id is not None or counted or link_weight:
            raise ValueError('Invalid creation entry')
        fields = self._task_fields(title, description, project_id, planned_date, due_at,
                                   weight=weight, value_basis=value_basis, next_action=next_action,estimate_minutes=estimate_minutes,
                                   immediate_response=immediate_response, tag_ids=self.validate_tags([] if tag_ids is None else tag_ids))
        task = dict(fields, id=self.data['next_task_id'], entry=entry, source_idea_id=source_idea_id,
                    priority_override='', status='todo', created_at=created_at or datetime.now().isoformat())
        self.data['tasks'].append(task)
        self.data['next_task_id'] += 1
        if goal_ids is not None:
            self.set_memberships('task_ids',task['id'],goal_ids)
        if entry=='project':
            task['context_project_id']=context_project_id
            if context_project_id!=project_id:
                self.link_project_task(context_project_id,task['id'],counted,link_weight)
        return task

    @guarded
    def edit_task(self, task_id, version, title, description, project_id, planned_date, due_at, **extra):
        """Old clients only update fields included in their original form."""
        with self.lock:
            task = self.get_task(task_id)
            if task.get("deleted_at"):
                raise KeyError(task_id)
            if version != self.daily_plan_task_version(task_id):
                raise StaleTaskError("Task changed; refresh before editing")
            goal_ids=extra.pop('goal_ids',None)
            fields = self._task_fields(title, description, project_id, planned_date, due_at, **extra)
            if 'tag_ids' in fields:
                fields['tag_ids']=self.validate_tags(fields['tag_ids'],task.get('tag_ids',[]))
            defaults = dict(weight=1, immediate_response=False, project_id=None, tag_ids=[],estimate_minutes=None)
            before = {key: task.get(key, defaults.get(key, '')) for key in fields}
            changed = [key for key, value in fields.items() if before[key] != value]
            if goal_ids is not None:
                before['goal_ids']=self.linked_goals('task_ids',task_id)
                self.set_memberships('task_ids',task_id,goal_ids)
                if set(before['goal_ids'])!=set(goal_ids):
                    changed.append('goal_ids')
            if not changed:
                return task
            original = deepcopy(self.data)
            snapshots = deepcopy(self._revision_snapshots)
            try:
                task.update(fields)
                self._refresh_revisions()
                event = make_event('tasks', 'task', task_id, 'edit', changed)
                self.data['audit_events'].append(event)
                projects = {}
                removed_link = None
                if "project_id" in changed:
                    if project_id is not None:
                        links = self.get_project(project_id).get('task_links', [])
                        removed_link = next((link for link in links if link['task_id']==task_id),None)
                        if removed_link:
                            links.remove(removed_link)
                            self.data['audit_events'].append(make_event('tasks','project',project_id,
                                                                        'transfer',['task_links']))
                    projects = {str(pid): self._project_version(pid)
                                for pid in (before["project_id"], project_id) if pid is not None}
                # Only changed fields may be viewed through the owner's detail request.
                self.data['task_edit_recovery'][event['id']] = dict(
                    before=before, after={key: goal_ids if key=='goal_ids' else fields[key] for key in changed},
                    project_versions=projects,removed_link=removed_link,
                    version=self.daily_plan_task_version(task_id), used=False)
                self.save()
            except Exception:
                self.data = original
                self._revision_snapshots = snapshots
                raise
            return task

    def list_audit_events(self, task_id=None):
        with self.lock:
            return deepcopy([event for event in self.data['audit_events']
                             if task_id is None or (event['object_type'] == 'task' and event['object_id'] == task_id)])

    def _project_version(self, project_id):
        last_event = next((event["id"] for event in reversed(self.data["audit_events"])
                           if event["object_type"] == "project" and event["object_id"] == project_id), None)
        payload = json.dumps([self.get_project(project_id), last_event], sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()

    def task_edit_changes(self, task_id, event_id):
        """Allow only a specific task's editable values in the owner's detail view."""
        with self.lock:
            event = next((row for row in self.data["audit_events"]
                          if row["id"] == event_id and row["module"] == "tasks"
                          and row["object_type"] == "task" and row["object_id"] == task_id
                          and row["operation"] in ("edit", "undo")), None)
            if not event:
                raise KeyError(event_id)
            undo = event["operation"] == "undo"
            record = self.data["task_edit_recovery"].get(event["undo_of"] if undo else event_id)
            if not record or "after" not in record:
                return {}
            changes = {}
            allowed = {"title", "description", "project_id", "planned_date", "due_at",
                       "weight", "immediate_response", "value_basis", "next_action", "tag_ids","estimate_minutes"}
            for key in event["changed_fields"]:
                if key in allowed and key in record["before"] and key in record["after"]:
                    old, new = record["before"][key], record["after"][key]
                    changes[key] = dict(before=new, after=old) if undo else dict(before=old, after=new)
            return changes

    @guarded
    def undo_task_edit(self, event_id):
        with self.lock:
            event = next((event for event in self.data['audit_events'] if event['id'] == event_id), None)
            if event is None or event['operation'] != 'edit' or event['module'] != 'tasks':
                raise KeyError(event_id)
            task_id = event['object_id']
            task = self.get_task(task_id)
            recovery = self.data['task_edit_recovery'].get(event_id)
            if (not recovery or recovery['used'] or task.get('deleted_at')
                    or recovery['version'] != self.daily_plan_task_version(task_id)):
                raise StaleTaskError('Later changes prevent undo; refresh the task')
            before = recovery['before']
            if 'tag_ids' in event['changed_fields']:
                try:
                    self.validate_tags(before['tag_ids'],task.get('tag_ids',[]))
                except ValueError:
                    raise StaleTaskError('Tag changed after edit') from None
            if "project_id" in event["changed_fields"]:
                try:
                    versions = recovery.get("project_versions")
                    if not versions or any(self._project_version(int(pid)) != version
                                           for pid, version in versions.items()):
                        raise StaleTaskError("Project changed after this edit")
                except KeyError:
                    raise StaleTaskError("Project no longer exists") from None
            if before['project_id'] is not None:
                try:
                    self.get_project(before['project_id'])
                except KeyError:
                    raise StaleTaskError('Original project no longer exists') from None
            original = deepcopy(self.data)
            snapshots = deepcopy(self._revision_snapshots)
            try:
                if recovery.get('removed_link'):
                    project=self.get_project(task['project_id'])
                    project['task_links'].append(recovery['removed_link'])
                    self.data['audit_events'].append(make_event('tasks','project',project['id'],
                                                               'undo_transfer',['task_links']))
                if 'goal_ids' in event['changed_fields']:
                    self.set_memberships('task_ids',task_id,before['goal_ids'])
                task.update({k:v for k,v in before.items() if k!='goal_ids'})
                recovery['used'] = True
                self.data['audit_events'].append(make_event('tasks', 'task', task_id, 'undo',
                    event['changed_fields'], undo_of=event_id))
                self.save()
            except Exception:
                self.data = original
                self._revision_snapshots = snapshots
                raise
            return task

    @journal('set_task_planned_date')
    def set_task_planned_date(self, task_id, planned_date):
        if planned_date:
            parsed_date = date.fromisoformat(planned_date)
            if parsed_date.isoformat() != planned_date:
                raise ValueError("Invalid planned date")
        with self.lock:
            task = self.get_task(task_id)
            task["planned_date"] = planned_date
            self.save()
            return task

    @journal('set_task_due_at')
    def set_task_due_at(self, task_id, due_at):
        if due_at:
            datetime.strptime(due_at, "%Y-%m-%dT%H:%M")
        with self.lock:
            task = self.get_task(task_id)
            task["due_at"] = due_at
            self.save()
            return task

    @journal('save_task_priority_inputs')
    def save_task_priority_inputs(self, task_id, value_basis, immediate_response):
        with self.lock:
            task = self.get_task(task_id)
            task["value_basis"] = value_basis.strip()
            task["immediate_response"] = bool(immediate_response)
            self.save()
            return task

    @journal('save_task_next_action')
    def save_task_next_action(self, task_id, next_action):
        with self.lock:
            task = self.get_task(task_id)
            task["next_action"] = next_action.strip()
            self.save()
            return task

    @journal('save_task_priority_override')
    def save_task_priority_override(self, task_id, priority_override):
        if priority_override and priority_override not in QUADRANT_LABELS:
            raise ValueError("Unknown priority quadrant")
        with self.lock:
            task = self.get_task(task_id)
            task["priority_override"] = priority_override
            self.save()
            return task

    def get_urgency_threshold(self):
        return self.data["urgency_threshold_hours"]

    @journal('set_urgency_threshold')
    def set_urgency_threshold(self, hours):
        try:
            hours = int(hours)
        except ValueError as error:
            raise ValueError("Urgency threshold must be an integer") from error
        if hours < 0:
            raise ValueError("Urgency threshold cannot be negative")
        with self.lock:
            self.data["urgency_threshold_hours"] = hours
            self.save()
            return hours

    def get_task_priority(self, task, now):
        linked_goals = self.priority_goals(task['id'], now.date().isoformat())
        value_basis = task.get("value_basis", "")
        important = bool(linked_goals or value_basis)
        threshold = self.data["urgency_threshold_hours"]
        immediate = task.get("immediate_response") and task['status'] not in ('done','cancelled')
        urgent = bool(immediate)
        reasons = []
        if linked_goals:
            reasons.append(
                "已关联当前目标："
                + "、".join(goal["title"] for goal in linked_goals)
                + "，与核心目标相关联。"
            )
        if value_basis:
            reasons.append(f"价值依据：{value_basis}，具有长期收益或不可替代职责。")
        if not important:
            reasons.append("未关联当前目标，也未记录价值依据，暂判为不重要。")
        if immediate:
            reasons.append("本人标记需要立即响应，判定为紧急。")
        due_at = task.get("due_at", "")
        if due_at and task["status"] not in ("done","cancelled"):
            due_time = datetime.strptime(due_at, "%Y-%m-%dT%H:%M")
            current_time = now.replace(tzinfo=None)
            if due_time < current_time:
                urgent = True
                reasons.append("任务已逾期，判定为紧急。")
            elif due_time - current_time <= timedelta(hours=threshold):
                urgent = True
                reasons.append(f"任务进入 {threshold} 小时临近到期阈值，判定为紧急。")
        if not urgent:
            reasons.append(
                f"无即时响应或临近到期压力，临近阈值为 {threshold} 小时，暂判为不紧急。"
            )
        if important:
            quadrant = "important_urgent" if urgent else "important_not_urgent"
        else:
            quadrant = "not_important_urgent" if urgent else "not_important_not_urgent"
        priority_override = task.get("priority_override", "")
        if priority_override:
            quadrant = priority_override
            reasons.append(f"本人手动调整为{QUADRANT_LABELS[quadrant]}，以本人调整为准。")
        return {
            "quadrant": quadrant,
            "label": QUADRANT_LABELS[quadrant],
            "reasons": tuple(reasons),
        }

    def has_schedule_conflict(self, task):
        planned_date = task.get("planned_date", "")
        due_at = task.get("due_at", "")
        return bool(
            planned_date
            and due_at
            and date.fromisoformat(planned_date)
            > datetime.strptime(due_at, "%Y-%m-%dT%H:%M").date()
        )

    def is_task_overdue(self, task, now):
        due_at = task.get("due_at", "")
        return bool(
            due_at
            and task["status"] not in ("done","cancelled")
            and datetime.strptime(due_at, "%Y-%m-%dT%H:%M") < now
        )

    def list_due_tasks(self, now, overdue_only=False):
        plan = self.data["daily_plans"].get(now.date().isoformat()) or {}
        planned_task_ids = set(plan.get("task_ids", ()))
        return tuple(
            task
            for task in self.list_tasks()
            if task["id"] not in planned_task_ids
            and task.get("due_at")
            and task["status"] not in ("done","cancelled")
            and (
                self.is_task_overdue(task, now)
                if overdue_only
                else True
            )
        )

    def list_schedule_conflicts(self):
        return tuple(
            task for task in self.list_tasks() if self.has_schedule_conflict(task)
        )

    @audited('create', 'goal')
    def create_goal(
        self,
        period_type,
        period,
        title,
        completion_criterion,
        kind,
        target_value="",
        monthly_goal_id="",
        parent_goal_id=None,
        indicator=None, registered=None,
    ):
        if monthly_goal_id and parent_goal_id:
            raise ValueError("Choose one parent")
        title = title.strip()
        completion_criterion = completion_criterion.strip()
        if not title or not completion_criterion:
            raise ValueError("Goal title and completion criterion are required")
        if kind not in GOAL_KIND_LABELS:
            raise ValueError("Unknown goal kind")
        target_value = target_value.strip()
        if kind == "quantitative":
            try:
                target_number = Decimal(target_value)
            except InvalidOperation as error:
                raise ValueError("A numeric target is required") from error
            if not target_number.is_finite():
                raise ValueError("A finite numeric target is required")
        else:
            target_value = ""
        parent = validated_parent(self, period_type, period, int(monthly_goal_id) if monthly_goal_id else parent_goal_id)
        if monthly_goal_id and period_type != "week":
            raise ValueError("Only a weekly goal can link a monthly goal")
        if monthly_goal_id and parent['period_type'] != "month":
            raise ValueError("A weekly goal can only link a monthly goal")
        with self.lock:
            goal = {
                "id": self.data["next_goal_id"], "track_history": True,
                "period_type": period_type,
                "period": period,
                "title": title,
                "completion_criterion": completion_criterion,
                "kind": kind,
                "target_value": target_value,
                "actual_value": "",
                "achieved": False,
                "parent_goal_id": parent['id'] if parent else None,
                "monthly_goal_id": parent['id'] if parent and period_type == 'week' and parent['period_type'] == 'month' else None,
                "task_ids": [],
            }
            if indicator is not None:
                indicators.configure(self, goal, indicator, registered or datetime.now(BEIJING).date().isoformat())
            self.data["next_goal_id"] += 1
            self.data["goals"].append(goal)
            self.save()
            return goal

    @audited('edit', 'goal', recover=True)
    def save_goal_progress(self, goal_id, actual_value="", achieved=False, updated_at=None):
        with self.lock:
            goal = self.mutable_goal(goal_id)
            if goal["kind"] == "quantitative":
                if goal.get("indicator"):
                    indicators.number(actual_value)
                try:
                    actual_number = Decimal(actual_value.strip())
                except InvalidOperation as error:
                    raise ValueError("A numeric actual value is required") from error
                if not actual_number.is_finite():
                    raise ValueError("A finite numeric actual value is required")
                goal["actual_value"] = actual_value.strip()
            else:
                goal["achieved"] = bool(achieved)
            goal["progress_updated_at"] = updated_at or datetime.now().isoformat()
            self.save()
            return goal

    @audited('edit', 'goal', recover=True)
    def add_task_to_goal(self, goal_id, task_id):
        with self.lock:
            goal = self.mutable_goal(goal_id)
            task = self.get_task(task_id)
            if task["id"] not in goal["task_ids"]:
                goal["task_ids"].append(task["id"])
                self.save()
            return goal

    def undo_goal_edit(self, event_id):
        return undo_goal_edit(self, event_id)

    @audited('edit','goal')
    def update_goal_member(self,goal_id,collection,ident,linked):
        if collection not in ('task_ids','project_ids'):
            raise ValueError('Invalid member')
        goal=self.mutable_goal(goal_id)
        item=self.get_task(ident) if collection=='task_ids' else self.get_project(ident)
        if item.get('deleted_at'):
            raise ValueError('Unavailable')
        ids=goal.setdefault(collection,[])
        if linked and ident not in ids:
            ids.append(ident)
        if not linked and ident in ids:
            ids.remove(ident)
        return goal

    @audited('edit', 'goal', recover=True)
    def link_monthly_goal(self, goal_id, monthly_goal_id=None):
        with self.lock:
            goal = self.get_goal(goal_id)
            if goal['period_type'] != 'week':
                raise ValueError('Only weekly goals link monthly goals')
            if monthly_goal_id is not None and self.get_goal(monthly_goal_id)['period_type'] != 'month':
                raise ValueError('A monthly goal is required')
            return self.link_goal_parent(goal_id, monthly_goal_id)

    @audited('edit', 'goal', recover=True)
    def link_goal_parent(self, goal_id, parent_goal_id):
        goal = self.mutable_goal(goal_id)
        parent = validated_parent(self, goal['period_type'], goal['period'], parent_goal_id, goal_id)
        goal['parent_goal_id'] = parent_goal_id
        goal['monthly_goal_id'] = (parent_goal_id if parent and goal['period_type'] == 'week'
                                   and parent['period_type'] == 'month' else None)
        self.save()
        return goal

    def list_goal_tasks(self, goal_id):
        goal = self.get_goal(goal_id)
        active_tasks = {task["id"]: task for task in self.list_tasks()}
        return tuple(
            active_tasks[task_id]
            for task_id in goal["task_ids"]
            if task_id in active_tasks
        )

    def list_goals(self):
        return tuple(g for g in self.data["goals"] if not g.get('deleted_at'))

    def get_goal(self, goal_id):
        for goal in self.data["goals"]:
            if goal["id"] == goal_id:
                return goal
        raise KeyError(goal_id)

    def get_dashboard_goal_status(self, goal, today=None):
        if goal.get('snapshot'):return goal['snapshot']['result']['progress']
        if goal.get('cancelled_at'):return '已取消'
        if goal.get('indicator'):
            return indicators.measure(goal, today or datetime.now(BEIJING).date().isoformat())['progress']
        if goal["kind"] == "qualitative":
            if goal.get('project_ids') or goal.get('scope') or goal.get('task_ids'):
                day=today or datetime.now(BEIJING).date().isoformat()
                period=goal_view(goal)
                if period['start']<=day<=period['end']:
                    return self.scope_progress(goal)['progress']
            return "已达成" if goal["achieved"] else "未达成"
        actual_value = goal["actual_value"]
        target_value = goal["target_value"]
        target_number = Decimal(target_value)
        if target_number == 0:
            progress = "不适用"
        else:
            actual_number = Decimal(actual_value or "0")
            percentage = (actual_number * 100 / target_number).quantize(
                Decimal("0.01")
            )
            progress = format(percentage.normalize(), "f") + "%"
        return (
            f"实际值：{actual_value or '未登记'} / 目标值：{target_value}；"
            f"完成度：{progress}"
        )

    def get_goal_period_context(self, now):
        today = now.astimezone(BEIJING).date() if now.tzinfo else now.date()
        week_start = today - timedelta(days=today.weekday())
        iso_year, iso_week, _ = today.isocalendar()
        return {
            "current_week": f"{iso_year}-W{iso_week:02d}",
            "current_day": today.isoformat(),
            "current_year": f"{today.year:04}",
            "current_quarter": f"{today.year:04}-Q{(today.month-1)//3+1}",
            "current_month": f"{today.year}-{today.month:02d}",
            "week_start": f"{week_start.isoformat()}（周一）",
        }

    def get_navigation_items(self):
        return ({
            "key": "task_management",
            "label": "任务管理",
            "path": "daily-plan/",
            "children": (
                {"key": "daily_plan", "label": "今日计划", "path": "daily-plan/"},
                {"key": "tasks", "label": "任务列表", "path": "tasks/"},
                {"key": "projects", "label": "项目管理", "path": "projects/"},
                {"key": "ideas", "label": "想法管理", "path": "ideas/"},
                {"key": "goals", "label": "目标管理", "path": "goals/"},
                {"key": "rules", "label": "维护规则", "path": "maintenance-rules/"},
                {"key": "summaries", "label": "每日总结", "path": "summaries/"},
                {"key": "recycle", "label": "回收站", "path": "tasks/recycle/"},
                {"key": "task_settings", "label": "设置", "path": "tasks/settings/"},
            ),
        },)

    def get_dashboard_sections(self, now):
        iso_year, iso_week, _ = now.isocalendar()
        periods = (
            ("week", f"{iso_year}-W{iso_week:02d}", "本周目标", "本周目标待设定"),
            ("month", f"{now.year}-{now.month:02d}", "本月目标", "本月目标待设定"),
        )
        sections = []
        plan = self.get_daily_plan(now.date().isoformat(), now=now)
        if plan is None:
            sections.append(
                {
                    "title": "今日主要任务",
                    "items": [
                        {
                            "title": "今日计划尚未生成",
                            "detail_path": "daily-plan/",
                            "link_label": "查看今日计划",
                        }
                    ],
                }
            )
        else:
            tasks = [self.get_task(task_id) for task_id in plan["task_ids"]]
            completed_count = sum(task["status"] == "done" for task in tasks)
            big_rock_task_ids = set(plan["big_rock_task_ids"])
            sections.append(
                {
                    "title": "今日主要任务",
                    "summary": f"今日任务进度：{completed_count} / {len(tasks)} 已完成",
                    "progress": completed_count / len(tasks) if tasks else 0,
                    "items": [
                        {
                            "title": task["title"],
                            "detail_path": f"tasks/{task['id']}/",
                            "link_label": "查看任务",
                            "status": STATUS_LABELS[task["status"]],
                            "emphasis": (
                                "大石头" if task["id"] in big_rock_task_ids else ""
                            ),
                        }
                        for task in tasks
                    ],
                }
            )
        for period_type, period, title, empty_title in periods:
            goals = [
                goal
                for goal in self.list_goals()
                if goal["period_type"] == period_type and goal["period"] == period
            ]
            items = [
                {
                    "title": goal["title"],
                    "detail_path": f"goals/{goal['id']}/",
                    "link_label": "查看目标",
                    "status": self.get_dashboard_goal_status(goal),
                }
                for goal in goals
            ]
            if not items:
                items = [
                    {
                        "title": empty_title,
                        "detail_path": f"goals/#create-{period_type}-title",
                        "link_label": "前往填写",
                    }
                ]
            sections.append({"title": title, "items": items})
        return tuple(sections)

    @audited('draft', 'goal_draft')
    def save_goal_draft(self, draft):
        with self.lock:
            self.data["goal_draft"] = draft
            self.save()

    def get_goal_draft(self):
        return self.data["goal_draft"]

    @audited('confirm', 'goal_draft')
    def confirm_goal_draft(self, changed_at=None):
        with self.lock:
            draft = self.get_goal_draft()
            if draft is None or draft.get("status") != "draft":
                raise ValueError("The goal draft has already been confirmed")
            goal = self.create_goal(
                draft["period_type"],
                draft["period"],
                draft["title"],
                draft["completion_criterion"],
                draft["kind"],
                draft["target_value"],
            )
            for proposed_task in draft["proposed_tasks"]:
                task = {
                    "id": self.data["next_task_id"],
                    "title": proposed_task["title"],
                    "status": "todo",
                    "source_idea_id": None,
                    "created_at": changed_at or datetime.now().isoformat(),
                    "planned_date": proposed_task["planned_date"],
                    "due_at": proposed_task["due_at"],
                }
                self.data["next_task_id"] += 1
                self.data["tasks"].append(task)
                goal["task_ids"].append(task["id"])
            for change in draft["task_changes"]:
                task = self.get_task(change["task_id"])
                for field in ("status", "planned_date", "due_at"):
                    if field not in change:
                        continue
                    if field == "status":
                        self.set_task_status(task["id"], change[field], changed_at)
                    else:
                        task[field] = change[field]
            draft["status"] = "confirmed"
            draft["goal_id"] = goal["id"]
            self.save()
            return goal

    @journal('create_maintenance_rule')
    def create_maintenance_rule(self, title, day_of_month, lead_days):
        title = title.strip()
        if not title:
            raise ValueError("Maintenance rule title is required")
        try:
            day_of_month = int(day_of_month)
            lead_days = int(lead_days)
        except ValueError as error:
            raise ValueError("Maintenance calendar values must be integers") from error
        if not 1 <= day_of_month <= 31:
            raise ValueError("Maintenance day must be between 1 and 31")
        if lead_days < 0:
            raise ValueError("Maintenance lead days cannot be negative")
        with self.lock:
            rule = {
                "id": self.data["next_maintenance_rule_id"],
                "title": title,
                "frequency": "monthly",
                "day_of_month": day_of_month,
                "lead_days": lead_days,
            }
            self.data["next_maintenance_rule_id"] += 1
            self.data["maintenance_rules"].append(rule)
            self.save()
            return rule

    @journal('create_completion_maintenance_rule')
    def create_completion_maintenance_rule(
        self, title, first_due_date, interval_days, lead_days
    ):
        title = title.strip()
        if not title:
            raise ValueError("Maintenance rule title is required")
        parsed_date = date.fromisoformat(first_due_date)
        if parsed_date.isoformat() != first_due_date:
            raise ValueError("Invalid first due date")
        try:
            interval_days = int(interval_days)
            lead_days = int(lead_days)
        except ValueError as error:
            raise ValueError("Maintenance interval values must be integers") from error
        if interval_days < 1:
            raise ValueError("Maintenance interval must be positive")
        if lead_days < 0:
            raise ValueError("Maintenance lead days cannot be negative")
        with self.lock:
            rule = {
                "id": self.data["next_maintenance_rule_id"],
                "title": title,
                "frequency": "completion_based",
                "first_due_date": first_due_date,
                "interval_days": interval_days,
                "lead_days": lead_days,
            }
            self.data["next_maintenance_rule_id"] += 1
            self.data["maintenance_rules"].append(rule)
            self.save()
            return rule

    def list_maintenance_rules(self):
        return tuple(r for r in self.data["maintenance_rules"] if not r.get('deleted_at'))

    def get_maintenance_rule(self, rule_id):
        for rule in self.data["maintenance_rules"]:
            if rule["id"] == rule_id:
                return rule
        raise KeyError(rule_id)

    @journal('update_maintenance_rule')
    def update_maintenance_rule(
        self,
        rule_id,
        title,
        lead_days,
        day_of_month=None,
        first_due_date=None,
        interval_days=None,
    ):
        title = title.strip()
        if not title:
            raise ValueError("Maintenance rule title is required")
        with self.lock:
            rule = self.get_maintenance_rule(rule_id)
            if rule.get('deleted_at') or rule.get('terminated'):raise ValueError()
            try:
                lead_days = int(lead_days)
            except ValueError as error:
                raise ValueError("Maintenance lead days must be an integer") from error
            if lead_days < 0:
                raise ValueError("Maintenance lead days cannot be negative")
            changes = {"title": title, "lead_days": lead_days}
            if rule.get("frequency") not in ("monthly","completion_based") or rule.get('month_days'):
                raise ValueError("Use the calendar schedule editor")
            if rule.get("frequency") == "completion_based":
                parsed_date = date.fromisoformat(first_due_date)
                if parsed_date.isoformat() != first_due_date:
                    raise ValueError("Invalid first due date")
                try:
                    interval_days = int(interval_days)
                except ValueError as error:
                    raise ValueError("Maintenance interval must be an integer") from error
                if interval_days < 1:
                    raise ValueError("Maintenance interval must be positive")
                changes.update(
                    {
                        "first_due_date": first_due_date,
                        "interval_days": interval_days,
                    }
                )
            else:
                try:
                    day_of_month = int(day_of_month)
                except ValueError as error:
                    raise ValueError("Maintenance day must be an integer") from error
                if not 1 <= day_of_month <= 31:
                    raise ValueError("Maintenance day must be between 1 and 31")
                changes["day_of_month"] = day_of_month
            previous_next_due = rule.get("next_due_date")
            rule.update(changes)
            if (
                rule.get("frequency") == "completion_based"
                and previous_next_due
                and not any(
                    task.get("maintenance_rule_id") == rule_id
                    and task.get("maintenance_due_date") == previous_next_due
                    for task in self.data["tasks"]
                )
            ):
                completed_occurrences = [
                    task
                    for task in self.data["tasks"]
                    if task.get("maintenance_rule_id") == rule_id
                    and task["status"] == "done"
                    and task.get("completed_at")
                ]
                if completed_occurrences:
                    latest_completion = max(
                        task["completed_at"] for task in completed_occurrences
                    )
                    rule["next_due_date"] = (
                        datetime.fromisoformat(latest_completion).date()
                        + timedelta(days=interval_days)
                    ).isoformat()
            self.save()
            return rule

    @journal('set_completion_maintenance_next_due_date')
    def set_completion_maintenance_next_due_date(self, rule_id, next_due_date, now=None):
        parsed_date = date.fromisoformat(next_due_date)
        if parsed_date.isoformat() != next_due_date:
            raise ValueError("Invalid next due date")
        with self.lock:
            rule = self.get_maintenance_rule(rule_id)
            if rule.get('deleted_at') or rule.get('terminated'):raise ValueError()
            if rule.get("frequency") != "completion_based":
                raise ValueError("Not a completion-based maintenance rule")
            rule["next_due_date"] = next_due_date
            rule["paused"] = False
            if now is not None:
                maintenance_schedule.require_future(rule, now)
                maintenance_schedule.generate(self, (rule,), now)
            self.save()
            return rule

    @journal('pause_completion_maintenance_rule')
    def pause_completion_maintenance_rule(self, rule_id):
        with self.lock:
            rule = self.get_maintenance_rule(rule_id)
            if rule.get('deleted_at') or rule.get('terminated'):raise ValueError()
            if rule.get("frequency") != "completion_based":
                raise ValueError("Not a completion-based maintenance rule")
            rule["paused"] = True
            self.save()
            return rule

    def list_maintenance_tasks(self, rule_id):
        return tuple(
            task
            for task in self.data["tasks"]
            if task.get("maintenance_rule_id") == rule_id
        )

    @journal('save_schedule')
    def save_schedule(self, now, fields, rule_id=None):
        rule = maintenance_schedule.candidate(self, fields, rule_id)
        if not rule_id or (not rule.get('next_due_date') and rule.get('first_due_date') != self.get_maintenance_rule(rule_id).get('first_due_date')):
            maintenance_schedule.require_future(rule, now)
        if rule_id:
            if fields.get('sync'):
                maintenance_schedule.synchronization(self,rule,True,fields.get('sync_version',''))
            self.get_maintenance_rule(rule_id).update(rule)
            rule = self.get_maintenance_rule(rule_id)
        else:
            rule['id'] = self.data['next_maintenance_rule_id']
            self.data['next_maintenance_rule_id'] += 1
            self.data['maintenance_rules'].append(rule)
        maintenance_schedule.generate(self, (rule,), now)
        self.save()
        return rule

    @journal('generate_maintenance_tasks', automatic=True)
    def generate_maintenance_tasks(self, now):
        self.wake_rules(now)
        return maintenance_schedule.generate(self, self.list_maintenance_rules(), now, automatic=True)

    @staticmethod
    def is_task_eligible_for_daily_plan(task, plan_date):
        return task["status"] in ("todo","in_progress") and (
            not task.get("planned_date") or task["planned_date"] <= plan_date
        )

    def read_plan_history(self, plan_date):
        with self.lock:
            plan = self.data["daily_plans"].get(plan_date)
            return deepcopy(plan_history(plan, plan_date, self.data["tasks"]))

    @journal('get_daily_plan', automatic=True)
    def get_daily_plan(self, plan_date, now=None):
        plan = self.data["daily_plans"].get(plan_date)
        if plan is not None:
            plan.setdefault("manually_removed_task_ids", [])
            if now is not None and plan_date == now.date().isoformat():
                # Refresh only today's plan; past selections remain historical records.
                future_ids = {
                    task["id"] for task in self.list_tasks()
                    if (task.get("planned_date", "") > plan_date and task.get('early_day')!=plan_date)
                    or task["status"] in ('waiting','paused','cancelled')
                }
                changed = False
                for field in ("task_ids", "big_rock_task_ids", "required_task_ids", "candidate_task_ids"):
                    refreshed = [task_id for task_id in plan[field] if task_id not in future_ids]
                    if refreshed != plan[field]:
                        plan[field] = refreshed
                        changed = True
                if changed:
                    self._update_daily_plan_over_limit(plan)
                known_ids = {
                    task_id
                    for field in (
                        "task_ids",
                        "candidate_task_ids",
                        "manually_removed_task_ids",
                    )
                    for task_id in plan[field]
                }
                new_candidate_ids = [
                    task["id"]
                    for task in self.list_tasks()
                    if task["id"] not in known_ids
                    and self.is_task_eligible_for_daily_plan(task, plan_date)
                ]
                if new_candidate_ids:
                    plan["candidate_task_ids"].extend(new_candidate_ids)
                if changed or new_candidate_ids:
                    self.save()
        return plan

    @staticmethod
    def _update_daily_plan_over_limit(plan):
        plan["over_limit"] = len(plan["task_ids"]) > plan["limit"]

    @journal('add_task_to_daily_plan')
    def add_task_to_daily_plan(self, plan_date, task_id):
        with self.lock:
            plan = self.get_daily_plan(plan_date)
            if plan is None:
                raise ValueError("Daily plan has not been generated")
            task = self.get_task(task_id)
            if (
                task_id not in plan["candidate_task_ids"]
                or task.get("deleted_at")
                or not self.is_task_eligible_for_daily_plan(task, plan_date)
            ):
                raise ValueError("Task is not a daily plan candidate")
            plan["candidate_task_ids"].remove(task_id)
            plan["manually_removed_task_ids"] = [
                current_id
                for current_id in plan["manually_removed_task_ids"]
                if current_id != task_id
            ]
            plan["task_ids"].append(task_id)
            task['plan_membership_revision'] = task.get('plan_membership_revision', 0) + 1
            self._update_daily_plan_over_limit(plan)
            self.save()
            return plan

    def daily_plan_task_version(self, task_id):
        """Snapshot includes rule changes and all task edits, including status history."""
        task = self.get_task(task_id)
        rule = self.get_maintenance_rule(task['maintenance_rule_id']) if task.get('maintenance_rule_id') else None
        payload = {key: value for key, value in task.items() if key != 'daily_plan_undo'}
        memberships=self.linked_goals('task_ids',task_id)
        if memberships:
            payload['goal_ids']=memberships
        return hashlib.sha256(json.dumps([payload, rule], sort_keys=True).encode()).hexdigest()

    @journal('act_on_daily_plan_task')
    def act_on_daily_plan_task(self, plan_date, task_id, action, version, now):
        with self.lock:
            if plan_date != now.date().isoformat():
                raise ValueError('Stale plan date')
            plan = self.get_daily_plan(plan_date, now=now)
            task = self.get_task(task_id)
            if (not plan or task.get('deleted_at')
                    or (task.get('planned_date', '') > plan_date and task.get('early_day')!=plan_date)
                    or version != self.daily_plan_task_version(task_id)):
                raise ValueError('Stale daily plan operation')
            if action == 'add':
                return self.add_task_to_daily_plan(plan_date, task_id)
            if task_id not in plan['task_ids']:
                raise ValueError('Task has been removed')
            if action == 'remove':
                return self.remove_task_from_daily_plan(plan_date, task_id)
            if action == 'complete':
                if task['status'] not in ('todo', 'in_progress'):
                    raise ValueError('Task is already complete')
                previous_status = task['status']
                self.transition(task_id,'done',now,confirmed=True)
                self._refresh_revisions()
                if not task.get('maintenance_rule_id'):
                    task['daily_plan_undo'] = {
                        'date': plan_date, 'status': previous_status,
                        'version': self.daily_plan_task_version(task_id),
                    }
            elif action == 'undo':
                undo = task.get('daily_plan_undo', {})
                if (task.get('maintenance_rule_id') or task['status'] != 'done'
                        or undo.get('date') != plan_date or undo.get('version') != version):
                    raise ValueError('Completion cannot be undone')
                self.set_task_status(task_id, undo['status'], changed_at=now.isoformat(), persist=False)
                task.pop('daily_plan_undo', None)
            else:
                raise ValueError('Unknown plan action')
            self.save()
            return task

    @journal('remove_task_from_daily_plan')
    def remove_task_from_daily_plan(self, plan_date, task_id):
        with self.lock:
            plan = self.get_daily_plan(plan_date)
            if plan is None or task_id not in plan["task_ids"]:
                raise ValueError("Task is not in the daily plan")
            task = self.get_task(task_id)
            task['plan_membership_revision'] = task.get('plan_membership_revision', 0) + 1
            for field in ("task_ids", "big_rock_task_ids", "required_task_ids"):
                plan[field] = [
                    current_id for current_id in plan[field] if current_id != task_id
                ]
            if task_id not in plan["candidate_task_ids"]:
                plan["candidate_task_ids"].append(task_id)
            if task_id not in plan["manually_removed_task_ids"]:
                plan["manually_removed_task_ids"].append(task_id)
            self._update_daily_plan_over_limit(plan)
            self.save()
            return plan

    def get_daily_plan_settings(self):
        return {
            "daily_plan_limit": self.data["daily_plan_limit"],
            "big_rock_limit": self.data["big_rock_limit"],
            "generation_time": self.data["daily_plan_generation_time"],
        }

    @journal('save_daily_plan_settings')
    def save_daily_plan_settings(self, daily_plan_limit, big_rock_limit, generation_time):
        try:
            daily_plan_limit = int(daily_plan_limit)
            big_rock_limit = int(big_rock_limit)
            parsed_time = datetime.strptime(generation_time, "%H:%M")
        except ValueError as error:
            raise ValueError("Invalid daily plan settings") from error
        if parsed_time.strftime("%H:%M") != generation_time:
            raise ValueError("Invalid daily plan generation time")
        if daily_plan_limit < 1:
            raise ValueError("Daily plan limit must be positive")
        if not 0 <= big_rock_limit <= daily_plan_limit:
            raise ValueError("Big rock limit must fit within the daily plan limit")
        with self.lock:
            self.data["daily_plan_limit"] = daily_plan_limit
            self.data["big_rock_limit"] = big_rock_limit
            self.data["daily_plan_generation_time"] = generation_time
            self.save()

    @journal('generate_daily_plan', automatic=True)
    def generate_daily_plan(self, now):
        plan_date = now.date().isoformat()
        with self.lock:
            existing_plan = self.data["daily_plans"].get(plan_date)
            if existing_plan is not None:
                return self.get_daily_plan(plan_date, now=now)
            generation_hour, generation_minute = map(
                int, self.data["daily_plan_generation_time"].split(":")
            )
            if (now.hour, now.minute) < (generation_hour, generation_minute):
                return None
            eligible_tasks = [
                task
                for task in self.list_tasks()
                if self.is_task_eligible_for_daily_plan(task, plan_date)
            ]
            priorities = {
                task["id"]: self.get_task_priority(task, now)
                for task in eligible_tasks
            }
            targets = self.day_targets(plan_date)
            required_tasks = [
                task
                for task in eligible_tasks
                if task["id"] in targets or task.get("immediate_response")
                or (
                    task.get("due_at")
                    and task["due_at"][:10] <= plan_date
                )
            ]
            required_tasks.sort(
                key=lambda task: (task.get("due_at") or "9999-12-31T23:59", task["id"])
            )
            selected_ids = {task["id"] for task in required_tasks}
            remaining_slots = max(
                self.data["daily_plan_limit"] - len(required_tasks), 0
            )
            big_rock_candidates = [
                task
                for task in eligible_tasks
                if task["id"] not in selected_ids
                and priorities[task["id"]]["quadrant"]
                in ("important_urgent", "important_not_urgent")
            ]
            big_rock_candidates.sort(
                key=lambda task: (
                    0
                    if priorities[task["id"]]["quadrant"] == "important_urgent"
                    else 1,
                    task.get("due_at") or "9999-12-31T23:59",
                    task["id"],
                )
            )
            preferred = [task['id'] for task in required_tasks if task['id'] in targets]
            big_rocks = big_rock_candidates[
                : min(max(0,self.data["big_rock_limit"]-len(preferred)), remaining_slots)
            ]
            selected_ids.update(task["id"] for task in big_rocks)
            remaining_slots -= len(big_rocks)
            quadrant_order = {
                "important_urgent": 0,
                "important_not_urgent": 1,
                "not_important_urgent": 2,
            }
            fill_candidates = [
                task
                for task in eligible_tasks
                if task["id"] not in selected_ids
                and priorities[task["id"]]["quadrant"] in quadrant_order
            ]
            fill_candidates.sort(
                key=lambda task: (
                    quadrant_order[priorities[task["id"]]["quadrant"]],
                    task.get("due_at") or "9999-12-31T23:59",
                    task["id"],
                )
            )
            fills = fill_candidates[:remaining_slots]
            selected_tasks = [*required_tasks, *big_rocks, *fills]
            selected_ids.update(task["id"] for task in fills)
            plan = {
                "date": plan_date,
                "task_ids": [task["id"] for task in selected_tasks],
                "big_rock_task_ids": (preferred if len(preferred)<=self.data["big_rock_limit"] else []) + [task["id"] for task in big_rocks],
                "required_task_ids": [task["id"] for task in required_tasks],
                "candidate_task_ids": [
                    task["id"]
                    for task in eligible_tasks
                    if task["id"] not in selected_ids
                ],
                "manually_removed_task_ids": [],
                "limit": self.data["daily_plan_limit"],
                "big_rock_limit": self.data["big_rock_limit"],
                "over_limit": len(required_tasks) > self.data["daily_plan_limit"],
            }
            self.data["daily_plans"][plan_date] = plan
            self.save()
            return plan

    def get_daily_summary_generation_time(self):
        return self.data["daily_summary_generation_time"]

    def is_before_daily_summary_generation(self, summary_date, now):
        generation_hour, generation_minute = map(
            int, self.get_daily_summary_generation_time().split(":")
        )
        return summary_date == now.date().isoformat() and (
            now.hour,
            now.minute,
        ) < (generation_hour, generation_minute)

    def get_due_daily_summary_date(self, now):
        summary_date = now.date().isoformat()
        if self.has_summary(summary_date) or self.is_before_daily_summary_generation(
            summary_date, now
        ):
            return None
        return summary_date

    @audited('edit', 'summary_settings', recover=True)
    def save_daily_summary_generation_time(self, generation_time):
        try:
            parsed_time = datetime.strptime(generation_time, "%H:%M")
        except ValueError as error:
            raise ValueError("Invalid daily summary generation time") from error
        if parsed_time.strftime("%H:%M") != generation_time:
            raise ValueError("Invalid daily summary generation time")
        with self.lock:
            self.data["daily_summary_generation_time"] = generation_time
            self.save()

    @staticmethod
    def _task_created_on_or_before(task, summary_date):
        created_at = task.get("created_at", "")
        return not created_at or created_at[:10] <= summary_date

    @staticmethod
    def _task_state_on_date(task, summary_date):
        """Return end-of-day status and completion time; retain legacy records."""
        history = task.get("status_history", [])
        if history:
            eligible = [entry for entry in history if entry["at"][:10] <= summary_date]
            if eligible:
                entry = max(enumerate(eligible), key=lambda item: (item[1]["at"], item[0]))[1]
                return entry["status"], entry["at"] if entry["status"] == "done" else ""
        completed_at = task.get("completed_at", "")
        if task["status"] == "done" and completed_at[:10] > summary_date:
            return "todo", ""
        return task["status"], completed_at

    def get_daily_summary_ai_data(self, summary_date):
        tasks = []
        for task in self.list_tasks():
            if not self._task_created_on_or_before(task, summary_date):
                continue
            status, completed_at = self._task_state_on_date(task, summary_date)
            if status != "done" or completed_at.startswith(summary_date):
                tasks.append({"title": task["title"], "status": status})
        goal_progress = [
            {
                "title": goal["title"],
                "actual_value": goal["actual_value"],
                "target_value": goal["target_value"],
                "achieved": goal["achieved"],
            }
            for goal in self.data["goals"]
            if goal.get("progress_updated_at", "").startswith(summary_date)
        ]
        return {"tasks": tasks, "goal_progress": goal_progress}

    def get_daily_summary_next_actions(self, summary_date, now=None):
        now = now or datetime.fromisoformat(f"{summary_date}T23:59:59")
        quadrant_order = {"important_urgent": 0, "important_not_urgent": 1}
        candidates = []
        for task in self.list_tasks():
            next_action = task.get("next_action", "").strip()
            status, completed_at = self._task_state_on_date(task, summary_date)
            if (
                not self._task_created_on_or_before(task, summary_date)
                or status != "done"
                or not completed_at.startswith(summary_date)
                or not next_action
            ):
                continue
            quadrant = self.get_task_priority(task, now)["quadrant"]
            if quadrant not in quadrant_order:
                continue
            candidates.append(
                (
                    quadrant_order[quadrant],
                    task.get("due_at") or "9999-12-31T23:59",
                    task["id"],
                    task,
                )
            )
        selected = []
        seen_projects = set()
        for _, _, _, task in sorted(candidates, key=lambda item: item[:3]):
            project_id = task.get("project_id")
            if project_id is not None and project_id in seen_projects:
                continue
            if project_id is not None:
                seen_projects.add(project_id)
            selected.append(task["next_action"].strip())
        return tuple(selected)

    def get_project_next_action_ai_data(self, summary_date=None):
        project_data = []
        for project in self.data["projects"]:
            completed_later = (
                summary_date is not None
                and project.get("completed_at", "")[:10] > summary_date
            )
            if project["status"] != "active" and not completed_later:
                continue
            tasks = [
                task
                for task in self.list_project_tasks(project["id"])
                if summary_date is None
                or self._task_created_on_or_before(task, summary_date)
            ]
            if any(task.get("next_action", "").strip() for task in tasks):
                continue
            completed_tasks = [
                {"title": task["title"], "status": "done"}
                for task in tasks
                if (
                    task["status"] if summary_date is None
                    else self._task_state_on_date(task, summary_date)[0]
                ) == "done"
            ]
            purpose = project["purpose"].strip()
            expected_outcome = project["expected_outcome"].strip()
            if not purpose or not expected_outcome or not completed_tasks:
                continue
            project_data.append(
                {
                    "project_purpose": purpose,
                    "expected_outcome": expected_outcome,
                    "completed_tasks": completed_tasks,
                }
            )
        return tuple(project_data)

    def list_summary_dates(self):
        with self.lock:
            return tuple(sorted(self.data['summaries']))

    def record_summary_draft(self, summary_date, operation='draft'):
        date.fromisoformat(summary_date)
        if operation not in ('draft', 'cancel_draft'):
            raise ValueError('Invalid summary draft action')
        with self.lock:
            before = deepcopy(self.data)
            try:
                self.data['audit_events'].append(make_event('summaries', 'summary', summary_date, operation, ['content']))
                self.save()
            except BaseException:
                self.data = before
                raise

    def has_summary(self, summary_date):
        return summary_date in self.data["summaries"]

    @audited('edit', 'summary', recover=True)
    def save_summary(self, summary_date, content):
        content = content.replace("\r\n", "\n").replace("\r", "\n")
        if len(content) > 200:
            raise ValueError("Summary content is limited to 200 characters")
        with self.lock:
            self.data["summaries"][summary_date] = content
            self.data["summary_states"][summary_date] = {
                "status": "saved",
                "source": "manual",
            }
            self.save()

    @audited('generate', 'summary')
    def save_generated_summary(self, summary_date, content, model_name):
        with self.lock:
            if self.has_summary(summary_date):
                return self.data["summaries"][summary_date]
            self.data["summaries"][summary_date] = content
            self.data["summary_states"][summary_date] = {
                "status": "saved",
                "source": "ai",
                "model_name": model_name,
            }
            self.save()
            return content

    @audited('pending', 'summary')
    def mark_summary_pending(self, summary_date):
        with self.lock:
            if not self.has_summary(summary_date):
                self.data["summary_states"][summary_date] = {"status": "pending"}
                self.save()

    def get_summary_state(self, summary_date):
        return self.data["summary_states"].get(summary_date, {})

    def get_summary(self, summary_date):
        return self.data["summaries"].get(summary_date, "")

    def list_ideas(self):
        return tuple(i for i in self.data["ideas"] if not i.get('deleted_at'))

    def list_tasks(self):
        return tuple(task for task in self.data["tasks"] if not task.get("deleted_at"))

    def get_idea(self, idea_id):
        for idea in self.data["ideas"]:
            if idea["id"] == idea_id:
                return idea
        raise KeyError(idea_id)

    def get_task(self, task_id):
        for task in self.data["tasks"]:
            if task["id"] == task_id:
                return task
        raise KeyError(task_id)

    def save(self):
        if self._business_transaction_depth or getattr(self, '_goal_transaction_depth', 0) or getattr(self, '_model_transaction_depth', 0):
            return
        self._refresh_revisions()
        self.data_file.parent.mkdir(parents=True, exist_ok=True)
        temporary_file = self.data_file.with_suffix(self.data_file.suffix + ".tmp")
        try:
            output = temporary_file.open("x", encoding="utf-8")
        except FileExistsError:
            if not temporary_file.is_file():
                raise
            # Preserve a leftover file from an interrupted process for inspection.
            output = NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                        dir=self.data_file.parent, suffix=".tmp")
            temporary_file = Path(output.name)
        try:
            with output:
                json.dump(self.data, output, ensure_ascii=False, indent=2)
            temporary_file.replace(self.data_file)
        except BaseException:
            temporary_file.unlink(missing_ok=True)
            raise

    @contextmanager
    def business_transaction(self):
        """Commit a bridge receipt and its business changes in one JSON replacement."""
        with self.lock:
            before = deepcopy(self.data)
            revisions = deepcopy(self._revision_snapshots)
            depth = self._business_transaction_depth
            self._business_transaction_depth = depth + 1
            try:
                yield
                if not depth:
                    reconcile(before,self.data)
                self._business_transaction_depth = depth
                self.save()
            except BaseException:
                self.data = before
                self._revision_snapshots = revisions
                raise
            finally:
                self._business_transaction_depth = depth

    @staticmethod
    def _revision_payload(item):
        return json.dumps({key: value for key, value in item.items()
                           if key not in ('daily_plan_undo', 'revision')}, sort_keys=True)

    def _refresh_revisions(self):
        """Persist monotonic versions so edits restored to an old value stay stale."""
        for collection in ('tasks', 'maintenance_rules'):
            for item in self.data[collection]:
                key = (collection, item['id'])
                payload = self._revision_payload(item)
                if self._revision_snapshots.get(key) != payload:
                    item['revision'] = item.get('revision', 0) + 1
                    self._revision_snapshots[key] = payload
