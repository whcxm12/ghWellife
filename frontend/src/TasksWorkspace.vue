<script setup lang="ts">
// 工作区写入确认后立即消费已提交的表单，列表失败只重试读取。
import {ref,computed,onMounted,watch} from 'vue'
import {useRoute} from 'vue-router'
import {request,RequestError} from './api'
import {basePath,router} from './main'
import FrontendResult from './FrontendResult.vue'
import RecycleList from './RecycleList.vue'
import WorkChange from './WorkChange.vue'
import IdeasList from './IdeasList.vue'
import ProjectTree from './ProjectTree.vue'
import {requestId} from './use-receipt'
import PreferencePanel from './PreferencePanel.vue'
import EffortLog from './EffortLog.vue'
import TaskActions from './TaskActions.vue'
import TaskList from './TaskList.vue'
import WorkAdvice from './WorkAdvice.vue'
import TaskDrawer from './TaskDrawer.vue'
import {type Task,sourceLabel,statusLabel} from './tasks'
import RulesList from './RulesList.vue'
import HistoryAdjust from './HistoryAdjust.vue'
import OccurrenceAction from './OccurrenceAction.vue'
import RuleActions from './RuleActions.vue'
import DayActions from './DayActions.vue'
import RuleEditor from './RuleEditor.vue'
import type {Workspace,Rule} from './tasks-workspace'
const props=defineProps<{csrf:string}>(),route=useRoute()
const pending=ref('')
const checking=ref<{id:string;done:()=>Promise<void>;signature:string}|null>(null)
let retry:{id:string;signature:string}|null=null
const fromIdea=ref<import('./tasks-workspace').IdeaRecord>()
const creating=ref(false),actionRevision=ref(0)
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
const data=ref<Workspace|null>(null),loading=ref(false),loadError=ref(''),error=ref(''),success=ref(''),busy=ref(false),query=ref(''),ideaText=ref(''),confirmed=ref(false)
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
const ruleEditor=ref(false),nextDate=ref('')
const operations=ref({status:'todo',value_basis:'',immediate_response:false,next_action:'',priority_override:''})
const confirmation=ref<{payload:Record<string,unknown>;text:string}|null>(null)
const pageId=computed(()=>Number(route.path.split('/')[2]))
const project=computed(()=>route.path.startsWith('/projects/')?data.value?.projects.find(p=>p.id===pageId.value):null)
const rule=computed(()=>route.path.startsWith('/maintenance-rules/')?data.value?.rules.find(p=>p.id===pageId.value):null)
const idea=computed(()=>route.path.startsWith('/ideas/')?data.value?.ideas.find(p=>p.id===pageId.value):null)
const selected=computed(()=>data.value?.tasks.find(t=>t.id===selectedId.value)||null)
const directTask=computed(()=>route.path.startsWith('/tasks/')&&!!pageId.value?data.value?.tasks.find(t=>t.id===pageId.value):null)
const removed=computed(()=>route.path.startsWith('/tasks/')?data.value?.deleted.find(t=>t.id===pageId.value):
 route.path.startsWith('/projects/')?data.value?.removed_projects.find(p=>p.id===pageId.value):null)
