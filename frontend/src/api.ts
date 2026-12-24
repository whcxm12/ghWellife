export interface NavigationItem {key:string;label:string;path:string;children?:NavigationItem[];frontend?:boolean}
export interface Session {authenticated:boolean;csrf_token:string;base_path:string;navigation:NavigationItem[]}
let sessionGeneration = 0
// Only the newest read of each resource may deny access to the active workspace.
const latestRead = new Map<string, symbol>()
export const SESSION_EXPIRED_EVENT = 'mywellife-session-expired'
export const ACCESS_DENIED_EVENT = 'mywellife-access-denied'
export class RequestError extends Error {
 constructor(readonly status:number, message:string, readonly csrfFailure=false) { super(message) }
 get accessDenied(){return this.status===401 || (this.status===403 && !this.csrfFailure)}
}
async function transport(base:string,path:string,options:RequestInit={},binary=false):Promise<any> {
 const generation=sessionGeneration, origin=window.location.pathname
 const resource=path.split('?',1)[0]
 const read=options.method==='GET' ? Symbol() : undefined
 if(read)latestRead.set(resource,read)
 const response=await fetch(base+'api/'+path,{credentials:'same-origin',...options})
 if(response.ok && binary)return response.blob()
 const result=await response.json().catch(() => null)
 if(response.ok && result === null) throw new RequestError(503, '工作台暂不可用，请重试。')
 if(response.ok && (path==='login'||path==='logout')) sessionGeneration+=1
 if(response.status===409&&result?.error==='backfill_required'&&options.method==='POST'&&typeof options.body==='string'){
  const payload=JSON.parse(options.body)
  if(payload.backfill_version||generation!==sessionGeneration||origin!==window.location.pathname)
   throw new RequestError(409,'历史记录已变化，请重新核对。')
  if(!window.confirm('补录将影响 '+result.day+' 的记录。已结算周期 · '+(result.titles.join('、')||'无')+'。仅登记实际情况，历史快照需另行更正。确认补录？'))
   throw new RequestError(400,'已取消，本次未保存。')
  return transport(base,path,{...options,body:JSON.stringify({...payload,backfill_version:result.version})})
 }
 if(response.status===409&&result?.error==='day_confirmation'&&options.method==='POST'&&typeof options.body==='string'){
  const payload=JSON.parse(options.body)
  if(payload.day_decisions||generation!==sessionGeneration||origin!==window.location.pathname)
   throw new RequestError(409,'今日安排发生变化，请重新核对。')
  const decisions:Record<string,string>={}
  for(const row of result.items){
   const name='「'+row.title+'」'
   if(row.removed&&!window.confirm(name+'今天已移出。加入并设为日目标？取消可另选仅设目标。')){
    if(!window.confirm(name+'仅设目标，保留今日已移出？'))throw new RequestError(400,'已取消，未保存。')
    decisions[row.key]='only'
    continue
   }
   if(row.blocked&&!window.confirm(name+'恢复为待办并加入今日计划？'))throw new RequestError(400,'已取消，未恢复任务。')
   if(row.future&&!window.confirm(name+'计划日在未来，改为今天？取消可另选提前执行。')){
    if(!window.confirm(name+'提前执行，保留原日期？'))throw new RequestError(400,'已取消，未保存。')
    decisions[row.key]='keep'
   }else decisions[row.key]='join'
  }
  return transport(base,path,{...options,body:JSON.stringify({...payload,day_decisions:decisions})})
 }
 if(response.status===409&&result?.error==='reopen_required'&&options.method==='POST'&&typeof options.body==='string'){
  const payload=JSON.parse(options.body)
  if(payload.reopen_version||generation!==sessionGeneration||origin!==window.location.pathname)
   throw new RequestError(409,'项目影响范围已变化，请重新核对。')
  if(!window.confirm('此次操作将一并重开以下项目，确认继续？\n'+result.titles.join('\n')))
   throw new RequestError(409,'已取消，本次未保存。')
  return transport(base,path,{...options,body:JSON.stringify({...payload,reopen_version:result.version})})
 }
 if(!response.ok) {
  if(response.status===401 && path!=='login' && generation===sessionGeneration) window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
  // Task and legacy form endpoints use different CSRF error bodies.
  const csrfFailure=response.status===403 && options.method==='POST' &&
    (result?.error==='csrf' || result?.error==='安全令牌已失效，请刷新页面后重试。')
  const active=generation===sessionGeneration && origin===window.location.pathname
  if(response.status===403 && !csrfFailure && active && (!read || latestRead.get(resource)===read)){
   window.dispatchEvent(new Event(ACCESS_DENIED_EVENT))
  }
  const messages:Record<string,string>={undo_conflict:'此编辑之后已有改动，无法退回。请刷新任务和日志，后续改动已保留。',stale_confirmation:'已跨过北京时间日期，请刷新后重新提交完成并确认新的下次到期日。',stale_version:'任务已变更，请保留输入，刷新后重新编辑。',not_found:'任务已删除或不存在，请刷新列表。',invalid_fields:'保存失败：请检查任务名称（1–500字）、说明（最多10000字）、项目和日期。',csrf:'安全校验失效，请刷新页面后重试。',unauthenticated:'登录已失效，请重新登录。',request_size:'内容过长，请缩短后重试。'}
  throw new RequestError(response.status, messages[result?.error] || result?.error || '请求失败，请稍后重试。',csrfFailure)
 }
 return result
}
/** Send a same-origin JSON request, with form data only on writes. */
export async function request<T>(base:string,path:string,data?:Record<string,unknown>):Promise<T> {
 return transport(base,path,{headers:data?{'Content-Type':'application/json'}:{},method:data?'POST':'GET',body:data?JSON.stringify(data):undefined})
}
export function readReview<T>(base:string,options:Record<string,unknown>):Promise<T>{
 return transport(base,'stock/review',{method:'GET',cache:'no-store',headers:{'X-Review-Options':JSON.stringify(options)}})
}
export function readStock<T>(base:string,cutoff:string,view:string):Promise<T>{
 const path='stock'+(cutoff?'?cutoff='+encodeURIComponent(cutoff):'')
 return transport(base,path,{method:'GET',headers:{'X-Stock-View':view}})
}
/** Upload a workbook for preview without changing the ledger. */
export async function uploadWorkbook<T>(base:string,path:string,file:File,csrf:string):Promise<T> {
 if(file.size>4*1024*1024)throw new Error('工作簿不得超过4MB。')
 return transport(base,path,{method:'POST',headers:{'Content-Type':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','X-CSRF-Token':csrf},body:file})
}
/** Download a workbook only after a successful response. */
export async function downloadWorkbook(base:string,path:string,data?:Record<string,unknown>):Promise<void> {
 const blob=await transport(base,path,{method:data?'POST':'GET',headers:data?{'Content-Type':'application/json'}:{},body:data?JSON.stringify(data):undefined},true)
 const url=URL.createObjectURL(blob),a=document.createElement('a')
 a.href=url;a.download='MyWellife-股票工作簿.xlsx';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)
}
