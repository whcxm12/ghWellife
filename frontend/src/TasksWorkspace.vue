<script setup lang="ts">
// 工作区写入确认后立即消费已提交的表单，列表失败只重试读取。
import {ref,computed,onMounted,watch} from 'vue'
import {useRoute} from 'vue-router'
import {request,RequestError} from './api'
import {basePath,router} from './main'
import FrontendResult from './FrontendResult.vue'
import TaskList from './TaskList.vue'
import TaskDrawer from './TaskDrawer.vue'
import {type Task,statusLabel} from './tasks'
import type {Workspace,Rule} from './tasks-workspace'
const props=defineProps<{csrf:string}>(),route=useRoute()
const pending=ref('')
const checking=ref<{id:string;done:()=>Promise<void>;signature:string}|null>(null)
let retry:{id:string;signature:string}|null=null
function requestId(){
 return Array.from(crypto.getRandomValues(new Uint8Array(16)),byte=>byte.toString(16).padStart(2,'0')).join('')
}
async function verify(){
 const check=checking.value
 if(!check)return
 busy.value=true
 try{
  const result=await request<{saved:boolean}>(basePath,'workspace/receipt?request_id='+check.id)
  checking.value=null
  if(result.saved)await check.done()
  else{
   retry={id:check.id,signature:check.signature}
   error.value='未查到保存记录，输入已保留。请核对后再提交。'
  }
 }catch(e){
  if(denied(e))checking.value=null
 }finally{busy.value=false}
}
const data=ref<Workspace|null>(null),loading=ref(false),loadError=ref(''),error=ref(''),success=ref(''),busy=ref(false),query=ref(''),ideaText=ref(''),projectTask=ref(''),confirmed=ref(false)
const selectedId=ref<number|null>(null)
const sections:Record<string,{key:string;title:string}>={
 '/tasks/':{key:'tasks',title:'任务列表'},
 '/ideas/':{key:'ideas',title:'想法管理'},
 '/projects/':{key:'projects',title:'项目管理'},
 '/maintenance-rules/':{key:'rules',title:'维护规则'},
 '/tasks/settings/':{key:'settings',title:'设置'},
 '/tasks/recycle/':{key:'recycle',title:'回收站'}
}
const section=computed(()=>sections[route.path]?.key||'')
const parentPath=computed(()=>'/'+route.path.split('/')[1]+'/')
const projectForm=ref({title:'',purpose:'',expected_outcome:''})
const ruleForm=ref({id:0,title:'',frequency:'monthly',day_of_month:'10',lead_days:'0',first_due_date:'',interval_days:'14'}),ruleEditor=ref(false),nextDate=ref(''),hours=ref('')
const operations=ref({status:'todo',value_basis:'',immediate_response:false,next_action:'',priority_override:''})
const confirmation=ref<{payload:Record<string,unknown>;text:string}|null>(null)
const pageId=computed(()=>Number(route.path.split('/')[2]))
const project=computed(()=>route.path.startsWith('/projects/')?data.value?.projects.find(p=>p.id===pageId.value):null)
const rule=computed(()=>route.path.startsWith('/maintenance-rules/')?data.value?.rules.find(p=>p.id===pageId.value):null)
const idea=computed(()=>route.path.startsWith('/ideas/')?data.value?.ideas.find(p=>p.id===pageId.value):null)
const selected=computed(()=>data.value?.tasks.find(t=>t.id===selectedId.value)||null)
const directTask=computed(()=>route.path.startsWith('/tasks/')&&!!pageId.value?data.value?.tasks.find(t=>t.id===pageId.value):null)
const removed=computed(()=>route.path.startsWith('/tasks/')&&data.value?.deleted.find(t=>t.id===pageId.value))
const missing=computed(()=>!!data.value && !section.value && !project.value && !rule.value && !idea.value && !directTask.value)
const activeTask=computed(()=>directTask.value||selected.value)
function initializeOps(){const t=activeTask.value;if(t)operations.value={status:t.status,value_basis:t.value_basis,immediate_response:t.immediate_response,next_action:t.next_action,priority_override:t.priority_override||''}}
watch(()=>activeTask.value?.version,initializeOps)
watch(()=>route.path,()=>{query.value='';selectedId.value=null;error.value='';success.value='';confirmation.value=null;ruleEditor.value=false;projectForm.value={title:'',purpose:'',expected_outcome:''};projectTask.value='';confirmed.value=false;if((!data.value||loadError.value)&&!loading.value)void refresh()})
const list=computed(()=>{
 const d=data.value
 if(!d)return []
 let tasks=d.deleted
 if(project.value)tasks=d.tasks.filter(t=>t.project_id===project.value?.id)
 else if(rule.value)tasks=[...d.tasks,...d.deleted].filter(t=>t.maintenance_rule_id===rule.value?.id)
 return tasks.filter(t=>t.title.toLowerCase().includes(query.value.toLowerCase()))
})
function backToList(){
 const {from,...query}=route.query
 void router.push({path:parentPath.value,query:from==='tasks'?query:{}})
}
function deny(message:string){
 data.value=null;selectedId.value=null;confirmation.value=null;ruleEditor.value=false
 success.value='';error.value='';loadError.value='无权访问任务。'+message
}
function denied(e:unknown){
 if(!(e instanceof RequestError)||!e.accessDenied)return false
 deny(e.message)
 return true
}
async function refresh(){
 if(loading.value)return
 loading.value=true;loadError.value='';error.value='';success.value=''
 try{
  data.value=await request<Workspace>(basePath,'workspace')
  hours.value=String(data.value.urgency_threshold_hours)
  initializeOps()
  if(pending.value&&!selected.value)success.value=pending.value+'，相关列表与统计已更新。'
  pending.value=''
 }
 catch(e){if(!denied(e))loadError.value=(e as Error).message}
 finally{loading.value=false}
}
async function saved(message:string){
 pending.value=message
 await refresh()
}
type ActionResult={confirmation?:{interval_days:number;completion_date:string;next_due_date:string}}
async function act(action:string,fields:Record<string,unknown>={},after?:()=>void){
 if(checking.value||busy.value||loading.value||loadError.value||!data.value)return
 const path=route.path
 const signature=JSON.stringify({action,...fields})
 const id=retry?.signature===signature?retry.id:requestId()
 retry=null
 async function done(){
  if(action==='idea'&&fields.text===ideaText.value)ideaText.value=''
  if(route.path===path)after?.()
  await saved(action==='restore'?'已恢复':action==='delete'?'已移入回收站':'已保存')
 }
 busy.value=true;error.value='';success.value=''
 try{
  const result=await request<ActionResult>(basePath,'workspace/action',{action,...fields,request_id:id,csrf_token:props.csrf})
  const check=result.confirmation
  if(check){
   if(route.path===path)confirmation.value={
    payload:{action,...fields,confirmed:true,completion_date:check.completion_date},
    text:`按实际完成日（北京时间）${check.completion_date} 加 ${check.interval_days} 天，下次到期为 ${check.next_due_date}。确认完成？`
   }
   return
  }
  await done()
 }catch(e){
  if(!(e instanceof RequestError)||e.status>=500){
   confirmation.value=null
   checking.value={id,done,signature}
   await verify()
  }else if(!denied(e)&&route.path===path){
   if(confirmation.value){confirmation.value=null;await refresh()}
   error.value=(e as Error).message
  }
 }finally{busy.value=false}
}
async function taskAct(action:string,fields:Record<string,unknown>={}){if(activeTask.value)return act(action,{id:activeTask.value.id,version:activeTask.value.version,...fields})}
function deleteTask(){const t=activeTask.value;if(t)act('delete',{id:t.id,version:t.version},()=>{selectedId.value=null;if(/^\/tasks\/\d/.test(route.path))backToList()})}
function editRule(r?:Rule){ruleForm.value=r?{id:r.id,title:r.title,frequency:r.frequency,day_of_month:String(r.day_of_month||10),lead_days:String(r.lead_days),first_due_date:r.first_due_date||data.value!.date,interval_days:String(r.interval_days||14)}:{id:0,title:'',frequency:'monthly',day_of_month:'10',lead_days:'0',first_due_date:data.value!.date,interval_days:'14'};ruleEditor.value=true}
function saveRule(){const f=ruleForm.value;const fields={title:f.title,lead_days:String(f.lead_days)};if(f.id)return act('rule-edit',{id:f.id,...fields,day_of_month:String(f.day_of_month),first_due_date:f.first_due_date,interval_days:String(f.interval_days)},()=>ruleEditor.value=false);return act(f.frequency==='monthly'?'monthly-rule':'completion-rule',f.frequency==='monthly'?{...fields,day_of_month:String(f.day_of_month)}:{...fields,first_due_date:f.first_due_date,interval_days:String(f.interval_days)},()=>ruleEditor.value=false)}
function openTask(t:Task){selectedId.value=t.id;initializeOps()}
function go(path:string){void router.push(path)}
onMounted(refresh)
</script>
<template>
<section v-if="removed" class="surface"><h1>该事项已删除</h1><router-link to="/tasks/recycle/">前往回收站</router-link></section>
<FrontendResult v-else-if="missing" :status="404"/>
<div v-else class="tasks-workspace">
 <div class="page-heading">
  <h1>{{sections[route.path]?.title||(project?'项目详情':rule?'维护规则详情':idea?'从想法建立项目':'任务详情')}}</h1>
  <a-button v-if="!section" @click="backToList">返回{{sections[parentPath]?.title}}</a-button>
 </div>
 <a-alert v-if="error" type="error" role="alert">{{error}} <a-button :disabled="busy" @click="refresh">刷新资料</a-button></a-alert><a-alert v-if="success" type="success" role="status">{{success}}</a-alert>
 <div v-if="loading" role="status">正在加载…</div>
 <a-alert v-if="loadError&&!selected" type="error" role="alert">
  <span v-if="pending">{{pending}}，列表刷新失败，请重试读取。</span>
  {{loadError}} <a-button @click="refresh">重试</a-button>
 </a-alert>
 <template v-if="data">
 <a-alert v-if="checking" type="warning" role="alert">保存结果待核实，输入已保留。<a-button :loading="busy" @click="verify">核实保存结果</a-button></a-alert>
 <fieldset :disabled="busy||loading||!!loadError||!!checking" class="workspace-fields">
 <TaskList v-if="section==='tasks'" :data="data" @open="openTask"/>
 <section v-if="idea" class="surface"><h2>从想法建立项目</h2><p class="plain-text">来源想法：{{idea.text}}</p><form class="workspace-form" @submit.prevent="act('idea-project',{id:idea.id,...projectForm},()=>go('/projects/'))"><label for="project-title">项目名称</label><a-input v-model="projectForm.title" :input-attrs="{id:'project-title',required:true}"/><label for="project-purpose">项目目的</label><textarea id="project-purpose" v-model="projectForm.purpose" required/><label for="project-outcome">预期成果</label><textarea id="project-outcome" v-model="projectForm.expected_outcome" required/><a-button html-type="submit" type="primary" :loading="busy">建立项目</a-button></form></section>
 <section v-if="project" class="surface"><h2>{{project.title}}</h2><dl><dt>项目目的</dt><dd class="plain-text">{{project.purpose}}</dd><dt>预期成果</dt><dd class="plain-text">{{project.expected_outcome}}</dd><dt>来源想法</dt><dd>{{data.ideas.find(i=>i.id===project?.source_idea_id)?.text}}</dd></dl><p>{{project.completed_count}} / {{project.task_count}} 已完成 · {{project.status==='completed'?'项目已完成':'项目进行中'}}</p><form v-if="project.status!=='completed'" @submit.prevent="act('project-complete',{id:project.id,confirmed},()=>confirmed=false)"><label><input type="checkbox" v-model="confirmed"/> 我确认预期成果已经达成</label> <a-button html-type="submit" :disabled="!confirmed||busy">完成项目</a-button></form><a-button v-else :loading="busy" @click="act('project-reopen',{id:project.id})">重新打开项目</a-button><form class="workspace-form" @submit.prevent="act('project-task',{id:project.id,title:projectTask},()=>projectTask='')"><label for="project-task">新增项目任务</label><a-input v-model="projectTask" :input-attrs="{id:'project-task',required:true}"/><a-button type="primary" html-type="submit" :loading="busy">创建项目任务</a-button></form></section>
 <section v-if="rule" class="surface"><h2>{{rule.title}}</h2><p>{{rule.frequency==='monthly'?`每月 ${rule.day_of_month} 日`:`完成后 ${rule.interval_days} 天；首次 ${rule.first_due_date}`}} · 提前 {{rule.lead_days}} 天生成</p><p v-if="rule.frequency==='completion_based'">下次到期：{{rule.next_due_date||rule.first_due_date}} · {{rule.paused?'已暂停':'运行中'}}</p><p class="muted">修改规则影响未来生成；已有实例的标题、日期和状态独立保留。删除实例后可暂停规则或重新指定下次日期。</p><a-button @click="editRule(rule)">修改规则</a-button><template v-if="rule.frequency==='completion_based'"><a-button :disabled="busy||!!rule.paused" @click="act('rule-pause',{id:rule.id})">暂停规则</a-button><form class="workspace-form" @submit.prevent="act('rule-next',{id:rule.id,next_due_date:nextDate})"><label for="next-date">重新指定下次到期日（恢复运行）</label><input id="next-date" type="date" v-model="nextDate" required/><a-button html-type="submit" :loading="busy">保存下次日期</a-button></form></template><h3>历次任务（含回收站）</h3></section>
 <section v-if="!project&&!rule&&!idea&&!directTask&&section==='ideas'" class="surface"><h2>想法</h2><form class="workspace-form" @submit.prevent="act('idea',{text:ideaText})"><label for="idea-text">记录想法</label><textarea id="idea-text" v-model="ideaText" required/><a-button html-type="submit" type="primary" :loading="busy">保存想法</a-button></form><article v-for="i in data.ideas" :key="i.id" class="workspace-item"><p class="plain-text">{{i.text}}</p><div class="row-actions"><a-button :disabled="busy" @click="act('idea-task',{id:i.id},()=>go('/tasks/'))">建立任务</a-button><a-button @click="go('/ideas/'+i.id+'/new-project/')">建立项目</a-button></div></article><a-empty v-if="!data.ideas.length" description="暂无想法"/></section>
 <section v-if="!project&&!rule&&!idea&&!directTask&&section==='projects'" class="surface"><h2>项目</h2><article v-for="p in data.projects" :key="p.id" class="workspace-item"><a-button type="text" @click="go('/projects/'+p.id+'/')">{{p.title}}</a-button><p>{{p.completed_count}} / {{p.task_count}} 已完成 · {{p.status==='completed'?'项目已完成':'项目进行中'}}</p><p class="plain-text">{{p.expected_outcome}}</p></article><a-empty v-if="!data.projects.length" description="从想法建立第一个项目"/></section>
 <section v-if="!project&&!rule&&!idea&&!directTask&&section==='rules'" class="surface"><div class="panel-heading"><h2>维护规则</h2><a-button type="primary" @click="editRule()">新增维护规则</a-button></div><article v-for="r in data.rules" :key="r.id" class="workspace-item"><a-button type="text" @click="go('/maintenance-rules/'+r.id+'/')">{{r.title}}</a-button><p>{{r.frequency==='monthly'?`每月 ${r.day_of_month} 日`:`完成后 ${r.interval_days} 天`}} · 提前 {{r.lead_days}} 天 · {{r.paused?'已暂停':'运行中'}}</p></article><a-empty v-if="!data.rules.length" description="暂无维护规则"/></section>
 <section v-if="!project&&!rule&&!idea&&!directTask&&section==='settings'" class="surface"><h2>紧急性设置</h2><form class="workspace-form" @submit.prevent="act('urgency',{hours:String(hours)})"><label for="urgency-hours">到期前多少小时视为紧急</label><input id="urgency-hours" type="number" min="0" v-model="hours" required/><a-button html-type="submit" type="primary" :loading="busy">保存紧急性设置</a-button></form></section>
 <section v-if="project||rule||section==='recycle'" class="surface"><div class="workspace-toolbar"><label for="task-query">搜索任务</label><a-input v-model="query" allow-clear placeholder="输入任务名称" :input-attrs="{id:'task-query'}"/>
 <a-button v-if="query" @click="query=''">重置搜索</a-button>
 <span role="status" class="muted">{{list.length}} 项</span></div><article v-for="t in list" :key="t.id" class="workspace-item"><a-button v-if="!data.deleted.some(x=>x.id===t.id)" type="text" @click="openTask(t)">{{t.title}}</a-button><strong v-else>{{t.title}}（已删除）</strong><p>{{statusLabel[t.status]}} · {{data.projects.find(p=>p.id===t.project_id)?.title||'未关联项目'}}</p><p class="muted">计划 {{t.planned_date||'未安排'}} · 到期 {{t.due_at?.replace('T',' ')||'未设置'}} <span v-if="t.schedule_conflict"> · 排期冲突</span></p><a-button v-if="data.deleted.some(x=>x.id===t.id)" :loading="busy" @click="act('restore',{id:t.id,version:t.version})">恢复任务</a-button><a-button v-else @click="go('/tasks/'+t.id+'/')">任务操作</a-button></article><a-empty v-if="!list.length" description="暂无符合条件的任务"/></section>
 <section v-if="directTask&&activeTask" class="surface task-operations"><div class="panel-heading"><h2>{{activeTask.title}}</h2><a-button @click="selectedId=activeTask?.id||null">详情与编辑</a-button></div><p>来源想法：{{data.ideas.find(i=>i.id===activeTask?.source_idea_id)?.text||'维护规则生成'}}</p><p>当前象限：{{activeTask.priority.label||activeTask.priority.quadrant_label||'待评估'}}</p><form class="workspace-form" @submit.prevent="taskAct('status',{status:operations.status,confirmed:false})"><label for="op-status">执行状态</label><select id="op-status" v-model="operations.status"><option v-for="(label,value) in statusLabel" :key="value" :value="value">{{label}}</option></select><a-button html-type="submit" :loading="busy">保存执行状态</a-button></form><form class="workspace-form" @submit.prevent="taskAct('priority-inputs',{value_basis:operations.value_basis,immediate_response:operations.immediate_response})"><label for="op-value">价值依据</label><textarea id="op-value" v-model="operations.value_basis"/><label><input type="checkbox" v-model="operations.immediate_response"/> 需要即时响应</label><a-button html-type="submit" :loading="busy">保存价值与响应</a-button></form><form class="workspace-form" @submit.prevent="taskAct('next-action',{next_action:operations.next_action})"><label for="op-next">下一步</label><textarea id="op-next" v-model="operations.next_action"/><a-button html-type="submit" :loading="busy">保存下一步</a-button></form><form class="workspace-form" @submit.prevent="taskAct('priority-override',{priority_override:operations.priority_override})"><label for="op-priority">象限手动调整</label><select id="op-priority" v-model="operations.priority_override"><option value="">按规则计算</option><option v-for="(label,value) in data.quadrants" :key="value" :value="value">{{label}}</option></select><a-button html-type="submit" :loading="busy">保存象限</a-button></form><a-popconfirm content="删除后移入回收站，仍可恢复。" @ok="deleteTask()"><a-button status="danger" :disabled="busy">删除任务</a-button></a-popconfirm><a-button v-if="activeTask.maintenance_rule_id" @click="go('/maintenance-rules/'+activeTask.maintenance_rule_id+'/')">查看维护规则与历次任务</a-button></section>
 <TaskDrawer :task="selected" :projects="data.projects" :csrf="csrf" :loading="loading" :load-error="loadError"
   @close="selectedId=null" @saved="saved" @refresh="refresh" @denied="deny"/>
 <a-modal :visible="ruleEditor" :footer="false" :mask-closable="false" :esc-to-close="!busy" :closable="!busy" @cancel="ruleEditor=false" :title="ruleForm.id?'修改维护规则':'新增维护规则'"><a-alert v-if="checking" type="warning" role="alert">保存结果待核实。<a-button :loading="busy" @click="verify">核实保存结果</a-button></a-alert><form class="workspace-form" :inert="busy||!!checking" @submit.prevent="saveRule"><label for="rule-title">规则标题</label><a-input v-model="ruleForm.title" :input-attrs="{id:'rule-title',required:true}"/><label v-if="!ruleForm.id" for="rule-frequency">维护类型</label><select v-if="!ruleForm.id" id="rule-frequency" v-model="ruleForm.frequency"><option value="monthly">每月固定日期</option><option value="completion_based">完成后计周期</option></select><template v-if="ruleForm.frequency==='monthly'"><label for="rule-day">每月几日</label><input id="rule-day" type="number" min="1" max="31" v-model="ruleForm.day_of_month" required/></template><template v-else><label for="rule-first">首次到期日</label><input id="rule-first" type="date" v-model="ruleForm.first_due_date" required/><label for="rule-interval">完成后间隔天数</label><input id="rule-interval" type="number" min="1" v-model="ruleForm.interval_days" required/></template><label for="rule-lead">提前生成天数</label><input id="rule-lead" type="number" min="0" v-model="ruleForm.lead_days" required/><a-alert v-if="error" type="error" role="alert">{{error}}</a-alert><a-button html-type="submit" type="primary" :loading="busy">保存维护规则</a-button><a-button @click="ruleEditor=false">取消</a-button></form></a-modal>
 <a-modal :visible="!!confirmation" title="确认维护任务完成" :ok-loading="busy" @cancel="confirmation=null" @ok="confirmation&&act(String(confirmation.payload.action),Object.fromEntries(Object.entries(confirmation.payload).filter(([k])=>k!=='action')),()=>confirmation=null)"><p>{{confirmation?.text}}</p><a-alert v-if="error" type="error">{{error}}</a-alert></a-modal>
 </fieldset>
 </template>