const missing=computed(()=>!!data.value && !section.value && !project.value && !rule.value && !idea.value && !directTask.value)
const activeTask=computed(()=>directTask.value||selected.value)
function initializeOps(){const t=activeTask.value;if(t)operations.value={status:t.status,value_basis:t.value_basis,immediate_response:t.immediate_response,next_action:t.next_action,priority_override:t.priority_override||''}}
watch(()=>activeTask.value?.version,initializeOps)
watch(()=>route.path,()=>{query.value='';selectedId.value=null;error.value='';success.value='';confirmation.value=null;ruleEditor.value=false;projectForm.value={title:'',purpose:'',expected_outcome:''};projectScope.value='direct';creating.value=false;fromIdea.value=undefined;confirmed.value=false;if((!data.value||loadError.value)&&!loading.value)void refresh()})
const projectScope=ref('direct')
const related=computed(()=>{
 const d=data.value,p=project.value
 if(!d||!p)return {children:[],direct:[],below:[],linked:[],goals:[]}
 const descendants=new Set([p.id])
 for(const id of descendants)for(const item of d.projects)if(item.parent_project_id===id)descendants.add(item.id)
 descendants.delete(p.id)
 const children=d.projects.filter(item=>item.parent_project_id===p.id)
 const direct=d.tasks.filter(t=>t.project_id===p.id)
 const below=d.tasks.filter(t=>descendants.has(t.project_id||0))
 const linked=d.tasks.filter(t=>t.project_id!==p.id&&t.linked_projects.includes(p.id))
 const goals=[...new Set([...p.goal_ids,...[...direct,...below,...linked].flatMap(t=>t.goal_ids)])]
 return {children,direct,below,linked,goals}
})
const list=computed(()=>{
 const d=data.value
 if(!d)return []
 let tasks:Task[]=[]
 if(project.value)tasks=projectScope.value==='linked'?related.value.linked:projectScope.value==='below'?related.value.below:related.value.direct
 else if(rule.value)tasks=[...d.tasks,...d.deleted].filter(t=>t.maintenance_rule_id===rule.value?.id)
 return tasks.filter(t=>t.title.toLowerCase().includes(query.value.toLowerCase()))
})
function backToList(){
 const {from,...query}=route.query
 if(from==='tasks')delete query.via
 const target={path:parentPath.value,query:from==='tasks'?query:{}}
 if(from==='tasks'&&parentPath.value==='/tasks/'&&history.state?.back===router.resolve(target).fullPath){
  router.back()
 }else void router.push(target)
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
  if(['transition','status','postpone'].includes(action))actionRevision.value++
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
   if(confirmation.value||e instanceof RequestError&&e.status===409){confirmation.value=null;await refresh()}
   error.value=(e as Error).message
  }
 }finally{busy.value=false}
}
async function taskAct(action:string,fields:Record<string,unknown>={}){if(activeTask.value)return act(action,{id:activeTask.value.id,version:activeTask.value.version,...fields})}
function deleteTask(){const t=activeTask.value;if(t)act('delete',{id:t.id,version:t.version},()=>{selectedId.value=null;if(/^\/tasks\/\d/.test(route.path))backToList()})}
function editRule(){error.value='';ruleEditor.value=true}
function ruleState(r:Rule){
 const today=data.value!.date
 return r.terminated?'已终止':r.paused?'已暂停':r.project_block?'需处理':r.paused?'已暂停':r.start_date>today?'未生效':r.end_date&&r.end_date<today?'已结束':'运行中'
}
function schedule(r:Rule){
 return (r.frequency==='weekly'?'每周'+r.weekdays.map(n=>'一二三四五六日'[n-1]).join('、'):
 r.frequency==='daily'?'每天':r.frequency==='yearly'?'每年 '+r.annual:
 r.frequency==='interval'?r.origin+' 起每 '+r.interval_days+' 天':
 r.frequency==='monthly'?'每月 '+(r.month_days.join('、')||r.day_of_month)+' 日':'完成后 '+r.interval_days+' 天')+' · '+r.due_time
}
function openTask(t:Task){selectedId.value=t.id;initializeOps()}
function go(path:string){void router.push(path)}
onMounted(refresh)
</script>
<template>
<section v-if="removed" class="surface"><h1>该事项已删除</h1><p>{{removed.title}} · {{removed.deleted_at.slice(0,16)}}</p>
 <router-link v-if="'converted_project' in removed&&removed.converted_project" :to="'/projects/'+removed.converted_project+'/'">查看转换项目</router-link>
 <router-link v-if="'converted_to_task' in removed&&removed.converted_to_task" :to="'/tasks/'+removed.converted_to_task+'/'">查看转换任务</router-link>
 <router-link to="/tasks/recycle/">前往回收站</router-link>
 <p v-if="error||loadError" role="alert">{{error||loadError}} <a-button @click="refresh">重试</a-button></p>
 <a-button v-if="checking" @click="verify">核实保存结果</a-button>
 <fieldset :disabled="busy||loading||!!loadError||!!checking" class="workspace-fields">
  <WorkChange removed :kind="parentPath==='/tasks/'?'task':'project'" :id="removed.id" :grouped="removed.grouped" :csrf="csrf" @save="act"/>
 </fieldset>
