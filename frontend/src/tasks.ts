export interface Tag {revision:number;id:number;name:string;color:string;order:number;active:boolean}
export interface Task {original_rule_title?:string;original_rule_id?:number;maintenance_due_date?:string;converted_project?:number;prior_completion?:string;
 estimate_minutes:number|null;total_minutes:number|null;today_minutes:number|null;effort:{day:string;minutes:number;note:string}[];
 completion_note:string;resume_date:string;postponements:{old_plan:string;old_due:string;planned_date:string;due_at:string}[];
 day_target?:boolean;in_plan?:boolean;removed_today?:boolean;today?:string
 tag_ids:number[];goal_ids:number[];linked_projects:number[];created_at:string;completed_at:string;weight:number;entry:string;
 context_project_id?:number;source_idea_id?:number;maintenance_rule_id?:number;can_undo:boolean;can_add?:boolean;id:number;title:string;description:string;status:string;project_id:number|null;planned_date:string;due_at:string;version:string;
 value_basis:string;next_action:string;immediate_response:boolean;priority_override:string;priority:Record<string,unknown>;
 overdue:boolean;schedule_conflict:boolean;maintenance?:{title:string;frequency:string;interval_days:number};
}
export interface Project {progress?:{count:number;done:number;weight:number;done_weight:number;percent:number|null};task_links?:{task_id:number;counted:boolean;weight:number|null}[];id:number;title:string;status:string;completed_count:number;task_count:number}
export type Totals={count:number;actual:number|null;estimate:number|null;remaining:number|null;unknown:number}
export type Workload=Totals&{incomplete:boolean;capacity:number|null;over:boolean;tags:(Totals&{name:string})[]}
export interface TaskData {task_defaults?:import('./preferences').TaskDefaults;advisors:import('./preferences').Advisor[];workload:Workload;yesterday_ids:number[];goal_names:Record<number,string>;tags:Tag[];summary:{completed_count:number;task_count:number;big_rock_count:number;progress:number;progress_percent:number};plan_date:string;settings:{capacity:number|null;daily_plan_limit:number;big_rock_limit:number;generation_time:string};date:string;tasks:Task[];projects:Project[];plan:null|{capacity?:number;over_time?:boolean;held_ids?:number[];task_ids:number[];big_rock_task_ids:number[];required_task_ids:number[];candidate_task_ids:number[];manually_removed_task_ids:number[];limit:number;over_limit:boolean}}
export const statusLabel:Record<string,string>={todo:'待办',in_progress:'进行中',waiting:'等待中',paused:'已暂停',done:'已完成',cancelled:'已取消'}

export function taskSource(t:Task){
 return t.entry||(t.maintenance_rule_id?'maintenance':t.source_idea_id?'idea':'unknown')
}
export const sources:Record<string,string>={project:'项目',goal:'目标',conversion:'项目转换',tasks:'任务列表',today:'今日计划',maintenance:'维护规则',idea:'想法',unknown:'未记录'}
export function sourceLabel(t:Task,projects:Project[]){
 return t.entry==='project'?'项目 · '+(projects.find(p=>p.id===t.context_project_id)?.title||'原项目'):sources[taskSource(t)]
}

export function duration(value:number|null,empty='未登记'){
 if(value==null)return empty
 const h=Math.floor(value/60),m=value%60
 return (h?h+' 小时':'')+(h&&m?' ':'')+(m?m+' 分钟':'')
}
