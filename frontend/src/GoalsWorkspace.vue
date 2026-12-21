<script setup lang="ts">
import GoalAuditTrail from "./GoalAuditTrail.vue"
import {computed,onMounted,ref,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {loadGoals,goalAction,type GoalsData,type Goal} from './goals'
import {basePath} from './main'
const props=defineProps<{csrf:string}>(),route=useRoute(),router=useRouter()
const data=ref<GoalsData|null>(null),error=ref(''),notice=ref(''),busy=ref(false)
const form=ref({period_type:'week',period:'',title:'',completion_criterion:'',kind:'qualitative',target_value:'',monthly_goal_id:''})
const ai=ref({period_type:'week',period:'',guidance:'',include_notes:false,notes:'',include_attachments:false,attachment_text:'',model_id:''})
const monthlyId=ref('')
const creating=ref(false)
const periods=['week','month']
const visibleGoals=computed(()=>{
 const period=route.path.split('/')[2]
 const goals=data.value?.goals||[]
 return [...goals].reverse().filter(g=>!periods.includes(period)||g.period_type===period)
})
watch(()=>route.fullPath,()=>{
 creating.value=['#create-month-title','#create-week-title'].includes(route.hash)
},{immediate:true})
function resetCreate(){
 Object.assign(form.value,{period_type:goalPeriod.value,title:'',completion_criterion:'',kind:'qualitative',target_value:'',monthly_goal_id:''})
 periodChanged()
}
function closeCreate(){
 resetCreate()
 creating.value=false
 error.value=''
 if(route.hash.startsWith('#create-'))void router.replace({path:route.path,query:route.query})
}
const actual=ref(''),achieved=ref(false),taskId=ref<number|undefined>(),confirmOpen=ref(false)
const missing=computed(()=>!!data.value && /^\/goals\/\d+\/$/.test(route.path) && !selected.value)
const selected=computed(()=>data.value?.goals.find(g=>route.path==='/goals/'+g.id+'/'))
const linkedTasks=computed(()=>{
 const tasks=new Map(data.value?.tasks.map(task=>[task.id,task]))
 return selected.value?.task_ids.map(id=>({id,task:tasks.get(id)}))||[]
})
const months=computed(()=>data.value?.goals.filter(g=>g.period_type==='month')||[])
const status=(value:string)=>({todo:'待办',in_progress:'进行中',done:'已完成'}[value]||value)
function setProgress(goal?:Goal){monthlyId.value=String(goal?.monthly_goal_id||'');actual.value=goal?.actual_value||'';achieved.value=goal?.achieved||false}
watch(selected,setProgress)
async function refresh(){data.value=await loadGoals();setProgress(selected.value)}
async function run(action:string,payload:Record<string,unknown>,message:string){
 if(busy.value||!data.value)return
 busy.value=true;error.value='';notice.value=''
 try{
  const result=await goalAction(action,payload,props.csrf)
  notice.value=message
  try{await refresh()}
  catch{
   // Never replay a successful mutation when only the subsequent read failed.
   data.value=null
   error.value='列表刷新失败，请重试读取，无需再次提交。'
  }
  return result
 }catch(e){error.value=(e as Error).message}
 finally{busy.value=false}
}
function periodChanged(){form.value.period=form.value.period_type==='week'?data.value?.periods.current_week||'':data.value?.periods.current_month||'';form.value.monthly_goal_id=''}
async function create(){const result=await run('goals/create',{...form.value},'目标已保存');if(result){
 creating.value=false
 form.value.title='';form.value.completion_criterion='';form.value.target_value=''
 await router.push('/goals/'+result.goal_id+'/')
}}
async function generate(){await run('goals/draft',{...ai.value},'草稿已生成，尚未改变正式目标或任务')}
async function confirm(){const draft=data.value?.draft;if(!draft)return;const result=await run('goals/confirm',{version:draft.version},'目标及列出的任务变更已确认');if(result){confirmOpen.value=false;await router.push('/goals/'+result.goal_id+'/')}}
async function cancel(){const draft=data.value?.draft;if(draft)await run('goals/cancel',{version:draft.version},'草稿已取消，正式目标和任务未变更')}
const loading=ref(true)
const goalPeriod=computed(()=>route.hash==='#create-month-title'||route.path==='/goals/month/'?'month':'week')
watch(goalPeriod,(period)=>{if(data.value){form.value.period_type=period;periodChanged()}})
async function loadWorkspace(){
 loading.value=true;error.value=''
 try{await refresh();form.value.period_type=goalPeriod.value;periodChanged();ai.value.period=data.value!.periods.current_week}
 catch(e){error.value=(e as Error).message}
 finally{loading.value=false}
}
onMounted(loadWorkspace)
</script>
<template>
 <FrontendResult v-if="missing" :status="404"/>
 <template v-else><div class="page-heading"><div><h1>目标管理</h1><p class="muted">以完成标准跟踪每周与每月成果</p></div><a-space wrap>
  <a-button v-if="route.path!=='/goals/'" @click="router.push('/goals/')">目标总览</a-button>
  <a-button type="primary" :disabled="!data||busy||loading" @click="error='';resetCreate();creating=true">登记目标</a-button>
 </a-space></div>
 <a-alert v-if="error" type="error" role="alert">{{error}} <a-button v-if="!data" :disabled="loading" size="small" @click="loadWorkspace">重试</a-button></a-alert><a-alert v-if="notice" type="success" role="status">{{notice}}</a-alert>
 <p v-if="loading" role="status">正在读取目标…</p>
 <div v-else-if="data" class="goal-grid">
 <section v-if="selected" class="panel"><h2>{{selected.title}}</h2><p>{{selected.period_type==='week'?'周目标':'月目标'}} · {{selected.period}}</p><p>完成标准：{{selected.completion_criterion}}</p><p>{{selected.kind==='quantitative'?'量化目标 · 目标值 '+selected.target_value:'定性目标'}} · {{selected.progress}}</p><p v-if="selected.period_type==='week'">关联月目标：<router-link v-if="selected.monthly_goal_id" :to="'/goals/'+selected.monthly_goal_id+'/'">{{months.find(g=>g.id===selected?.monthly_goal_id)?.title}}</router-link><span v-else>未关联</span></p>
 <form @submit.prevent="run('goals/progress',{id:selected.id,actual_value:String(actual),achieved},'进度已保存')"><h3>登记进度</h3><template v-if="selected.kind==='quantitative'"><label for="goal-actual">实际值</label><a-input v-model="actual" :input-attrs="{id:'goal-actual',inputmode:'decimal',required:true}"/></template><a-checkbox v-else v-model="achieved">确认已达成</a-checkbox><a-button html-type="submit" type="primary" :loading="busy">保存进度</a-button></form>
 <form v-if="selected.period_type==='week'" @submit.prevent="run('goals/monthly-link',{id:selected.id,monthly_goal_id:monthlyId},'月目标关联已保存')"><label for="goal-linked-month">关联月目标</label><a-select id="goal-linked-month" aria-label="关联月目标" v-model="monthlyId" :options="[{value:'',label:'未关联'},...months.map(g=>({value:String(g.id),label:g.title+' · '+g.period}))]"/><a-button html-type="submit" :loading="busy">保存月目标关联</a-button></form>
 <h3>关联任务</h3><ul class="goal-list"><li v-for="{id,task} in linkedTasks" :key="id">
  <template v-if="task"><router-link :to="'/tasks/'+id+'/'">{{task.title}}</router-link><span>{{status(task.status)}}</span></template>
  <span v-else>任务 #{{id}} · 已删除或无法读取</span>
 </li></ul><p v-if="!selected.task_ids.length" class="muted">暂无关联任务</p>
 <form @submit.prevent="taskId && run('goals/link',{id:selected.id,task_id:taskId},'任务已关联')"><label for="goal-task">选择任务</label><a-select id="goal-task" aria-label="选择任务" v-model="taskId" :options="data.tasks.map(t=>({value:t.id,label:t.title+' · '+status(t.status)}))"/><a-button html-type="submit" :disabled="!taskId" :loading="busy">关联任务</a-button></form></section>
 <a-drawer :visible="creating" width="min(480px,100vw)" :mask-closable="false" :esc-to-close="!busy" :closable="!busy" :footer="false" title="登记目标" @cancel="closeCreate">
 <a-alert v-if="error" type="error" role="alert">{{error}}</a-alert><p class="muted">北京时间本周从 {{data.periods.week_start}} 开始</p><form class="task-edit" @submit.prevent="create">
 <label for="goal-type">周期类型</label><a-select id="goal-type" aria-label="周期类型" v-model="form.period_type" @change="periodChanged" :options="[{value:'week',label:'周目标'},{value:'month',label:'月目标'}]"/>
 <label for="goal-period">周期</label><a-input v-model="form.period" :input-attrs="{id:'goal-period',required:true,placeholder:'2026-W50 或 2026-12'}"/>
 <label for="goal-title">目标名称</label><a-input v-model="form.title" :input-attrs="{id:'goal-title',required:true}"/>
 <label for="goal-criterion">完成标准</label><a-textarea v-model="form.completion_criterion" :textarea-attrs="{id:'goal-criterion',required:true}"/>
 <label for="goal-kind">进度类型</label><a-select id="goal-kind" aria-label="进度类型" v-model="form.kind" :options="[{value:'qualitative',label:'定性目标'},{value:'quantitative',label:'量化目标'}]"/>
 <template v-if="form.kind==='quantitative'"><label for="goal-target">目标值</label><a-input v-model="form.target_value" :input-attrs="{id:'goal-target',inputmode:'decimal',required:true}"/></template>
 <template v-if="form.period_type==='week'"><label for="goal-month">关联月目标</label><a-select id="goal-month" aria-label="关联月目标" v-model="form.monthly_goal_id" :options="[{value:'',label:'未关联'},...months.map(g=>({value:String(g.id),label:g.title+' · '+g.period}))]"/></template><a-button html-type="submit" type="primary" :loading="busy">保存目标</a-button><a-button :disabled="busy" @click="closeCreate">取消</a-button></form></a-drawer>
 <section class="panel"><div class="spread"><h2>周 / 月目标</h2>
 <a-space wrap><router-link to="/goals/">全部</router-link><router-link to="/goals/week/">周目标</router-link><router-link to="/goals/month/">月目标</router-link></a-space></div>
 <a-empty v-if="!visibleGoals.length" description="暂无目标"/><ul class="goal-list"><li v-for="goal in visibleGoals" :key="goal.id"><router-link :to="'/goals/'+goal.id+'/'">{{goal.title}}</router-link><span>{{goal.period}} · {{goal.progress}}</span></li></ul></section>
 <section class="panel"><h2>AI 目标草稿</h2><p class="muted">仅发送任务名称、状态、周期与指导。备注和附件仅在主动勾选后发送。</p><form @submit.prevent="generate"><label for="draft-model">目标草稿模型</label><a-select id="draft-model" aria-label="目标草稿模型" v-model="ai.model_id" :options="data.models.map(m=>({value:String(m.id),label:m.name}))"/>
 <label for="draft-type">草稿周期类型</label><a-select id="draft-type" aria-label="草稿周期类型" v-model="ai.period_type" @change="ai.period=ai.period_type==='week'?data.periods.current_week:data.periods.current_month" :options="[{value:'week',label:'周目标'},{value:'month',label:'月目标'}]"/><label for="draft-period">草稿周期</label><a-input v-model="ai.period" :input-attrs="{id:'draft-period',required:true}"/><label for="draft-guidance">草拟指导</label><a-textarea v-model="ai.guidance" :textarea-attrs="{id:'draft-guidance'}"/>
 <a-checkbox v-model="ai.include_notes">主动选入备注</a-checkbox><label for="draft-notes">备注</label><a-textarea v-model="ai.notes" :textarea-attrs="{id:'draft-notes'}"/><a-checkbox v-model="ai.include_attachments">主动选入附件</a-checkbox><label for="draft-attachments">附件文字</label><a-textarea v-model="ai.attachment_text" :textarea-attrs="{id:'draft-attachments'}"/><a-button html-type="submit" :disabled="!ai.model_id" :loading="busy">生成目标草稿</a-button></form></section>
 <section v-if="data.draft?.status==='draft'" class="panel" data-testid="goal-draft"><h2>待确认草稿</h2><p>{{data.draft.model_name}} · {{data.draft.period}}</p><h3>{{data.draft.title}}</h3><p>完成标准：{{data.draft.completion_criterion}}</p><p>{{data.draft.kind==='quantitative'?'量化 · 目标值 '+data.draft.target_value:'定性目标'}}</p><h3>将创建的任务</h3><p v-if="!data.draft.proposed_tasks.length">无新增任务</p><ul><li v-for="(task,index) in data.draft.proposed_tasks" :key="index">{{task.title}} · 计划 {{task.planned_date||'未设置'}} · 到期 {{task.due_at||'未设置'}}</li></ul><h3>将修改的任务</h3><p v-if="!data.draft.task_changes.length">无任务变更</p><ul><li v-for="(change,index) in data.draft.task_changes" :key="index">{{data.tasks.find(t=>t.id===change.task_id)?.title||change.task_id}}<span v-if="change.status!==undefined"> · 状态 {{status(change.status)}}</span><span v-if="change.planned_date!==undefined"> · 计划 {{change.planned_date||'清空'}}</span><span v-if="change.due_at!==undefined"> · 到期 {{change.due_at||'清空'}}</span></li></ul><a-space wrap><a-button type="primary" :disabled="busy" @click="confirmOpen=true">确认草稿</a-button><a-button :loading="busy" @click="cancel">取消草稿</a-button></a-space></section>
 <GoalAuditTrail :events="data.audit_events" :busy="busy" @undo="id=>run('goals/undo',{event_id:id},'已退回并记录新日志')"/>
 </div>
 <a-modal v-model:visible="confirmOpen" title="确认目标与全部任务变更" :footer="false"><p>确认后将创建上述目标和新增任务，并应用列出的任务状态、计划执行日及到期时间变更。取消此对话框不会更改正式内容。</p><a-space wrap><a-button type="primary" :loading="busy" @click="confirm">确认并应用全部变更</a-button><a-button :disabled="busy" @click="confirmOpen=false">返回检查</a-button></a-space></a-modal></template>
</template>
<style scoped>
.goal-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.panel{min-width:0;background:white;border:1px solid var(--color-border-2);border-radius:6px;padding:20px;overflow-wrap:anywhere}.panel form{display:grid;gap:10px}.goal-list{padding:0;list-style:none}.goal-list li{display:grid;gap:5px;padding:12px 0;border-bottom:1px solid var(--color-border-2)}.goal-list span{color:var(--color-text-3)}h3{margin-top:20px}@media(max-width:760px){.goal-grid{grid-template-columns:minmax(0,1fr)}.panel{padding:14px}}
.goal-grid{align-items:start}.goal-list a{font-weight:600;color:var(--accent)}
.goal-grid .router-link-exact-active{font-weight:700;text-decoration:underline}
</style>