</section>
<section v-else-if="missing&&parentPath==='/maintenance-rules/'&&data?.removed_rules.some(r=>r.id===pageId)" class="surface"><h1>维护规则已删除</h1><router-link to="/tasks/recycle/">前往回收站恢复规则</router-link></section>
<FrontendResult v-else-if="missing" :status="404"/>
<div v-else class="tasks-workspace">
 <div class="page-heading">
  <h1>{{sections[route.path]?.title||(project?'项目详情':rule?'维护规则详情':idea?'从想法建立项目':'任务详情')}}</h1>
  <a-button v-if="section==='tasks'" type="primary" :disabled="busy||loading||!!loadError||!data" @click="creating=true">新建任务</a-button>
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
 <PreferencePanel v-if="section==='settings'" :data="data" :busy="busy" @save="act"/>
 <details v-if="section==='tasks'&&data.day_targets.length" class="surface">
  <summary>日目标与大石头 · 已选 {{data.rocks.length}} / {{data.rock_limit}}</summary>
  <p v-if="data.over_limit">今日计划已超量，保留原有任务。</p>
  <p>优先推荐日目标，名额不足时请先取消一项大石头。</p>
  <p v-for="t in data.tasks.filter(t=>t.status!=='done'&&t.in_plan&&(t.day_target||data?.rocks.includes(t.id)))" :key="t.id">
   {{t.title}} {{t.day_target?' · 日目标':''}}
   <a-button :disabled="!data.rocks.includes(t.id)&&data.rocks.length>=data.rock_limit" @click="act('day-action',{id:t.id,version:t.version,operation:'rock',choice:''})">{{data.rocks.includes(t.id)?'取消大石头':'选为大石头'}}</a-button>
  </p>
 </details>
 <TaskList :csrf="csrf" @refresh="refresh" @save="act" :busy="busy" v-if="section==='tasks'" :data="data" @open="openTask" @toggle="t=>act('status',{id:t.id,version:t.version,status:t.status==='done'?'todo':'done',confirmed:false})"/>
 <section v-if="idea" class="surface"><h2>从想法建立项目</h2><p class="plain-text">来源想法：{{idea.text}}</p><form class="workspace-form" @submit.prevent="act('idea-project',{id:idea.id,...projectForm},()=>go('/projects/'))"><label for="project-title">项目名称</label><a-input v-model="projectForm.title" :input-attrs="{id:'project-title',required:true}"/><label for="project-purpose">项目目的</label><textarea id="project-purpose" v-model="projectForm.purpose"/><label for="project-outcome">预期成果</label><textarea id="project-outcome" v-model="projectForm.expected_outcome"/><a-button html-type="submit" type="primary" :loading="busy">建立项目</a-button></form></section>
 <WorkAdvice v-if="project" :key="project.id" :project="project.id" :models="data.advisors" :csrf="csrf"/>
 <ProjectTree v-if="project||section==='projects'" :project="project" :data="data" :error="error" :busy="busy" @save="act" @refresh="refresh"/>
 <section v-if="project" class="surface"><h2>项目详情与直属任务</h2>
 <p v-if="project.converted_task">来源任务 #{{project.converted_task}} · 原完成时间 {{project.prior_completion||'未完成'}}</p>
 <WorkChange kind="project" :id="project.id" :csrf="csrf" @save="act"/><dl><dt>项目目的</dt><dd class="plain-text">{{project.purpose}}</dd><dt>预期成果</dt><dd class="plain-text">{{project.expected_outcome}}</dd><dt>来源想法</dt><dd>{{data.ideas.find(i=>i.id===project?.source_idea_id)?.text||(project.source_idea_id?'来源想法已移入回收站':'直接建立')}}</dd></dl><p>{{project.completed_count}} / {{project.task_count}} 已完成</p><form class="project-completion" v-if="project.status!=='completed'" @submit.prevent="act('project-complete',{id:project.id,confirmed},()=>confirmed=false)"><label><input type="checkbox" v-model="confirmed"/> 我确认预期成果已经达成</label> <a-button html-type="submit" :disabled="!confirmed||busy||project.blockers.some(v=>v.length>0)||['paused','cancelled'].includes(project.status)">完成项目</a-button></form><a-button v-else :loading="busy" @click="act('project-reopen',{id:project.id})">重新打开项目</a-button><div class="project-tools">
 <a-button type="primary" @click="creating=true">新建项目任务</a-button>
 <a-button v-for="(v,k) in {direct:'直属任务',below:'全部下级任务',linked:'仅关联任务',children:'子项目',goals:'目标'}" :key="k" :type="projectScope===k?'outline':'secondary'" :aria-pressed="projectScope===k" @click="projectScope=k;query=''">{{v}} · {{related[k].length}}</a-button>
 </div>
 <div v-if="projectScope==='children'"><p v-for="p in related.children" :key="p.id"><router-link :to="'/projects/'+p.id+'/'">{{p.title}}</router-link></p><p v-if="!related.children.length">暂无子项目</p></div>
 <div v-if="projectScope==='goals'"><p>项目及范围内任务关联的目标</p><p v-for="id in related.goals" :key="id"><router-link :to="'/goals/'+id+'/'">{{data.goal_names[id]}}</router-link></p><p v-if="!related.goals.length">暂无关联目标</p></div>
 </section>
 <section v-if="rule" class="surface"><h2>{{rule.title}}</h2><p role="alert" v-if="rule.project_block">{{rule.project_block}}</p><p>{{ruleState(rule)}} · 积压 {{rule.backlog}} 期 · {{rule.limit_backlog||rule.frequency==='completion_based'?'限制积压':'允许积压'}} · {{rule.start_date||'未限定'}} 至 {{rule.end_date||'长期有效'}}</p><p>{{schedule(rule)}}<span v-if="rule.first_due_date"> · 首次 {{rule.first_due_date}}</span> · 提前 {{rule.lead_days}} 天生成</p><p v-if="rule.frequency==='completion_based'">下次到期：{{rule.next_due_date||rule.first_due_date}} · {{ruleState(rule)}}</p><p class="muted rule-note">修改规则影响未来生成；已有实例的标题、日期和状态独立保留。删除实例后可暂停规则或重新指定下次日期。</p><a-button v-if="!rule.terminated" @click="editRule()">修改规则</a-button>
 <RuleActions :key="rule.id+'-'+rule.rule_version" :rule="rule" @save="act"/>
 <template v-if="rule.frequency==='completion_based'&&!rule.paused"><form class="workspace-form" @submit.prevent="act('rule-next',{id:rule.id,next_due_date:nextDate})"><label for="next-date">重新指定下次到期日（恢复运行）</label><input id="next-date" type="date" v-model="nextDate" required/><a-button html-type="submit" :loading="busy">保存下次日期</a-button></form></template><p v-for="(reason,day) in rule.skipped" :key="day">{{day}} · {{reason}}</p><h3>历次任务（含回收站）</h3></section>
 <section v-if="!project&&!rule&&!idea&&!directTask&&section==='ideas'" class="surface"><h2>想法</h2><form class="workspace-form" @submit.prevent="act('idea',{text:ideaText})"><label for="idea-text">记录想法</label><textarea id="idea-text" v-model="ideaText" required/><a-button html-type="submit" type="primary" :loading="busy">保存想法</a-button></form><IdeasList :data="data" :busy="busy" @save="act" @task="item=>{fromIdea=item;creating=true}"/></section>
 <section v-if="!project&&!rule&&!idea&&!directTask&&section==='rules'" class="surface"><div class="panel-heading"><h2>维护规则</h2><a-button type="primary" @click="editRule()">新增维护规则</a-button></div><RulesList :rules="data.rules" :state="ruleState" :schedule="schedule" @open="id=>go('/maintenance-rules/'+id+'/')"/></section>
 <RecycleList v-if="section==='recycle'" :data="data" :csrf="csrf" @save="act"/>

 <section v-if="project&&!['goals','children'].includes(projectScope)||rule" class="surface"><div class="workspace-toolbar"><label for="task-query">搜索任务</label><a-input v-model="query" allow-clear placeholder="输入任务名称" :input-attrs="{id:'task-query'}"/>
 <a-button v-if="query" @click="query=''">重置搜索</a-button>
 <span role="status" class="muted">{{list.length}} 项</span></div><article v-for="t in list" :key="t.id" class="workspace-item"><a-button v-if="!data.deleted.some(x=>x.id===t.id)" type="text" @click="openTask(t)">{{t.title}}</a-button><strong v-else>{{t.title}}（已删除）</strong><p>{{statusLabel[t.status]}} · {{data.projects.find(p=>p.id===t.project_id)?.title||'未关联项目'}}</p><p class="muted">计划 {{t.planned_date||'未安排'}} · 到期 {{t.due_at?.replace('T',' ')||'未设置'}} <span v-if="t.schedule_conflict"> · 排期冲突</span></p><a-button v-if="data.deleted.some(x=>x.id===t.id)" @click="go('/tasks/'+t.id+'/')">恢复任务</a-button><a-button v-else @click="go('/tasks/'+t.id+'/')">任务操作</a-button></article><a-empty v-if="!list.length" description="暂无符合条件的任务"/></section>
 <section v-if="directTask&&activeTask" class="surface task-operations"><div class="panel-heading"><h2>{{activeTask.title}}</h2><a-button @click="selectedId=activeTask?.id||null">详情与编辑</a-button></div><p>创建来源：{{data.ideas.find(i=>i.id===activeTask?.source_idea_id)?.text||sourceLabel(activeTask,data.projects)}}</p><p v-if="activeTask.converted_project">转换项目 #{{activeTask.converted_project}} · 原完成时间 {{activeTask.prior_completion||'未完成'}}</p>
 <WorkChange kind="task" :id="activeTask.id" :csrf="csrf" :maintenance="!!activeTask.maintenance_rule_id" @save="act"/>
 <HistoryAdjust :key="'history-'+activeTask.id" :task="activeTask" :csrf="csrf" :today="data.date" :records="data.corrections" @save="act"/>
 <OccurrenceAction :key="'occurrence-'+activeTask.id" :task="activeTask" :rule="data.rules.find(r=>r.id===activeTask?.maintenance_rule_id)" @save="act"/>
 <DayActions :task="activeTask" @save="act"/>
 <p v-if="activeTask.day_target">已设为日目标。暂停或取消任务时，可用上方操作同步移除日目标。</p>
 <p>当前象限：{{activeTask.priority.label||activeTask.priority.quadrant_label||'待评估'}}</p><EffortLog :key="activeTask.id" :task="activeTask" :today="data.date" :busy="busy" @act="act"/><TaskActions :key="activeTask.id+'-'+actionRevision" :task="activeTask" :busy="busy" :today="data.date" @act="act"/><form class="workspace-form" @submit.prevent="taskAct('priority-inputs',{value_basis:operations.value_basis,immediate_response:operations.immediate_response})"><label for="op-value">价值依据</label><textarea id="op-value" v-model="operations.value_basis"/><label><input type="checkbox" v-model="operations.immediate_response"/> 需要即时响应</label><a-button html-type="submit" :loading="busy">保存价值与响应</a-button></form><form class="workspace-form" @submit.prevent="taskAct('next-action',{next_action:operations.next_action})"><label for="op-next">下一步</label><textarea id="op-next" v-model="operations.next_action"/><a-button html-type="submit" :loading="busy">保存下一步</a-button></form><form class="workspace-form" @submit.prevent="taskAct('priority-override',{priority_override:operations.priority_override})"><label for="op-priority">象限手动调整</label><select id="op-priority" v-model="operations.priority_override"><option value="">按规则计算</option><option v-for="(label,value) in data.quadrants" :key="value" :value="value">{{label}}</option></select><a-button html-type="submit" :loading="busy">保存象限</a-button></form><a-popconfirm content="删除后移入回收站，仍可恢复。" @ok="deleteTask()"><a-button status="danger" :disabled="busy">删除任务</a-button></a-popconfirm><a-button v-if="activeTask.maintenance_rule_id" @click="go('/maintenance-rules/'+activeTask.maintenance_rule_id+'/')">查看维护规则与历次任务</a-button></section>
 <TaskDrawer :defaults="data.settings.areas.task" :date="data.date" :goals="data.goal_names" :tags="data.tags" :idea="fromIdea" :create="creating?(fromIdea?'idea':project?'project':'tasks'):''" :context="project?.id" :task="selected" :projects="data.projects" :csrf="csrf" :loading="loading" :load-error="loadError"
   @close="selectedId=null;creating=false;fromIdea=undefined" @saved="saved" @refresh="refresh" @denied="deny"/>
 <RuleEditor v-if="ruleEditor" :data="data" :rule="rule" :today="data.date" :csrf="csrf" :error="error" :busy="busy" :checking="!!checking" @verify="verify" @close="ruleEditor=false" @save="fields=>act('schedule-save',fields,()=>ruleEditor=false)"/>
 <a-modal :visible="!!confirmation" title="确认维护任务完成" :ok-loading="busy" @cancel="confirmation=null" @ok="confirmation&&act(String(confirmation.payload.action),Object.fromEntries(Object.entries(confirmation.payload).filter(([k])=>k!=='action')),()=>confirmation=null)"><p>{{confirmation?.text}}</p><a-alert v-if="error" type="error">{{error}}</a-alert></a-modal>
 </fieldset>
 </template>
