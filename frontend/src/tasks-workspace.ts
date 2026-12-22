export interface IdeaRecord {id:number;text:string;revision:string;created_at:string;deleted_at:string;state:string;tasks:number[];projects:number[]}
export interface Idea {id:number;text:string}
export interface ScheduleTemplate {title:string;description:string;tag_ids:number[];project_id:number|null;estimate_minutes:number|null;weight:number;value_basis:string;priority_override:string;plan_lead:number}
type HistoryValue={minutes:number|null;status:string;progress?:string}
export type Delta={before:HistoryValue;after:HistoryValue}
export interface Correction {id:number;event_id:string;day:string;reason:string;goals:(Delta&{id:number;title:string;period:string})[];plan:Delta|null}
export interface Rule {
 history:{rows:{id:number;day:string;title:string;created:string;status:string;detached:boolean;deleted:boolean}[];forecast:{planned_date:string;due_at:string;generation:string}[];failures:Record<string,string>}
 held:string[];resume_day:string;terminated:boolean;resume_error:string
 actions:{action:string;at:string;day:string}[]
 project_block:string;template:ScheduleTemplate|null;backlog:number;limit_backlog:boolean;month_days:number[];start_date:string;end_date:string;annual:string;origin:string;rule_version:string;weekdays:number[];due_time:string;skipped:Record<string,string>;id:number;title:string;frequency:string;day_of_month:string;lead_days:string;first_due_date:string;interval_days:string;next_due_date:string;paused:boolean}
export interface SavedFilter {id:number;name:string;query:Record<string,string>}
export interface RemovedProject {converted_to_task?:number;id:number;deleted_at:string;grouped:boolean;title:string;parent_project_id:number|null}
export interface Workspace {
 settings:import('./preferences').Preferences;advisors:import('./preferences').Advisor[]
 corrections:Correction[]
 work_version:string;removed_rules:{id:number;title:string;deleted_at:string;rule_version:string}[]
 removed_goals:{id:number;title:string;deleted_at:string}[]
 day_targets:number[];plan_ids:number[];removed_ids:number[];rocks:number[];rock_limit:number;over_limit:boolean
 removed_projects:RemovedProject[];idea_records:IdeaRecord[];server_time:string;task_filters:SavedFilter[];default_filter:number|null;tags:import('./tasks').Tag[];goal_names:Record<number,string>;date:string;ideas:Idea[];tasks:import('./tasks').Task[];deleted:(import('./tasks').Task&{deleted_at:string;grouped:boolean})[];project_version:string;projects:(import('./tasks').Project&{converted_task?:number;prior_completion?:string;goal_ids:number[];references:number[];started_at:string;completed_at:string;blockers:[number[],number[]];purpose:string;expected_outcome:string;source_idea_id:number|null;description:string;planned_start:string;planned_end:string;parent_project_id:number|null})[];rules:Rule[];due_ids:number[];overdue_ids:number[];conflict_ids:number[];urgency_threshold_hours:number;quadrants:Record<string,string>}
