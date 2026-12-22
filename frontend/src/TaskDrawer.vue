<script setup lang="ts">
// 任务编辑和退回共用父工作区的实际读取结果。
import {useReceipt} from './use-receipt'
import DurationFields from './DurationFields.vue'
import TaskChangeDetails from './TaskChangeDetails.vue'
import {equal,fieldText,compare,editFields,fields,fieldLabels,operations,type Field} from './task-edit'
import UndoButton from './UndoButton.vue'
import {ref,watch,nextTick,computed} from 'vue'
import {onUnmounted} from "vue"
import {useRoute,useRouter} from 'vue-router'
import {request,RequestError} from './api'
import {basePath} from './main'
import {type Task,type Project,duration,sourceLabel,statusLabel} from './tasks'
const route=useRoute()
const props=defineProps<{defaults?:import('./preferences').TaskDefaults;tags:import('./tasks').Tag[];create?:string;allowComplete?:boolean;goals:Record<number,string>;context?:number;idea?:{id:number;text:string};date?:string;task:Task|null;projects:Project[];csrf:string;loading:boolean;loadError:string}>()
const emit=defineEmits<{complete:[];draft:[row:ReturnType<typeof editFields>];close:[];saved:[message:string];refresh:[];denied:[message:string]}>()
const editing=ref(false),busy=ref(false),error=ref(''),saved=ref('')
const stale=computed(()=>props.loading||!!props.loadError)
const titleInput=ref<{focus:()=>void}>(),editButton=ref<{$el:HTMLButtonElement}>()
type AuditEvent={id:string;at:string;operation:string;actor:string;platform:string;changed_fields:string[];undo_of:string|null}
const events=ref<AuditEvent[]>([]),auditBusy=ref(false),auditError=ref('')
const labels:Record<string,string>={...fieldLabels,status:'执行状态',completed_at:'完成时间',next_action:'下一步',priority_override:'手动象限'}
const platformLabels:Record<string,string>={web:'网页端',feishu:'飞书聊天',system:'系统自动处理'}
function failure(e:unknown){
 if(e instanceof RequestError&&e.accessDenied)emit('denied',e.message)
 return (e as Error).message
}

