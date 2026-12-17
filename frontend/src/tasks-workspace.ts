export interface Idea {id:number;text:string}
export interface Rule {id:number;title:string;frequency:string;day_of_month:string;lead_days:string;first_due_date:string;interval_days:string;next_due_date:string;paused:boolean}
export interface Workspace {date:string;ideas:Idea[];tasks:import('./tasks').Task[];deleted:import('./tasks').Task[];projects:(import('./tasks').Project&{purpose:string;expected_outcome:string;source_idea_id:number})[];rules:Rule[];due_ids:number[];overdue_ids:number[];conflict_ids:number[];urgency_threshold_hours:number;quadrants:Record<string,string>}
