"""Read-only reconstruction from the original selection and dated evidence."""
from datetime import datetime, timedelta, timezone

BEIJING = timezone(timedelta(hours=8))


def _recorded_status(task, day, *, original=False):
    events = list(task.get("status_history", []))
    late={e.get('at') for e in events if isinstance(e,dict) and e.get('backfilled')} if original else set()
    if original:events=[e for e in events if not isinstance(e,dict) or not e.get('backfilled')]
    if task.get("completed_at") and task['completed_at'] not in late:
        events.append({"at": task["completed_at"], "status": "done"})
    latest = status = None
    for event in events:
        if not isinstance(event, dict) or event.get("inferred") or not event.get("status"):
            continue
        try:
            at = datetime.fromisoformat(event.get("at", "").replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=BEIJING)
        if at.astimezone(BEIJING).date().isoformat() <= day and (latest is None or at >= latest):
            latest, status = at, event["status"]
    return status


def plan_history(plan, day, tasks):
    result = {"plan_date": day, "plan": None, "tasks": [], "summary": None}
    if plan is None:
        return result
    records = result["tasks"]
    by_id = {task["id"]: task for task in tasks}
    snapshots = plan.get("task_snapshots", {})
    rocks = plan.get("big_rock_task_ids")
    result["plan"] = {"task_ids": list(plan["task_ids"]), "big_rock_task_ids": rocks}
    for ident in plan["task_ids"]:
        task = by_id.get(ident)
        saved = snapshots.get(str(ident), {})
        row = {key: saved.get(key) for key in ("title", "weight", "minutes", "tags")}
        row.update(id=ident, status=saved.get("status") or _recorded_status(task or {}, day,original=True),
                   current=None if task is None else {
                       "title": task["title"], "status": task["status"],
                       "deleted": bool(task.get("deleted_at"))})
        records.append(row)
    complete = None
    if all(row["status"] is not None for row in records):
        complete = sum(row["status"] == "done" for row in records)
    progress = complete / len(records) if records and complete is not None else None
    result["summary"] = dict(task_count=len(records), completed_count=complete,
                             big_rock_count=None if rocks is None else len(rocks),
                             progress=progress,
                             progress_percent=None if progress is None else int(progress * 100 + 0.5))
    return result