// 只接收当前详情的最新日志，避免较早的请求覆盖退回结果。
let auditVersion=0
const pendingUndo=ref('')
async function loadAudit(){
 if(!props.task||stale.value)return
 const version=++auditVersion
 auditBusy.value=true;auditError.value=''
 try{
  const result=await request<{events:AuditEvent[]}>(basePath,'tasks/audit?task_id='+props.task.id)
  if(version!==auditVersion)return
  events.value=result.events
  if(pendingUndo.value){
   const confirmed=events.value.some(item=>item.undo_of===pendingUndo.value)
   pendingUndo.value=''
   if(confirmed){
    saved.value='已核实退回'
    emit('saved',saved.value)
   }else error.value='未查到本次退回记录，请核对任务与日志。'
  }
 }catch(e){
  if(version===auditVersion){events.value=[];auditError.value=failure(e)}
 }finally{if(version===auditVersion)auditBusy.value=false}
}
watch([()=>props.task,stale],()=>{
 auditVersion++;events.value=[];auditError.value='';auditBusy.value=false
 if(props.task&&!stale.value)void loadAudit()
},{immediate:true})
const discard=ref(false),stay=ref(false),closing=ref(false)
const {send,verifying:checking}=useReceipt()
const target=ref(false),join=ref(false),dayChoice=ref('join')
function resetDay(){target.value=false;join.value=false;dayChoice.value='join'}
function decision(){
 if(!target.value&&!join.value)return {}
 return {day_operation:target.value?'target':'join',day_choice:dayChoice.value}
}
function blank(project_id:number|null=null){
 return {goal_ids:[] as number[],estimate_minutes:props.defaults?.estimate??null as number|null,tag_ids:[] as number[],title:props.idea?.text.slice(0,500)||'',description:(props.idea?.text.length||0)>500?props.idea!.text:'',project_id,planned_date:props.create==='today'?props.date||'':'',due_at:props.date&&props.defaults?.due?props.date+'T'+props.defaults.due:'',
  weight:props.defaults?.weight??1,value_basis:'',immediate_response:false,next_action:''}
}
const counted=ref(false),linkWeight=ref('')
const linked=computed(()=>props.create==='project'&&form.value.project_id!==props.context)
function contextFields(){
 if(props.create==='idea')return {source_idea_id:props.idea?.id}
 if(props.create!=='project')return {}
 return {context_project_id:props.context,counted:linked.value&&counted.value,
  link_weight:linked.value&&counted.value?String(linkWeight.value):''}
}
const form=ref(blank()),initial=ref('')
function begin(project:number|null=null){
 resetDay()
 counted.value=false;linkWeight.value=''
 form.value=blank(project);initial.value=JSON.stringify(form.value)
 editing.value=true;error.value='';discard.value=false
 nextTick(()=>titleInput.value?.focus())
}
watch(()=>props.create,value=>{
 if(value){saved.value='';resetReview();begin(props.context)}
 else editing.value=false
})
const dirty=computed(()=>editing.value&&(JSON.stringify(form.value)!==initial.value||linked.value&&counted.value))
const removeGuard=useRouter().beforeEach(()=>{
 if(!editing.value)return
 if(busy.value||checking.value||verifying.value)return false
 if(dirty.value&&!window.confirm('放弃未保存的修改？'))return false
 cancel()
 if(props.create)emit('close')
})
onUnmounted(removeGuard)
let reloadAfter=false
function leave(close=false,reload=false){
 reloadAfter=reload
 if(busy.value||checking.value)return
 closing.value=close
 if(dirty.value){discard.value=true;return}
 exitEditor()
}
function exitEditor(){
 discard.value=false
 cancel()
 if(reloadAfter)emit('refresh')
 if(closing.value||props.create)emit('close')
}
async function createNew(more:boolean){
 if(busy.value||stale.value)return
 if(props.create==='draft'){
  emit('draft',{...form.value})
  if(more)begin(form.value.project_id)
  else{editing.value=false;emit('close')}
  return
 }
 if(!checking.value)stay.value=more
 busy.value=true;error.value='';saved.value=''
 try{
  await send({...form.value,...contextFields(),...decision(),action:'task-create',entry:props.create,csrf_token:props.csrf})
  if(stay.value){begin(form.value.project_id);saved.value='上一项已保存'}
  else{editing.value=false;emit('close')}
  emit('saved','已保存')
 }catch(e){error.value=failure(e)}
 finally{busy.value=false}
}
function submit(more=false){
 if(!form.value.title.trim()){error.value='请填写任务名称';titleInput.value?.focus();return}
 if(String(form.value.weight)==='')form.value.weight=1
 if(!(form.value.weight>0)){error.value='权重须大于零';return}
 if(props.create)void createNew(more)
 else void write()
}
watch(stale,val=>{if(!val&&props.create&&editing.value)nextTick(()=>titleInput.value?.focus())})
const original=ref<Task|null>(null),latest=ref<Task|null>(null)
const verifying=ref(false),choices=ref<Partial<Record<Field,string>>>({})
const differences=computed(()=>original.value&&latest.value?compare(original.value,latest.value,form.value):[])
const unresolved=computed(()=>differences.value.some(row=>row.overlap&&!choices.value[row.key]))
function resetReview(){
 latest.value=null;verifying.value=false;choices.value={}
}
watch(()=>props.task?.id,()=>{pendingUndo.value='';editing.value=false;error.value='';saved.value='';resetReview()})
function resolve(){
 if(!latest.value||unresolved.value)return
 const next=editFields(latest.value)
 for(const row of differences.value){
  if(!equal(row.before,row.draft)&&choices.value[row.key]!=='latest')Object.assign(next,{[row.key]:row.draft})
 }
 form.value=next
 initial.value=JSON.stringify(editFields(latest.value))
 original.value=latest.value
 resetReview();error.value=''
 nextTick(()=>titleInput.value?.focus())
}
async function verify(){
 const base=original.value
 if(!base||!editing.value)return
 verifying.value=true;busy.value=true
 try{
  const {task}=await request<{task:Task}>(basePath,'tasks/current?task_id='+base.id)
  if(props.task?.id!==base.id)return
  verifying.value=false
  const current=editFields(task)
  if(fields.every(key=>equal(current[key],key==='title'?form.value.title.trim():form.value[key]))){
   editing.value=false;error.value='';saved.value='已核实，当前内容与输入一致'
   emit('saved',saved.value)
  }else if(task.version===base.version){
   error.value='已核实，服务端仍为编辑前的版本。输入已保留，可重新保存。'
  }else{
   latest.value=task
   error.value='内容已更新，请核对差异后重新编辑。'
  }
 }catch(e){
  if(props.task?.id===base.id)error.value='暂无法核实保存结果，已保留输入。'+failure(e)
 }finally{busy.value=false}
}
function edit(){
 resetDay()
 const task=props.task
 if(!task||busy.value||stale.value)return
 resetReview();original.value=task;form.value=editFields(task);initial.value=JSON.stringify(form.value)
 editing.value=true;error.value='';saved.value=''
 nextTick(()=>titleInput.value?.focus())
}
function cancel(){
 resetReview();editing.value=false;error.value=''
 nextTick(()=>editButton.value?.$el.focus())
}
async function write(event?:AuditEvent){
 const task=props.task
 if(!task||busy.value||stale.value||latest.value||verifying.value)return
 busy.value=true;error.value='';saved.value=''
 try{
  if(event)await request(basePath,'tasks/undo',{event_id:event.id,csrf_token:props.csrf})
  else await request(basePath,'tasks/edit',{id:task.id,version:original.value?.version,...form.value,...decision(),csrf_token:props.csrf})
  const message=event?'已退回':'已保存'
  if(props.task?.id===task.id){editing.value=false;saved.value=message}
  emit('saved',message)
 }catch(e){
  if(props.task?.id!==task.id)return
  const uncertain=!(e instanceof RequestError)||e.status>=500
  if(!event&&(uncertain||e.status===409))await verify()
  else if(event&&uncertain){
   pendingUndo.value=event.id
   await loadAudit()
  }else error.value=event&&e instanceof RequestError&&e.status===409?'后续记录已变化，无法直接撤回。':failure(e)
 }finally{busy.value=false}
}
</script>
<template>
 <a-drawer :visible="!!task||!!create" width="min(760px, 100vw)" @open="create&&titleInput?.focus()" :footer="false" :mask-closable="!editing&&!busy" :esc-to-close="!busy&&!discard&&!checking" :closable="!busy&&!checking" @cancel="leave(true)" :title="create?'新建任务':editing?'编辑任务':'任务详情'">
 <template v-if="task||create">
  <div v-if="stale" class="task-details">
   <h2>任务待刷新</h2>
   <p v-if="loading" role="status">{{saved ? saved+'，' : ''}}正在读取任务…</p>
   <a-alert v-else type="warning" role="alert">
    {{saved ? saved+'，' : ''}}任务列表和详情刷新失败。{{loadError}}
    <a-button @click="emit('refresh')">重试读取</a-button>
   </a-alert>
  </div>
  <template v-else>
  <a-alert v-if="saved" type="success" role="status">{{saved}}，列表已更新。</a-alert>
  <a-alert v-if="error" type="error" role="alert">{{error}}</a-alert>
  <a-button v-if="verifying" :loading="busy" @click="verify">重新核实结果</a-button>
  <section v-if="latest&&task" class="task-difference">
   <h3>核对任务 #{{task.id}} 的改动</h3>
   <p v-if="!differences.some(d=>!equal(d.before,d.after))">状态、关联规则或其他信息发生变化，当前状态为{{statusLabel[latest.status]}}。</p>
   <article v-for="row in differences" :key="row.key">
    <strong>{{fieldLabels[row.key]}}</strong>
    <div>原值 · {{fieldText(row.before)}}</div>
    <div>最新值 · {{fieldText(row.after)}}</div>
    <div>我的输入 · {{fieldText(row.draft)}}</div>
    <label v-if="row.overlap">双方均已更改
     <select v-model="choices[row.key]">
      <option :value="undefined" disabled>请选择</option>
      <option value="latest">采用最新值</option><option value="mine">采用我的输入</option>
     </select>
    </label>
   </article>
   <a-button :disabled="unresolved" @click="resolve">保留我的改动，载入最新版本</a-button>
   <a-button @click="leave(false,true)">放弃输入并刷新</a-button>
  </section>
  <form v-if="editing" class="task-edit" @submit.prevent="submit()">
   <fieldset class="task-edit" :disabled="!!latest||verifying||busy||checking">
   <label for="edit-title">任务名称</label><a-input ref="titleInput" v-model="form.title" :input-attrs="{id:'edit-title',required:true}" :disabled="busy"/>
   <div v-if="tags.length" class="tag-checks" role="group" aria-label="任务标签">
    <label v-for="tag in tags.filter(g=>g.active||form.tag_ids.includes(g.id))" :key="tag.id">
     <input type="checkbox" v-model="form.tag_ids" :value="tag.id" :disabled="!tag.active">
     <span :style="{borderColor:tag.color}">{{tag.name}}{{tag.active?'':'（已停用）'}}</span>
    </label>
   </div>
   <label for="edit-description">任务说明</label><textarea id="edit-description" v-model="form.description" :disabled="busy" rows="5"></textarea><small class="muted">可选，最多 10000 字，保留换行。</small>
   <p v-if="create==='idea'" class="plain-text">来源想法 · {{idea?.text}}</p>
   <p v-if="create==='project'">来源项目 · {{projects.find(p=>p.id===context)?.title}}。直属任务计入进度，另选归属将建立关联。</p>
   <template v-if="linked">
    <label><input type="checkbox" v-model="counted">计入来源项目进度</label>
    <label v-if="counted">来源项目关联权重<input type="number" step="any" v-model="linkWeight" placeholder="沿用任务权重"></label>
   </template>
   <p v-if="create==='draft'">此任务将随当前目标一起提交，取消组合不会保留草稿。</p>
   <label for="edit-project">所属项目</label><select id="edit-project" v-model="form.project_id" :disabled="busy"><option :value="null">未关联项目</option><option v-for="project in projects" :value="project.id" :key="project.id">{{project.title}}{{project.status==='completed'?'（已完成）':''}}</option></select>
   <label for="edit-planned">计划执行日</label><input id="edit-planned" type="date" v-model="form.planned_date" :disabled="busy"/>
   <fieldset v-if="create!=='draft'&&task?.status!=='done'" class="goal-links">
    <legend>今日安排</legend>
    <label v-if="!task?.day_target"><input type="checkbox" v-model="target" @change="dayChoice='join'">设为日目标</label>
    <label v-if="!task?.in_plan"><input type="checkbox" v-model="join" @change="dayChoice='join'">加入今日计划</label>
    <template v-if="target||join">
     <p v-if="task?.removed_today">今日已移出</p>
     <p v-if="task&&['waiting','paused','cancelled'].includes(task.status)">加入时恢复为待办，保存即确认。</p>
     <label>加入方式<select v-model="dayChoice"><option value="join">{{target?'加入并设为日目标':'加入今日计划'}}，未来计划日改为今天</option><option value="keep">提前执行，保留原日期</option><option v-if="target&&!join&&task?.removed_today" value="only">仅设目标</option></select></label>
    </template>
   </fieldset>
   <label for="edit-due">到期时间（北京时间）</label><input id="edit-due" type="datetime-local" v-model="form.due_at" :disabled="busy"/>
   <p v-if="form.planned_date&&form.due_at&&form.planned_date>form.due_at.slice(0,10)" role="alert">计划执行日晚于到期日，请核对安排</p>
   <fieldset v-if="Object.keys(goals).length" class="goal-links"><legend>任务关联目标</legend>
    <label v-for="(title,id) in goals" :key="id"><input type="checkbox" v-model="form.goal_ids" :value="Number(id)">{{title}}</label>
   </fieldset>
   <DurationFields v-model="form.estimate_minutes" label="预计用时"/>
   <label for="edit-weight">权重</label><input id="edit-weight" v-model.number="form.weight" type="number" step="any" placeholder="默认 1"/>
   <label for="edit-value">价值依据</label><textarea id="edit-value" v-model="form.value_basis"/>
   <label><input v-model="form.immediate_response" type="checkbox"/> 即时响应</label>
   <label for="edit-next">下一步</label><textarea id="edit-next" v-model="form.next_action"/>
   <div class="drawer-actions">
    <a-button html-type="submit" type="primary" :disabled="!!latest||verifying" :loading="busy">{{create==='draft'?'加入目标草稿':'保存任务'}}</a-button>
    <a-button v-if="create" :disabled="busy" @click="submit(true)">{{create==='draft'?'加入草稿并继续':'保存并继续新建'}}</a-button>
    <a-button :disabled="busy" @click="leave()">取消编辑</a-button>
   </div>
   </fieldset>
   <a-button v-if="checking" :loading="busy" @click="submit(stay)">核实保存结果</a-button>
   <a-button v-if="error.includes('不存在')" :disabled="busy" @click="leave(false,true)">放弃输入并刷新</a-button>
  </form>
  <div v-else-if="task" class="task-details"><div class="drawer-actions"><a-button v-if="allowComplete&&task.status!=='done'" @click="emit('complete')">完成本项</a-button><a-button ref="editButton" id="edit-task-button" :disabled="!!pendingUndo" type="primary" @click="edit">编辑任务</a-button><router-link :to="{path:'/tasks/'+task.id+'/',query:route.path==='/tasks/'?{...route.query,from:'tasks'}:{}}" custom v-slot="{href,navigate}"><a-button :href="href" @click="navigate($event);emit('close')">更多任务操作</a-button></router-link></div><h2>{{task.title}}</h2><dl><dt>任务标签</dt><dd>{{tags.filter(g=>task?.tag_ids.includes(g.id)).map(g=>g.name).join('、')||'无标签'}}</dd><dt>权重与来源</dt><dd>{{task.weight}} · {{sourceLabel(task,projects)}}</dd><dt>关联目标</dt><dd>{{task.goal_ids.map(id=>goals[id]).join('、')||'未关联'}}</dd><dt>用时</dt><dd>预计 {{duration(task.estimate_minutes,'未估算')}} · 累计 {{duration(task.total_minutes)}}</dd><dt>任务说明</dt><dd class="plain-text">{{task.description||'暂无说明'}}</dd><dt>执行状态</dt><dd>{{statusLabel[task.status]||task.status}}</dd><dt>所属项目</dt><dd>{{projects.find(p=>p.id===task?.project_id)?.title||'未关联项目'}}</dd><dt>计划执行日</dt><dd>{{task.planned_date||'未安排'}}</dd><dt>到期时间（北京时间）</dt><dd>{{task.due_at?.replace('T',' ')||'未设置'}}</dd><dt>价值依据</dt><dd class="plain-text">{{task.value_basis||'未填写'}}</dd><dt>即时响应</dt><dd>{{task.immediate_response?'需要':'不需要'}}</dd><dt>下一步</dt><dd class="plain-text">{{task.next_action||'未填写'}}</dd><template v-if="task.maintenance"><dt>维护规则</dt><dd>{{task.maintenance.title}}<span v-if="task.maintenance.frequency==='completion_based'"> · 完成后 {{task.maintenance.interval_days}} 天</span></dd></template></dl><p class="muted">通过更多任务操作调整执行状态、价值依据、即时响应、下一步和象限。</p></div>
  <section v-if="!editing&&task" aria-label="操作日志">
   <h3>操作日志</h3><p class="muted">可展开核对编辑前后值。退回会检查后续修改，成功后保留新日志。</p>
   <a-alert v-if="auditError" type="error" role="alert">{{auditError}}</a-alert>
   <p v-if="pendingUndo" role="status">退回结果待核实，请刷新日志。</p>
   <a-button :loading="auditBusy" :disabled="busy" @click="loadAudit">刷新日志</a-button>
   <p v-if="!auditBusy&&!auditError&&!events.length">暂无编辑日志。</p>
   <ol class="audit-events"><li v-for="event in [...events].reverse()" :key="event.id">
    <p>{{new Date(event.at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}}（北京时间） · {{operations[event.operation]||'更新任务'}} · {{platformLabels[event.platform]||event.platform}} · {{event.actor==='owner'?'本人':event.actor}}</p>
    <p>任务 #{{task.id}} · {{event.changed_fields.map(field=>labels[field]||'其他信息').join('、')}}</p>
    <TaskChangeDetails v-if="event.operation==='edit'||event.operation==='undo'" :task-id="task.id" :event-id="event.id" @denied="emit('denied',$event)"/>
    <UndoButton v-if="event.operation==='edit'" :busy="busy||auditBusy||!!pendingUndo" :undone="events.some(item=>item.undo_of===event.id)"
      :impact="'将恢复任务「'+task.title+'」此次编辑前的'+event.changed_fields.map(k=>labels[k]||'其他字段').join('、')+'。'" @confirm="write(event)"/>
   </li></ol>
  </section>
  </template>
 </template>
 </a-drawer>
 <a-modal :visible="discard" title="放弃未保存的修改？" :footer="false" :mask-closable="false" @cancel="discard=false">
  <div class="drawer-actions"><a-button autofocus @click="discard=false">继续填写</a-button><a-button status="danger" @click="exitEditor">放弃修改</a-button></div>
 </a-modal>
</template>

<style scoped>
.goal-links{min-width:0;overflow-wrap:anywhere}.goal-links label{display:flex;gap:8px;align-items:center;min-height:40px}
fieldset.task-edit .drawer-actions{display:flex;flex-wrap:wrap;gap:8px}
fieldset.task-edit{border:0;padding:0;margin:0;min-width:0}
.task-difference{overflow-wrap:anywhere;line-height:1.65}
.task-difference article{white-space:pre-wrap;padding:12px 0}
.task-difference button{max-width:100%;height:auto;min-height:40px;white-space:normal;margin:4px 0}
.audit-events{padding-left:1.3rem;overflow-wrap:anywhere}.audit-events li{margin-block:1rem}
.tag-checks,.tag-checks label{display:flex;gap:6px;align-items:center;flex-wrap:wrap;min-height:38px}
.tag-checks span{border-left:4px solid;padding-left:4px;overflow-wrap:anywhere}
</style>
