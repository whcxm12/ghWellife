from datetime import date, datetime
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .task_management import GOAL_KIND_LABELS, STATUS_LABELS


class AIModelError(Exception):
    pass


def request_model_content(configuration, purpose, data, system_prompt=None):
    prompts = {
        "draft_goal": (
            "你是个人目标助手。只根据提供的数据草拟目标，不执行任何业务变更。"
            "仅输出 JSON，字段为 title、completion_criterion、kind、target_value、"
            "proposed_tasks、task_changes。kind 只能是 quantitative 或 qualitative；"
            "proposed_tasks 项包含 title、planned_date、due_at；task_changes 项包含 "
            "task_id，可包含 status、planned_date、due_at、project_id（移动）、link（关联）或 delete（删除）。"
            "按 mode 区分新目标、分解既有目标、想法提取任务或项目。想法不修改已有任务，项目使用标题和完成标准。没有建议时返回空数组。"
        ),
        "daily_summary": (
            "你是个人每日总结助手。只根据提供的数据输出纯文本总结，最多 2000 字，"
            "依次涵盖当日完成重点、待跟进事项及有变化的目标进度。不要输出 JSON，"
            "不要补充数据中没有的事实。"
        ),
        "project_next_action": (
            "你是个人项目推进助手。只根据项目目的、预期成果和已完成任务，"
            "输出一句具体的下一步行动，不要输出 JSON，不要补充数据中没有的事实。"
            "依据不足时输出空文本。"
        ),
    }
    if system_prompt is None:
        if purpose not in prompts:
            raise ValueError("Unknown model purpose")
        system_prompt = prompts[purpose]
    elif not system_prompt.strip():
        raise ValueError("A module system prompt is required")
    payload = {
        "model": configuration["model"],
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": json.dumps(
                    {"purpose": purpose, **data}, ensure_ascii=False
                ),
            },
        ],
    }
    request = Request(
        configuration["base_url"],
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {configuration['api_key']}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=20) as response:
            payload = json.loads(response.read(1024 * 1024).decode("utf-8"))
        return payload["choices"][0]["message"]["content"]
    except (
        HTTPError,
        URLError,
        TimeoutError,
        KeyError,
        IndexError,
        TypeError,
        ValueError,
    ) as error:
        raise AIModelError("The configured model request failed") from error


def invoke_module_model(task_management, purpose, system_prompt, data, model_id=None):
    configuration = task_management.get_ai_model(model_id)
    if configuration is None:
        raise AIModelError("No model is configured")
    content = request_model_content(configuration, purpose, data, system_prompt)
    if not isinstance(content, str):
        raise AIModelError("The module check response must be text")
    if configuration.get('api_key') and configuration['api_key'] in content:
        raise AIModelError('The module response contains protected configuration')
    content = content.strip()
    if not content or len(content) > 200:
        raise AIModelError("The module check response must contain 1 to 200 characters")
    return {
        "content": content,
        "model_id": configuration["id"],
        "model_name": configuration["name"],
    }


def request_chat_completion(configuration, purpose, data):
    content = request_model_content(configuration, purpose, data)
    if content.startswith("```"):
        content = content.removeprefix("```json").removeprefix("```")
        content = content.removesuffix("```").strip()
    try:
        draft = json.loads(content)
    except (TypeError, ValueError) as error:
        raise AIModelError("The configured model returned invalid JSON") from error
    return validate_goal_draft(draft)


def validate_task_schedule(task):
    planned_date = task.get("planned_date", "")
    due_at = task.get("due_at", "")
    try:
        if planned_date:
            if date.fromisoformat(planned_date).isoformat() != planned_date:
                raise ValueError("Invalid planned date")
        if due_at:
            datetime.strptime(due_at, "%Y-%m-%dT%H:%M")
    except ValueError as error:
        raise AIModelError("A proposed task has an invalid schedule") from error


