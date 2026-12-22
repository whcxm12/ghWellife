export interface Tag {revision:number;id:number;name:string;color:string;order:number;active:boolean}
export interface Task {
 tag_ids:number[];goal_ids:number[];linked_projects:number[];created_at:string;completed_at:string;weight:number;entry:string;
 source_idea_id?:number;maintenance_rule_id?:number;can_undo:boolean;can_add?:boolean;id:number;title:string;description:string;status:string;project_id:number|null;planned_date:string;due_at:string;version:string;
 value_basis:string;next_action:string;immediate_response:boolean;priority_override:string;priority:Record<string,unknown>;
 overdue:boolean;schedule_conflict:boolean;maintenance?:{title:string;frequency:string;interval_days:number};
}
export interface Project {progress?:{count:number;done:number;weight:number;done_weight:number;percent:number|null};task_links?:{task_id:number;counted:boolean;weight:number|null}[];id:number;title:string;status:string;completed_count:number;task_count:number}
export interface TaskData {tags:Tag[];summary:{completed_count:number;task_count:number;big_rock_count:number;progress:number;progress_percent:number};plan_date:string;settings:{daily_plan_limit:number;big_rock_limit:number;generation_time:string};date:string;tasks:Task[];projects:Project[];plan:null|{task_ids:number[];big_rock_task_ids:number[];required_task_ids:number[];candidate_task_ids:number[];manually_removed_task_ids:number[];limit:number;over_limit:boolean}}
export const statusLabel:Record<string,string>={todo:'待办',in_progress:'进行中',done:'已完成'}