</div>
</template>
<style scoped>
.task-operations h2{min-width:0;overflow-wrap:anywhere;white-space:normal}
.task-operations .panel-heading{flex-wrap:wrap}
.workspace-fields{border:0;padding:0;margin:0;min-width:0}.surface{margin-bottom:16px}.workspace-form{display:grid;gap:10px;max-width:640px;margin:20px 0}.workspace-form textarea,.workspace-form select,.workspace-form input:not([type=checkbox]){width:100%;min-width:0;border:1px solid #dedbe8;border-radius:5px;padding:8px 10px;font:inherit;background:white}.workspace-form textarea{min-height:80px;resize:vertical}.workspace-form .arco-btn{justify-self:start}.workspace-item{padding:16px 0;border-bottom:1px solid #f0f0f4;overflow-wrap:anywhere}.workspace-item>.arco-btn-text{height:auto;white-space:normal;text-align:left;padding:0;font-weight:600}.workspace-item p{margin:8px 0;font-size:13px}.workspace-toolbar{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.task-operations{margin-top:16px}.task-operations .arco-btn{max-width:100%;white-space:normal;height:auto;min-height:36px}dl{line-height:1.8}dt{color:#93909c}dd{margin:4px 0 12px;overflow-wrap:anywhere}@media(max-width:767px){.surface{padding:16px}.workspace-form{max-width:100%}}
</style>