def validate_goal_draft(draft):
    if not isinstance(draft, dict):
        raise AIModelError("The model draft must be an object")
    title = str(draft.get("title", "")).strip()
    completion_criterion = str(draft.get("completion_criterion", "")).strip()
    kind = draft.get("kind", "")
    target_value = str(draft.get("target_value", "")).strip()
    if not title or not completion_criterion or kind not in GOAL_KIND_LABELS:
        raise AIModelError("The model draft is missing required goal fields")
    proposed_tasks = draft.get("proposed_tasks", [])
    task_changes = draft.get("task_changes", [])
    if not isinstance(proposed_tasks, list) or not isinstance(task_changes, list):
        raise AIModelError("The model actions must be lists")
    validated_tasks = []
    for task in proposed_tasks:
        if not isinstance(task, dict) or not str(task.get("title", "")).strip():
            raise AIModelError("A proposed task requires a title")
        validated_task = {
            "title": str(task["title"]).strip(),
            "planned_date": str(task.get("planned_date", "")),
            "due_at": str(task.get("due_at", "")),
        }
        validate_task_schedule(validated_task)
        validated_tasks.append(validated_task)
    validated_changes = []
    for change in task_changes:
        if not isinstance(change, dict):
            raise AIModelError("A proposed task change must be an object")
        try:
            task_id = int(change["task_id"])
        except (KeyError, TypeError, ValueError) as error:
            raise AIModelError("A proposed task change requires a task ID") from error
        validated_change = {"task_id": task_id}
        for field in ("status", "planned_date", "due_at"):
            if field in change:
                validated_change[field] = str(change[field])
        if "status" in validated_change and validated_change["status"] not in STATUS_LABELS:
            raise AIModelError("A proposed task change has an unknown status")
        if set(change)-{'task_id','status','planned_date','due_at','project_id','link','delete'}:
            raise AIModelError('Unknown field')
        for flag in ('link','delete'):
            if flag in change:
                if change[flag] is not True:raise AIModelError('Invalid choice')
                validated_change[flag]=True
        if 'project_id' in change:
            i=change['project_id']
            if i is not None and (type(i)is not int or i<1):raise AIModelError('Invalid move')
            validated_change['project_id']=i
        validate_task_schedule(validated_change)
        validated_changes.append(validated_change)
    return {
        "title": title,
        "completion_criterion": completion_criterion,
        "kind": kind,
        "target_value": target_value,
        "proposed_tasks": validated_tasks,
        "task_changes": validated_changes,
    }


def generate_goal_draft(
    task_management,
    period_type,
    period,
    guidance,
    include_notes,
    notes,
    include_attachments,
    attachment_text,
    model_id=None, mode='goal', source=0,
):
    from .proposals import inputs,version,describe,ChangedProposal
    tm=task_management
    if not model_id:raise AIModelError("Select a model")
    with tm.lock:
        configuration=tm.get_ai_model(model_id)
        if configuration is None:raise AIModelError("No model is configured")
        data=inputs(tm,mode,source,period_type,period.strip(),guidance)
        dependency=version(tm)
        prior=tm.get_goal_draft()
    if include_notes:data["notes"]=notes
    if include_attachments:data["attachments"]=[attachment_text]
    draft=request_chat_completion(configuration,"draft_goal",data)
    with tm.lock:
        if dependency!=version(tm) or prior is not tm.get_goal_draft():raise ChangedProposal()
        draft.update(period_type=data.get('period_type',period_type),period=data.get('period',''),
                     model_name=configuration['name'],status='draft',dependency=dependency,source=source,mode=mode)
        try:draft['effects']=describe(tm,draft)
        except (KeyError,TypeError,ValueError) as e:raise AIModelError('Invalid proposed effects') from e
        tm.save_goal_draft(draft)
        return draft


def request_daily_summary_content(configuration, data):
    content = request_model_content(configuration, "daily_summary", data)
    if not isinstance(content, str):
        raise AIModelError("The summary response must be text")
    content = content.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not content or len(content) > 2000:
        raise AIModelError("The summary must contain 1 to 2000 characters")
    return content


def combine_daily_summary_content(content, next_actions, project_suggestion=""):
    sections = []
    if next_actions:
        sections.append("已记录下一步：" + "；".join(next_actions))
    if project_suggestion:
        sections.append("建议：" + project_suggestion)
    sections.append(content)
    combined="\n".join(sections)
    return content if len(combined)>2000 else combined


