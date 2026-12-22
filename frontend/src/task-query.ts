import {period} from './period'
import {taskSource,type Task} from './tasks'
import type {Workspace} from './tasks-workspace'

export const keys=['filter','q','project','relation','status','tag','goal','range','start','end','planned','important','urgent','source','sort']
export function matches(t:Task,f:Record<string,string>,week:ReturnType<typeof period>){
 const q=f.q.trim().toLowerCase()
 if(q&&![t.title,t.description].some(v=>v?.toLowerCase().includes(q)))return false
 if(f.status&&f.status!==t.status)return false
 if(f.tag&&!t.tag_ids.includes(Number(f.tag)))return false
 if(f.goal&&!t.goal_ids.includes(Number(f.goal)))return false
 if(f.planned&&t.planned_date!==f.planned)return false
 if(f.source&&taskSource(t)!==f.source)return false
 if(f.project){
  const owner=t.project_id===Number(f.project)
  const linked=t.linked_projects.includes(Number(f.project))
  if(!(f.relation==='owner'?owner:f.relation==='linked'?linked:owner||linked))return false
 }
 const due=t.due_at?.slice(0,10)
 const {start,end}=f.range?week:f
 if((start||end)&&(!due||start&&due<start||end&&due>end))return false
 const quadrant=String(t.priority.quadrant)
 if(f.important&&(f.important==='yes')!==quadrant.startsWith('important_'))return false
 return !f.urgent||(f.urgent==='yes')===['important_urgent','not_important_urgent'].includes(quadrant)
}

export function includes(t:Task,key:string,data:Workspace){
 const active=!['done','cancelled'].includes(t.status)
 switch(key){
  case 'unfinished': return active
  case 'all': return true
  case 'overdue': return active&&t.overdue
  case 'due': return !!t.due_at&&active
  case 'today': return t.due_at?.slice(0,10)===data.date&&active
  case 'unplanned': return !t.planned_date&&active
  case 'conflicts': return active&&t.schedule_conflict
  default: return t.status===key
 }
}

export function compare(a:Task,b:Task,sort:string){
 if(sort==='name')return a.title.localeCompare(b.title,'zh')||a.id-b.id
 if(sort==='newest')return b.id-a.id
 return Number(a.status==='done')-Number(b.status==='done')||
 (a.due_at||'9999-12-31T23:59').localeCompare(b.due_at||'9999-12-31T23:59')||a.id-b.id
}