</div>
</template>
<style scoped>
.tasks-workspace{overflow-wrap:anywhere}
.project-completion,.project-tools{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:16px}
.rule-note{margin-bottom:12px}
.task-operations h2{min-width:0;overflow-wrap:anywhere;white-space:normal}
.task-operations .panel-heading{flex-wrap:wrap}
.workspace-fields{border:0;padding:0;margin:0;min-width:0}.surface{margin-bottom:16px}.workspace-form{display:grid;gap:10px;max-width:640px;margin:20px 0}.workspace-form textarea,.workspace-form select,.workspace-form input:not([type=checkbox]){width:100%;min-width:0;border:1px solid #dedbe8;border-radius:5px;padding:8px 10px;font:inherit;background:white}.workspace-form textarea{min-height:80px;resize:vertical}.workspace-form .arco-btn{justify-self:start}.workspace-item{padding:16px 0;border-bottom:1px solid #f0f0f4;overflow-wrap:anywhere}.workspace-item>.arco-btn-text{height:auto;white-space:normal;text-align:left;padding:0;font-weight:600}.workspace-item p{margin:8px 0;font-size:13px}.workspace-toolbar{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.task-operations{margin-top:16px}.task-operations .arco-btn{max-width:100%;white-space:normal;height:auto;min-height:36px}dl{line-height:1.8}dt{color:#93909c}dd{margin:4px 0 12px;overflow-wrap:anywhere}@media(max-width:767px){.surface{padding:16px}.workspace-form{max-width:100%}}
</style>
