<script setup lang="ts">
import {statusLabel} from './tasks'
import GoalWork from './GoalWork.vue'
import {emptyWork,workCount} from './goals'
import GoalCycle from './GoalCycle.vue'
import GoalScope from './GoalScope.vue'
import GoalList from './GoalList.vue'
import {kinds,period,preference,parents,remember} from './period'
import {useReceipt} from './use-receipt'
import GoalAuditTrail from "./GoalAuditTrail.vue"
import {computed,onMounted,onUnmounted,ref,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {loadGoals,goalAction,type GoalsData,type Goal} from './goals'
import {basePath} from './main'
const props=defineProps<{csrf:string}>(),route=useRoute(),router=useRouter()
const data=ref<GoalsData|null>(null),error=ref(''),notice=ref(''),busy=ref(false)
const blankIndicator=()=>({unit:'',direction:'minimum',baseline:'',increment:'',source:'record',actual:''})
const indicator=ref(blankIndicator()),pendingAction=ref('')
const baselineNeeded=computed(()=>indicator.value.direction==='reduce'||(indicator.value.direction==='minimum'&&!!indicator.value.increment))
const directions:Record<string,string>={minimum:'至少达到',reduce:'降低至',limit:'不超过'}
const form=ref({period_type:'week',period:'',title:'',completion_criterion:'',kind:'qualitative',target_value:'',parent_goal_id:null as number|null})
const ai=ref({mode:'goal',source:0,period_type:'week',period:'',guidance:'',include_notes:false,notes:'',include_attachments:false,attachment_text:'',model_id:''})
const parentId=ref<number|null>(null)
const work=ref(emptyWork()),addition=ref(emptyWork())
watch(()=>route.path,()=>{addition.value=emptyWork()})
async function addWork(){
 if(!selected.value||!data.value)return
 const result=await run('goal-work',{id:selected.value.id,work:addition.value,work_version:data.value.work_version},'已关联，目标与事项已更新')
 if(result)addition.value=emptyWork()
}
const {send,verifying}=useReceipt()
const guard=router.beforeEach(()=>!verifying.value&&!busy.value)
onUnmounted(guard)
const kind=ref(preference()),day=ref(''),createDay=ref('')
const child=computed(()=>period(form.value.period_type,createDay.value||data.value!.periods.current_day))
const creating=ref(false)
watch(()=>route.fullPath,()=>{
 creating.value=['#create-day-title','#create-month-title','#create-week-title'].includes(route.hash)
},{immediate:true})
function resetCreate(){
 work.value=emptyWork()
 indicator.value=blankIndicator()
 createDay.value=day.value||data.value!.periods.current_day
 Object.assign(form.value,{period_type:kind.value,title:'',completion_criterion:'',kind:'qualitative',target_value:'',parent_goal_id:null})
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

const status=(value:string)=>(statusLabel[value]||value)
function setProgress(goal?:Goal){parentId.value=goal?.parent_goal_id??null;actual.value=goal?.actual_value||'';achieved.value=goal?.achieved||false}
watch(selected,setProgress)
async function refresh(){data.value=await loadGoals();setProgress(selected.value)}
async function run(action:string,payload:Record<string,unknown>,message:string){
 if(busy.value||!data.value||(verifying.value&&action!==pendingAction.value))return
 busy.value=true;error.value='';notice.value=''
 try{
  pendingAction.value=action
  const result=action==='goals/confirm'?await send({...payload,csrf_token:props.csrf},action):
   action.startsWith('goal-')?await send({action,...payload,csrf_token:props.csrf}):await goalAction(action,payload,props.csrf)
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
function periodChanged(){form.value.parent_goal_id=null}
async function create(){
 if(!createDay.value)return
 const metric=indicator.value
 const extra=form.value.kind==='quantitative'?{indicator:{...metric,increment:metric.direction==='minimum'?metric.increment:''}}:{}
 const selection=workCount(work.value)?{work:work.value,work_version:data.value!.work_version}:{}
 const result=await run('goal-create',{...form.value,...selection,period:child.value.period,...extra},'目标已保存')
 if(result){
 kind.value=form.value.period_type;remember(kind.value);day.value=createDay.value
 creating.value=false
 form.value.title='';form.value.completion_criterion='';form.value.target_value=''
 await router.push('/goals/'+result.goal_id+'/')
}}
async function generate(){await run('goals/draft',{...ai.value},'草稿已生成，尚未改变正式目标或任务')}
async function confirm(){const draft=data.value?.draft;if(!draft)return;const result=await run('goals/confirm',{version:draft.version},'AI 建议确认完成')
 if(result){
  confirmOpen.value=false
  const target=draft.mode==='idea-task'?'tasks':draft.mode==='idea-project'?'projects':'goals'
  await router.push('/'+target+'/'+result.goal_id+'/')
 }}
async function cancel(){const draft=data.value?.draft;if(draft)await run('goals/cancel',{version:draft.version},'草稿已取消，正式目标和任务未变更')}
const titleInput=ref<{focus:()=>void}>()
const loading=ref(true)
function syncPeriod(){
 const legacy=route.hash.match(/^#create-(day|week|month)-title$/)?.[1]||route.path.match(/^\/goals\/(day|week|month)\/$/)?.[1]
 if(legacy)kind.value=legacy
 if(data.value){day.value=day.value||data.value.periods.current_day;resetCreate()}
}
watch(()=>route.fullPath,syncPeriod)
async function loadWorkspace(){
 loading.value=true;error.value=''
 try{await refresh();kind.value=data.value?.goal_defaults?.kind||kind.value;syncPeriod();ai.value.period=data.value!.periods.current_week}
 catch(e){error.value=(e as Error).message}
 finally{loading.value=false}
}
onMounted(loadWorkspace)
</script>
<template>
 <section v-if="missing&&data?.removed_goals.includes(Number(route.path.split('/')[2]))" class="panel"><h1>该目标已删除</h1><router-link to="/tasks/recycle/">前往回收站恢复目标</router-link></section>
 <FrontendResult v-else-if="missing" :status="404"/>
 <template v-else><div class="page-heading"><div><h1>目标管理</h1><p class="muted">按北京时间跟踪日、周、月、季、年目标</p></div><a-space wrap>
  <a-button v-if="route.path!=='/goals/'" @click="router.push('/goals/')">目标总览</a-button>
  <a-button type="primary" :disabled="!data||busy||loading||verifying" @click="error='';resetCreate();creating=true">登记目标</a-button>
 </a-space></div>
 <a-alert v-if="error" type="error" role="alert">{{error}} <a-button v-if="!data" :disabled="loading" size="small" @click="loadWorkspace">重试</a-button></a-alert><a-alert v-if="notice" type="success" role="status">{{notice}}</a-alert>
 <p v-if="loading" role="status">正在读取目标…</p>
 <div v-else-if="data" class="goal-grid">
 <section v-if="selected" class="panel goal-detail"><h2>{{selected.title}}</h2><p>{{kinds[selected.period_type]}}目标 · {{selected.period}}</p><p>完成标准：{{selected.completion_criterion}}</p><p>{{selected.kind==='quantitative'?'量化目标 · 目标值 '+selected.target_value:'定性目标'}} · {{selected.progress}}</p><p>上级目标　<router-link v-if="selected.parent_goal_id" :to="'/goals/'+selected.parent_goal_id+'/'">{{data.goals.find(g=>g.id===selected?.parent_goal_id)?.title||'历史目标 #'+selected.parent_goal_id}}</router-link><span v-else>独立目标</span></p>
 <template v-if="selected.indicator">
  <p>{{directions[selected.indicator.direction]}} {{selected.target_value}} {{selected.indicator.unit}}</p>
  <p v-if="selected.indicator.baseline">起点 {{selected.indicator.baseline}} · {{selected.indicator.registered?'从 '+selected.indicator.registered+' 登记日起算':selected.indicator.from_goal?'沿用上期目标 #'+selected.indicator.from_goal:'手动补录'}}</p>
  <progress v-if="selected.percent!=null" max="100" :value="Math.max(0,Math.min(100,selected.percent))" :aria-label="selected.indicator.direction==='limit'?'使用率':'完成度'"/>
 </template>
 <GoalCycle :goal="selected" :key="selected.id+'-'+data.work_version" :data="data" :busy="busy" :checking="verifying" @save="run"/>
 <template v-if="!selected.snapshot&&!selected.cancelled_at">
 <GoalScope v-if="selected.execution" :key="selected.id" :goal="selected" :data="data" :csrf="csrf" :busy="busy" :checking="verifying" @save="payload=>run('goal-scope',payload,'本期范围已保存')" @refresh="loadWorkspace"/>
 <form v-else @submit.prevent="selected.indicator?run('goal-actual',{id:selected.id,actual_value:String(actual),revision:data.revision},'进度已保存'):run('goals/progress',{id:selected.id,actual_value:String(actual),achieved},'进度已保存')"><h3>登记进度</h3><template v-if="selected.kind==='quantitative'"><label for="goal-actual">实际值</label><a-input :disabled="busy||verifying" v-model="actual" :input-attrs="{id:'goal-actual',inputmode:'decimal',required:true}"/></template><a-checkbox v-else v-model="achieved">确认已达成</a-checkbox><a-button html-type="submit" type="primary" :loading="busy" :disabled="verifying&&pendingAction!=='goal-actual'">{{verifying&&pendingAction==='goal-actual'?'核实保存结果':'保存进度'}}</a-button></form>
 <form @submit.prevent="run('goal-parent',{id:selected.id,parent_goal_id:parentId,revision:data.revision},'上级目标已保存')">
  <label>调整上级<select v-model="parentId" :disabled="busy||verifying"><option :value="null">独立目标</option><option v-for="g in parents(data.goals,selected)" :key="g.id" :value="g.id">{{g.period}} · {{g.title}}</option></select></label>
  <a-button html-type="submit" :loading="busy" :disabled="verifying&&pendingAction!=='goal-parent'">{{verifying&&pendingAction==='goal-parent'?'核实保存结果':'保存上级'}}</a-button></form>
 <h3>关联项目</h3>
 <p v-for="id in selected.project_ids" :key="id"><router-link :to="'/projects/'+id+'/'">{{data.projects.find(p=>p.id===id)?.title||'项目 #'+id}}</router-link></p>
 <form @submit.prevent="addWork"><fieldset class="task-edit" :disabled="busy||verifying">
  <GoalWork :data="data" :csrf="csrf" :goal="selected.id" v-model="addition"/>
 </fieldset><a-button v-if="workCount(addition)" type="primary" html-type="submit" :disabled="busy">{{verifying?'核实关联结果':'确认关联工作'}}</a-button></form>
 <h3>关联任务</h3><ul class="goal-list"><li v-for="{id,task} in linkedTasks" :key="id">
  <template v-if="task"><router-link :to="'/tasks/'+id+'/'">{{task.title}}</router-link><span>{{status(task.status)}}</span></template>
  <span v-else>任务 #{{id}} · 已删除或无法读取</span>
 </li></ul><p v-if="!selected.task_ids.length" class="muted">暂无关联任务</p>
 <form @submit.prevent="taskId && run('goals/link',{id:selected.id,task_id:taskId},'任务已关联')"><label for="goal-task">选择任务</label><a-select id="goal-task" aria-label="选择任务" v-model="taskId" :options="data.tasks.map(t=>({value:t.id,label:t.title+' · '+status(t.status)}))"/><a-button html-type="submit" :disabled="!taskId" :loading="busy">关联任务</a-button></form></template></section>
 <a-drawer :visible="creating" width="min(560px,100vw)" @open="titleInput?.focus()" :mask-closable="false" :esc-to-close="!busy&&!verifying" :closable="!busy&&!verifying" :footer="false" title="登记目标" @cancel="closeCreate">
 <a-alert v-if="error" type="error" role="alert">{{error}}</a-alert><p class="muted">北京时间本周从 {{data.periods.week_start}} 开始</p><form class="task-edit" @submit.prevent="create"><fieldset class="task-edit" :disabled="busy||verifying" :inert="busy||verifying">
 <label for="goal-type">周期类型</label><a-select id="goal-type" aria-label="周期类型" v-model="form.period_type" @change="periodChanged" :options="Object.entries(kinds).map(([value,label])=>({value,label:label+'目标'}))"/>
 <label>周期内日期<input type="date" v-model="createDay" required @change="periodChanged"></label>
 <label>周期<input id="goal-period" readonly :value="child.period"></label>
 <p>{{child.start}} 至 {{child.end}}（北京时间）</p>
 <label>上级目标<select v-model="form.parent_goal_id"><option :value="null">独立目标</option><option v-for="g in parents(data.goals,child)" :key="g.id" :value="g.id">{{g.period}} · {{g.title}}</option></select></label>
 <label for="goal-title">目标名称</label><a-input ref="titleInput" v-model="form.title" :input-attrs="{id:'goal-title',required:true}"/>
 <label for="goal-criterion">完成标准</label><a-textarea v-model="form.completion_criterion" :textarea-attrs="{id:'goal-criterion',required:true}"/>
 <label for="goal-kind">进度类型</label><a-select id="goal-kind" aria-label="进度类型" v-model="form.kind" :options="[{value:'qualitative',label:'定性目标'},{value:'quantitative',label:'量化目标'}]"/>
 <template v-if="form.kind==='quantitative'">
  <label>指标方向<select v-model="indicator.direction"><option v-for="(label,key) in directions" :key="key" :value="key">{{label}}</option></select></label>
  <label>计量单位<input v-model="indicator.unit" required maxlength="60"></label>
  <label for="goal-target">目标值</label><a-input v-model="form.target_value" :input-attrs="{id:'goal-target',inputmode:'decimal',required:true}"/>
  <label v-if="indicator.direction==='minimum'">本期要求新增<input v-model="indicator.increment" inputmode="decimal" placeholder="留空按累计值计算"></label>
  <template v-if="baselineNeeded">
   <label>期初值来源<select v-model="indicator.source">
    <option value="record">沿用上期末有记录的实际值</option><option value="manual">手动补录</option><option value="registration">从登记日起算</option>
   </select></label>
   <small>仅沿用同名、同单位、同方向的唯一上期末记录。缺少依据时请补录或从登记日起算。</small>
   <label v-if="indicator.source==='manual'">期初值<input required v-model="indicator.baseline" inputmode="decimal"></label>
  </template>
  <label>登记时实际值<input v-model="indicator.actual" inputmode="decimal" :required="!!baselineNeeded&&indicator.source==='registration'"></label>
 </template>
 <GoalWork :data="data" :csrf="csrf" v-model="work"/>
 </fieldset><a-button html-type="submit" type="primary" :loading="busy">{{verifying?'核实保存结果':'保存目标'}}</a-button><a-button :disabled="busy||verifying" @click="closeCreate">取消</a-button></form></a-drawer>
 <a-alert v-if="data.goal_defaults?.remind&&data.goals.some(g=>!g.cancelled_at&&g.end===data?.periods.current_day)" type="warning">今日到期目标 · {{data.goals.filter(g=>!g.cancelled_at&&g.end===data?.periods.current_day).map(g=>g.title).join('、')}}</a-alert>
 <GoalList v-model:kind="kind" v-model:day="day" :today="data.periods.current_day" :goals="data.goals"/>
 <section class="panel"><h2>AI 目标草稿</h2><p class="muted">目标建议发送任务名称、状态、项目名称和周期。想法转化只发送所选想法和指导。备注和附件仅在主动勾选后发送。</p><form @submit.prevent="generate"><label for="draft-model">目标草稿模型</label><a-select id="draft-model" aria-label="目标草稿模型" v-model="ai.model_id" :options="data.models.map(m=>({value:String(m.id),label:m.name}))"/>
 <label>建议类型<select v-model="ai.mode" @change="ai.source=0">
 <option value="goal">新建目标</option><option value="breakdown">分解目标</option>
 <option value="idea-task">想法转任务</option><option value="idea-project">想法转项目</option>
 </select></label>
 <label v-if="ai.mode==='breakdown'">选择分解目标<select v-model="ai.source"><option :value="0">请选择</option><option v-for="g in data.goals.filter(g=>!g.snapshot&&!g.cancelled_at)" :key="g.id" :value="g.id">{{g.title}}</option></select></label>
 <label v-else-if="ai.mode!=='goal'">选择转化想法<select v-model="ai.source"><option :value="0">请选择</option><option v-for="i in data.ideas" :key="i.id" :value="i.id">{{i.text}}</option></select></label>
 <template v-if="ai.mode==='goal'"><label for="draft-type">草稿周期类型</label><a-select id="draft-type" aria-label="草稿周期类型" v-model="ai.period_type" @change="ai.period=period(ai.period_type,data.periods.current_day).period" :options="Object.entries(kinds).map(([value,label])=>({value,label:label+'目标'}))"/><label for="draft-period">草稿周期</label><a-input v-model="ai.period" :input-attrs="{id:'draft-period',required:true}"/></template><label for="draft-guidance">草拟指导</label><a-textarea v-model="ai.guidance" :textarea-attrs="{id:'draft-guidance'}"/>
 <a-checkbox v-model="ai.include_notes">主动选入备注</a-checkbox><label for="draft-notes">备注</label><a-textarea v-model="ai.notes" :textarea-attrs="{id:'draft-notes'}"/><a-checkbox v-model="ai.include_attachments">主动选入附件</a-checkbox><label for="draft-attachments">附件文字</label><a-textarea v-model="ai.attachment_text" :textarea-attrs="{id:'draft-attachments'}"/><a-button html-type="submit" :disabled="!ai.model_id||(ai.mode!=='goal'&&!ai.source)||verifying" :loading="busy">生成目标草稿</a-button></form></section>
 <section v-if="data.draft?.status==='draft'" class="panel" data-testid="goal-draft"><h2>待确认草稿</h2><ul><li v-for="(effect,n) in data.draft.effects" :key="n">{{effect}}</li></ul><p>{{data.draft.model_name}} · {{data.draft.period}}</p><h3>{{data.draft.title}}</h3><p>完成标准：{{data.draft.completion_criterion}}</p><p>{{data.draft.kind==='quantitative'?'量化 · 目标值 '+data.draft.target_value:'定性目标'}}</p><h3>将创建的任务</h3><p v-if="!data.draft.proposed_tasks.length">无新增任务</p><ul><li v-for="(task,index) in data.draft.proposed_tasks" :key="index">{{task.title}} · 计划 {{task.planned_date||'未设置'}} · 到期 {{task.due_at||'未设置'}}</li></ul><h3>将修改的任务</h3><p v-if="!data.draft.task_changes.length">无任务变更</p><ul><li v-for="(change,index) in data.draft.task_changes" :key="index">{{data.tasks.find(t=>t.id===change.task_id)?.title||change.task_id}}<span v-if="change.status!==undefined"> · 状态 {{status(change.status)}}</span><span v-if="change.planned_date!==undefined"> · 计划 {{change.planned_date||'清空'}}</span><span v-if="change.due_at!==undefined"> · 到期 {{change.due_at||'清空'}}</span></li></ul><a-space wrap><a-button type="primary" :disabled="busy" @click="confirmOpen=true">确认草稿</a-button><a-button :loading="busy" @click="cancel">取消草稿</a-button></a-space></section>
 <GoalAuditTrail :events="data.audit_events" :busy="busy" @undo="id=>run('goals/undo',{event_id:id},'已退回并记录新日志')"/>
 </div>
 <a-modal v-model:visible="confirmOpen" title="确认目标与全部任务变更" :footer="false"><p>确认后应用下列全部变更。取消此对话框不会更改正式内容。</p><p v-if="error" role="alert">{{error}}</p><ul><li v-for="(effect,n) in data?.draft?.effects" :key="n">{{effect}}</li></ul><a-space wrap><a-button type="primary" :loading="busy" @click="confirm">{{verifying?'核实应用结果':'确认并应用全部变更'}}</a-button><a-button :disabled="busy" @click="confirmOpen=false">返回检查</a-button></a-space></a-modal></template>
</template>
<style scoped>
.goal-detail{grid-column:1/-1}
.goal-detail>form{max-width:640px}
.panel>form+form{margin-top:20px}
.panel>p+form{margin-top:12px}
.panel form>label>select{margin-top:6px}
.task-edit>label>input:not([type=checkbox]),.task-edit>label>select{display:block;width:100%;margin-top:6px;padding:8px;border:1px solid var(--color-border-3);border-radius:6px}
fieldset{border:0;min-width:0;padding:0;margin:0}select,input{max-width:100%;min-width:0;min-height:40px}select{display:block;width:100%}
.goal-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.panel{min-width:0;background:white;border:1px solid var(--color-border-2);border-radius:6px;padding:20px;overflow-wrap:anywhere}.panel form{display:grid;gap:10px}.goal-list{padding:0;list-style:none}.goal-list li{display:grid;gap:5px;padding:12px 0;border-bottom:1px solid var(--color-border-2)}.goal-list span{color:var(--color-text-3)}h3{margin-top:20px}@media(max-width:760px){.goal-grid{grid-template-columns:minmax(0,1fr)}.panel{padding:14px}}
.goal-grid{align-items:start}.goal-list a{font-weight:600;color:var(--accent)}
.goal-grid .router-link-exact-active{font-weight:700;text-decoration:underline}
</style>