def generate_project_next_action(task_management, configuration, summary_date=None):
    for data in task_management.get_project_next_action_ai_data(summary_date):
        try:
            content = request_model_content(configuration, "project_next_action", data)
        except AIModelError:
            continue
        if not isinstance(content, str):
            continue
        content = content.replace("\r\n", "\n").replace("\r", "\n").strip()
        content = content.removeprefix("建议：").strip()
        if not content or len(content) > 200:
            continue
        return content
    return ""


def generate_summary_draft(task_management, summary_date, model_id=None):
    configuration = task_management.get_ai_model(model_id)
    if configuration is None:
        raise AIModelError("No model is configured")
    data = {
        "date": summary_date,
        **task_management.get_daily_summary_ai_data(summary_date),
    }
    content = request_daily_summary_content(configuration, data)
    content = combine_daily_summary_content(
        content,
        task_management.get_daily_summary_next_actions(summary_date),
        generate_project_next_action(task_management, configuration, summary_date),
    )
    return content, configuration["name"]


def generate_daily_summary(task_management, summary_date, now):
    data = {
        "date": summary_date,
        **task_management.get_daily_summary_ai_data(summary_date),
    }
    configurations = [
        configuration
        for configuration in task_management.list_ai_models()
        if configuration["auto_summary_allowed"]
    ]
    for configuration in configurations:
        try:
            content = request_daily_summary_content(configuration, data)
            content = combine_daily_summary_content(
                content,
                task_management.get_daily_summary_next_actions(summary_date, now),
                generate_project_next_action(task_management, configuration, summary_date),
            )
            return task_management.save_generated_summary(
                summary_date, content, configuration["name"]
            )
        except AIModelError:
            continue
    task_management.mark_summary_pending(summary_date)
    return None


def advice(tm,scope,ident,model_id,now):
    """Read-only, explicitly requested advice with independently computed facts."""
    if not model_id:raise AIModelError('Select a model')
    day=now.date().isoformat()
    with tm.lock:
        config=tm.get_ai_model(model_id)
        if not config:raise AIModelError('Select a model')
        if scope=='plan' and ident is None:
            plan=tm.data['daily_plans'].get(day,{})
            totals=tm.workload(day)
            basis=[f"可用 {totals['capacity'] or '未设'} 分钟，预计 {totals['estimate'] or '未登记'} 分钟",
                   '超量，请本人取舍' if totals['over'] else '按已登记估时核对容量']
            for i in plan.get('task_ids',[]):
                t=tm.get_task(i)
                goals='、'.join(g['title'] for g in tm.priority_goals(i,day))
                basis.append(f"{t['title']} · {t.get('estimate_minutes') or '未估算'} 分钟 · 目标 {goals or '无'} · 象限 {tm.get_task_priority(t,now)['quadrant']}")
            for i in plan.get('manually_removed_task_ids',[]):
                basis.append('本人已移出，请勿建议加回 · '+tm.get_task(i)['title'])
        elif scope=='project' and type(ident)is int and ident>0:
            p=tm.get_project(ident)
            if p.get('deleted_at'):raise ValueError()
            from .project_tree import resolve
            basis=[f"{p['title']} · 计划结束 {p.get('planned_end') or '未设'}"]
            for i in sorted(resolve(tm.data,[ident],[])[1]):
                t=tm.get_task(i)
                basis.append(f"#{i} {t['title']} · {t['status']} · 到期 {t.get('due_at') or '未设'}")
                for change in t.get('postponements',[]):
                    basis.append(f"#{i} {change['at'][:10]} 延期 · {change['old_plan'] or '未设'} → {change['planned_date']}")
        else:raise ValueError()
    data=dict(scope=scope,date=day,basis=basis)
    prompt='请依据事实用中文给出简短建议。说明目标、容量、优先级或项目延期依据。不得改变本人选择或建议加回已移出任务。仅输出文本。'
    content=request_model_content(config,'work_advice',data,prompt)
    if not isinstance(content,str) or not content.strip() or len(content)>2000:raise AIModelError('Invalid advice')
    return dict(content=content.strip(),basis=basis)
