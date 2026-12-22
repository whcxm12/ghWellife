import {request} from './api'
import {basePath} from './main'
export interface GoalAuditEvent {id:string;at:string;operation:string;platform:string;object_type:string;object_id:string|number;changed_fields:string[];undo_of:string|null}
type Progress={done:number;count:number;percent:number|null}
export interface Goal {
 cancelled_at?:string;carried_to?:number;stopped?:boolean;latest?:{progress:string}
 snapshot?:{day:string;tasks:(GoalTask&{weight?:number;tag_ids?:number[]})[];tags:{id:number;name:string}[];projects:{id:number;title:string}[]}
 whole?:Progress;execution?:Progress;available?:number[];included?:number[];covered?:number[];pending?:number[];scope?:{increment?:number;mode?:string;tasks?:number[];projects?:number[]};project_ids:number[];indicator?:{unit:string;direction:string;baseline:string;increment:string;source:string;registered?:string;from_goal?:number};percent?:number|null;start:string;end:string;done:boolean|null;parent_goal_id:number|null;id:number;period_type:string;period:string;title:string;completion_criterion:string;kind:string;target_value:string;actual_value:string;achieved:boolean;monthly_goal_id:number|null;task_ids:number[];progress:string}
export interface GoalTask {project_id:number|null;id:number;title:string;status:string}
export interface Model {id:number;name:string}
export interface Draft {mode:string;effects:string[];version:string;status:string;title:string;completion_criterion:string;kind:string;target_value:string;period:string;period_type:string;model_name:string;proposed_tasks:{title:string;planned_date:string;due_at:string}[];task_changes:{task_id:number;status?:string;planned_date?:string;due_at?:string}[]}
export interface GoalsData {goal_defaults?:{kind:string;remind:boolean};ideas:{id:number;text:string}[];removed_goals:number[];work_version:string;projects:{title:string;id:number;parent_project_id:number|null}[];revision:string;audit_events:GoalAuditEvent[];periods:{current_day:string;current_week:string;current_month:string;week_start:string};goals:Goal[];tasks:GoalTask[];models:Model[];draft:Draft|null}
export const loadGoals=()=>request<GoalsData>(basePath,'goals')
export const goalAction=<T=Record<string,unknown>>(action:string,data:Record<string,unknown>,csrf:string)=>request<T>(basePath,action,{...data,csrf_token:csrf})
export interface SummaryData {version:string;
 statistics:{planned:number;inside:number;outside:number;late:number;added:number;cancelled:number;postponed:number;incomplete:boolean;goals:string[];changes:Record<string,{title:string;start:string;end:string}>}
 versions:string[]
 workload:import('./tasks').Workload;effort_minutes:number|null;audit_events:GoalAuditEvent[];date:string;content:string;generation_time:string;state:{status?:string;source?:string;model_name?:string};before_generation:boolean;models:Model[]}
export const loadSummary=(date='')=>request<SummaryData>(basePath,'summary'+(date?'?date='+encodeURIComponent(date):''))

export const emptyWork=()=>({tasks:[] as number[],projects:[] as number[],moves:[] as string[],new_tasks:[] as ReturnType<typeof import('./task-edit').editFields>[],new_projects:[] as string[],title:''})
export type Work=ReturnType<typeof emptyWork>
export const workCount=(w:Work)=>w.tasks.length+w.projects.length+w.new_tasks.length+w.new_projects.length
