import type {Task} from './tasks'

export const fieldLabels={goal_ids:'关联目标',estimate_minutes:'预计分钟',tag_ids:"任务标签",weight:"权重",value_basis:"价值依据",immediate_response:"即时响应",next_action:"下一步",title:'任务名称',description:'任务说明',project_id:'所属项目',planned_date:'计划执行日',due_at:'到期时间'}
export type Field=keyof typeof fieldLabels
export const fields=Object.keys(fieldLabels) as Field[]
export function editFields(task:Task){
 return {goal_ids:[...task.goal_ids],estimate_minutes:task.estimate_minutes,tag_ids:[...task.tag_ids],weight:task.weight,value_basis:task.value_basis,next_action:task.next_action,immediate_response:task.immediate_response,title:task.title,description:task.description,project_id:task.project_id,
  planned_date:task.planned_date||'',due_at:(task.due_at||'').slice(0,16)}
}
export function equal(a:unknown,b:unknown){
 if(Array.isArray(a)&&Array.isArray(b))return a.length===b.length&&a.every(i=>b.includes(i))
 return a===b
}
export function compare(original:Task,current:Task,form:ReturnType<typeof editFields>){
 const prior=editFields(original),latest=editFields(current)
 return fields.filter(key=>!equal(prior[key],latest[key])||!equal(prior[key],form[key])).map(key=>({
  key,before:prior[key],after:latest[key],draft:form[key],
  overlap:!equal(prior[key],latest[key])&&!equal(prior[key],form[key])&&!equal(latest[key],form[key])
 }))
}

export const operations:Record<string,string>={
 log_effort:'登记投入',task_transition:'状态变更',postpone:'延期',create_task:'新建任务',edit:'编辑',undo:'退回',set_task_status:'调整状态',create_task_from_idea:'从想法建立任务',
 create_project_task:'创建项目任务',delete_task:'移入回收站',restore_task:'恢复任务',
 set_task_planned_date:'调整计划日',set_task_due_at:'调整到期时间',generate_maintenance_tasks:'按规则生成任务',
 save_task_priority_inputs:'调整优先级依据',save_task_priority_override:'调整象限',save_task_next_action:'调整下一步',
 act_on_daily_plan_task:'更新今日计划',add_task_to_daily_plan:'加入今日计划',remove_task_from_daily_plan:'移出今日计划'
}

export function fieldText(value:unknown){if(Array.isArray(value))return value.map(i=>'#'+i).join('、')||'无标签';return typeof value==='boolean'?(value?'是':'否'):value||'未设置'}
