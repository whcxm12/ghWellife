<script setup lang="ts">
// 今日计划和首页共用任务数据，写入后以重读结果更新列表与详情。
import {ref,computed,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {request,RequestError} from './api'
import {basePath} from './main'
import {type TaskData,type Task,statusLabel} from './tasks'
import TaskDrawer from './TaskDrawer.vue'
import {IconCheckCircle,IconStar,IconCalendar,IconRight,IconCheckSquare,IconCheck} from '@arco-design/web-vue/es/icon'
const props=defineProps<{csrf:string;overview?:boolean}>()
const route=useRoute(),router=useRouter()
const data=ref<TaskData|null>(null),loading=ref(false),error=ref(''),query=ref(''),filter=ref<'all'|'done'|'rocks'>('all'),showDone=ref(false),selected=ref<number|null>(null)
const busy=ref(false),notice=ref(''),confirming=ref<{task:Task;version:string;date:string;interval_days:number;completion_date:string;next_due_date:string}|null>(null)
const settingsOpen=ref(false),settingsError=ref(''),settings=ref({daily_plan_limit:'',big_rock_limit:'',generation_time:''})
const historyOpen=ref(false),historyDate=ref(''),history=ref<TaskData|null>(null),historyError=ref('')
const blocked=computed(()=>busy.value||loading.value||!!error.value)
const pendingRefresh=ref('')
function deny(message:string){
 data.value=null;selected.value=null;history.value=null;confirming.value=null
 historyOpen.value=false;settingsOpen.value=false
 notice.value='';error.value='无权访问任务。'+message
}
function denied(e:unknown){
 if(!(e instanceof RequestError)||!e.accessDenied)return false
 deny(e.message)
 return true
}
async function refresh(){
 if(loading.value)return false
 loading.value=true;error.value='';notice.value=''
 try{
  data.value=await request<TaskData>(basePath,'task-data')
  if(pendingRefresh.value&&!activeTask.value)notice.value=pendingRefresh.value+'，已重新读取实际计划。'
  pendingRefresh.value=''
  return true
 }catch(e){
  if(!denied(e))error.value=(e as Error).message
  return false
 }finally{loading.value=false}
}
async function saved(message:string){
 pendingRefresh.value=message
 await refresh()
}
async function act(task:Task,action:string,confirmed=false){
 if(blocked.value)return
 busy.value=true;error.value='';notice.value=''
 try{const result=await request<{confirmation?:{interval_days:number;completion_date:string;next_due_date:string}}>(basePath,'plan/action',{id:task.id,version:confirmed?confirming.value?.version:task.version,plan_date:confirmed?confirming.value?.date:data.value?.date,action,confirmed,csrf_token:props.csrf})
 if(result.confirmation){confirming.value={task,version:task.version,date:data.value!.date,...result.confirmation};return}
 confirming.value=null;await saved('已保存')
 }catch(e){if(!denied(e))error.value=(e as Error).message;confirming.value=null}finally{busy.value=false}
}
function openSettings(){settingsError.value='';const v=data.value!.settings;settings.value={daily_plan_limit:String(v.daily_plan_limit),big_rock_limit:String(v.big_rock_limit),generation_time:v.generation_time};settingsOpen.value=true}
async function saveSettings(){
 if(blocked.value)return
 busy.value=true;settingsError.value='';try{const result=await request<{settings:TaskData['settings']}>(basePath,'plan/settings',{daily_plan_limit:String(settings.value.daily_plan_limit),big_rock_limit:String(settings.value.big_rock_limit),generation_time:settings.value.generation_time,csrf_token:props.csrf});
 settingsOpen.value=false
 await saved("已保存")
 if(!error.value)notice.value=`已保存：每日 ${result.settings.daily_plan_limit} 件，大石头 ${result.settings.big_rock_limit} 件，北京时间 ${result.settings.generation_time}。已有计划保留手动调整，新计划使用新设置。`
 }catch(e){if(!denied(e))settingsError.value='设置未保存：每日件数至少为 1，大石头件数须在 0 和每日件数之间，时点须有效。输入已保留。'}finally{busy.value=false}}
async function loadHistory(){
 const date=historyDate.value
 historyError.value='';history.value=null
 try{
  const result=await request<TaskData>(basePath,'task-data?date='+encodeURIComponent(date))
  if(historyDate.value===date)history.value=result
 }catch(e){if(historyDate.value===date&&!denied(e))historyError.value=(e as Error).message}
}
function openHistory(date=data.value?.date||''){historyDate.value=date;historyOpen.value=true;void loadHistory()}
async function applyBookmark(){
 if(props.overview){await refresh();return}
 if(!data.value && !await refresh())return
 if(route.path==='/daily-plan/settings/')openSettings()
 if(route.query.focus==='rocks')choose('rocks')
 else if(route.query.focus==='done')choose('done')
 else filter.value='all'
 if(typeof route.query.date==='string')openHistory(route.query.date)
}
watch(()=>route.fullPath,applyBookmark,{immediate:true})
const dateHeading=computed(()=>{
 const date=data.value?.date
 if(!date)return '今天'
 return new Intl.DateTimeFormat('zh-CN',{month:'long',day:'numeric',weekday:'long',timeZone:'Asia/Shanghai'}).format(new Date(date+'T12:00:00+08:00'))
})
const historicalTasks=computed(()=>history.value?.tasks.filter(t=>history.value?.plan?.task_ids.includes(t.id))||[])
const today=computed(()=>data.value?.tasks.filter(t=>data.value?.plan?.task_ids.includes(t.id))||[])
const done=computed(()=>today.value.filter(t=>t.status==='done'))
const rocks=computed(()=>today.value.filter(t=>data.value?.plan?.big_rock_task_ids.includes(t.id)))
const matches=(t:Task)=>!query.value.trim()||[t.title,t.description,data.value?.projects.find(p=>p.id===t.project_id)?.title||''].join(' ').toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())
const results=computed(()=>(filter.value==='done'?done.value:filter.value==='rocks'?rocks.value:today.value).filter(matches))
const pending=computed(()=>results.value.filter(t=>t.status!=='done'))
const completed=computed(()=>results.value.filter(t=>t.status==='done'))
const visibleTasks=computed(()=>[
 ...pending.value,...(props.overview||filter.value!=='all'||showDone.value?completed.value:[])
].slice(0,props.overview&&filter.value==='all'?5:undefined))
const side=computed(()=>[
 {title:'候选任务',tasks:(data.value?.tasks||[]).filter(t=>data.value?.plan?.candidate_task_ids.includes(t.id)&&!data.value?.plan?.manually_removed_task_ids.includes(t.id)&&!t.schedule_conflict).filter(matches)},
 {title:'排期冲突',tasks:(data.value?.tasks||[]).filter(t=>t.schedule_conflict&&t.status!=='done').filter(matches)},
 {title:'已手动移出',tasks:(data.value?.tasks||[]).filter(t=>data.value?.plan?.manually_removed_task_ids.includes(t.id)).filter(matches)}])
const activeTask=computed(()=>data.value?.tasks.find(t=>t.id===selected.value)||null)
function choose(value:'all'|'done'|'rocks'){filter.value=value
 if(value!=='all')showDone.value=true
 const focus=value==='all'?undefined:value
 if(!props.overview&&route.query.focus!==focus)void router.replace({query:{...route.query,focus}})}
</script>
<template>
 <div v-if="overview" class="page-heading">
  <h1>总驾驶舱</h1><span v-if="data" class="muted"><IconCalendar/> {{data.date}} · {{dateHeading.slice(-3)}}</span>
 </div>
 <div v-else class="page-heading today-heading">
  <h1>今日计划</h1>
  <div class="heading-actions">
   <a-button :disabled="!data||blocked" @click="openHistory()"><template #icon><IconCalendar/></template>历史计划</a-button>
   <a-button :disabled="!data||blocked" @click="openSettings">生成设置</a-button>
  </div>
 </div>
 <div v-if="data&&!overview" class="today-date"><IconCalendar aria-hidden="true"/><time :datetime="data.date">{{dateHeading}}</time></div>
 <a-alert v-if="notice" type="success" role="status">{{notice}}</a-alert>
 <a-alert v-if="error&&!activeTask" type="error" role="alert">
  <span v-if="pendingRefresh">{{pendingRefresh}}，请重新加载计划核对结果。</span>
  {{error}} <a-button @click="refresh">重新加载</a-button>
 </a-alert>
 <div v-if="loading&&!activeTask" role="status">正在加载今日计划…</div>
 <div v-if="overview&&!data&&error" class="stack-fallback">
   <div class="summary-grid"><slot name="metrics"/></div>
   <slot name="side"/>
 </div>
 <template v-if="data">
 <div class="summary-grid" :class="overview?'home-metrics':'daily-metrics'">
  <component :is="overview?'router-link':'button'" :to="overview?'/daily-plan/':undefined" class="summary-card"
    :class="{'selected':!overview&&filter==='done'}" :aria-pressed="overview?undefined:filter==='done'" @click="!overview&&choose('done')">
    <a-progress type="circle" :width="48" :percent="data.summary.progress" class="metric-ring"/>
    <span>{{overview?'今日任务':'今日完成'}}</span>
    <strong>{{data.plan?data.summary.completed_count:'—'}} <small v-if="data.plan">/ {{data.summary.task_count}}</small></strong>
    <span class="muted">{{data.plan?'还有 '+(data.summary.task_count-data.summary.completed_count)+' 项待办':'计划尚未生成'}}</span>
  </component>
  <component :is="overview?'router-link':'button'" :to="overview?'/daily-plan/?focus=rocks':undefined" class="summary-card"
    :class="{'selected':!overview&&filter==='rocks'}" :aria-pressed="overview?undefined:filter==='rocks'" @click="!overview&&choose('rocks')">
    <span class="summary-icon rock-icon"><IconStar/></span><span>今日大石头</span>
    <strong>{{data.plan?data.summary.big_rock_count:'—'}} <small>项</small></strong>
    <span class="muted">{{data.plan?'已完成 '+rocks.filter(t=>t.status==='done').length+' 项':'计划尚未生成'}}</span>
  </component>
  <slot v-if="overview" name="metrics"/>
  <button v-else class="summary-card" :class="{'selected':filter==='all'}" :aria-pressed="filter==='all'" @click="choose('all')">
    <span class="summary-icon calendar-icon"><IconCalendar/></span><span>今日安排</span><strong>{{data.plan?data.summary.task_count:'—'}} <small>项</small></strong>
    <span class="muted">{{data.plan?.over_limit?'已超出安排上限':data.plan?'今天的行动清单':'尚未生成今日计划'}}</span>
  </button>
 </div>
 <div v-if="filter!=='all'" class="filter-banner" role="status">正在查看：{{filter==='done'?'今日已完成':'今日大石头'}} · {{results.length}} 项<a-button size="small" @click="choose('all')">清除筛选</a-button></div>
 <a-alert v-if="!data.plan" type="info">
  今天还没有计划。计划于北京时间 {{data.settings.generation_time}} 自动生成。
  <a-button size="small" :disabled="blocked" :loading="loading" @click="refresh">刷新计划</a-button>
 </a-alert>
 <div class="workspace-grid" :class="{'filtered':!overview&&filter!=='all'}">
  <section class="surface today-panel" aria-label="今日任务">
   <div class="panel-heading">
    <div>
     <h2><IconCheckSquare/> {{overview?'今日主要任务':'今日任务'}} <span class="count">{{results.length}}</span></h2>
     <span v-if="data.plan?.over_limit" class="task-over-limit">已超额，仍保留本人安排</span>
    </div>
    <router-link v-if="overview" to="/daily-plan/">今日计划 <IconRight/></router-link>
    <div v-else class="today-search">
     <a-input v-model="query" :input-attrs="{'aria-label':'搜索任务',type:'search',placeholder:'搜索任务、说明或项目'}" allow-clear/>
    </div>
   </div>
   <div class="task-tabs" aria-label="今日任务筛选"><a-button size="small" :type="filter==='all'?'primary':'text'" :aria-pressed="filter==='all'" @click="choose('all')">全部任务</a-button><a-button size="small" :type="filter==='rocks'?'primary':'text'" :aria-pressed="filter==='rocks'" @click="choose('rocks')">大石头</a-button><a-button size="small" :type="filter==='done'?'primary':'text'" :aria-pressed="filter==='done'" @click="choose('done')">已完成</a-button><span class="muted">{{results.length}} 件任务</span></div>
   <div v-if="data.plan&&!results.length" class="empty-state">{{query?'没有匹配的任务，试试其他关键词。':filter==='done'?'今天还没有已完成任务。':filter==='rocks'?'今天没有大石头任务。':'今天没有安排任务。'}}</div>
   <div v-for="task in visibleTasks" :key="task.id" class="task-row" :class="{'completed-row':task.status==='done'}">
    <button class="plan-check" :disabled="blocked||(task.status==='done'&&!task.can_undo)"
      :aria-label="(task.status==='done'?'撤销完成：':'完成：')+task.title"
      :title="task.status==='done'?(task.can_undo?'撤销完成':'不能撤销完成'):'完成'"
      @click="act(task,task.status==='done'?'undo':'complete')">
      <span class="task-marker"><IconCheck v-if="task.status==='done'"/></span>
    </button>
    <div class="task-copy">
     <button class="task-title" :disabled="blocked" @click="selected=task.id">{{task.title}}</button>
     <div class="task-meta">
      <span v-if="data.plan?.big_rock_task_ids.includes(task.id)" class="rock-tag"><IconStar/> 大石头</span>
      <span>{{statusLabel[task.status]}}</span>
      <span v-if="task.project_id">{{data.projects.find(p=>p.id===task.project_id)?.title}}</span>
      <span v-if="task.planned_date&&!overview">计划 {{task.planned_date}}</span>
      <time v-if="task.due_at" :class="{'danger-text':task.overdue}" :datetime="task.due_at">{{task.overdue?'已逾期 · ':''}}到期 {{task.due_at.slice(0,16).replace('T',' ')}}</time>
     </div>
    </div>
    <a-button v-if="!overview" type="text" size="small" :aria-label="'移出：'+task.title" :disabled="blocked" @click="act(task,'remove')">移出</a-button>
    <a-button v-else type="text" size="small" :aria-label="'详情：'+task.title" :disabled="blocked" @click="selected=task.id"><IconRight/></a-button>
   </div>
   <router-link v-if="overview&&filter==='all'" class="all-tasks" to="/daily-plan/">全部 {{today.length}} 项任务 <IconRight/></router-link>
   <button v-if="!overview&&filter==='all'&&completed.length" class="completed-toggle" :aria-expanded="showDone" @click="showDone=!showDone">{{showDone?'收起':'展开'}}已完成任务 · {{completed.length}}</button>
  </section>
  <slot v-if="overview" name="side"/>
  <aside v-else-if="filter==='all'" class="workspace-side" aria-label="其他任务"><section v-for="group in side" :key="group.title" class="surface"><div class="panel-heading"><h2>{{group.title}} <span class="count">{{group.tasks.length}}</span></h2></div><div v-if="!group.tasks.length" class="side-empty">暂无{{group.title}}</div><div v-for="task in group.tasks" :key="task.id" class="task-row"><div class="task-copy"><button class="task-title" :disabled="blocked" @click="selected=task.id">{{task.title}}</button><div class="task-meta"><span>{{statusLabel[task.status]}}</span><span v-if="task.planned_date">计划 {{task.planned_date}}</span></div></div><a-button v-if="task.can_add" size="small" :aria-label="'加入：'+task.title" :disabled="blocked" @click="act(task,'add')">加入</a-button></div></section></aside>
 </div>
 <a-modal :visible="!!confirming" title="确认维护任务完成" :footer="false" :mask-closable="!busy" :esc-to-close="!busy" @cancel="confirming=null">
  <template v-if="confirming"><p>{{confirming.task.title}}</p><p>按实际完成日（北京时间）{{confirming.completion_date}} 加 {{confirming.interval_days}} 天计算，下次到期日为 {{confirming.next_due_date}}。确认时服务端会重新核对日期与版本；这类维护任务不能撤销完成。</p><div class="drawer-actions"><a-button :disabled="busy" @click="confirming=null">取消完成</a-button><a-button type="primary" :loading="busy" @click="act(confirming.task,'complete',true)">确认完成</a-button></div></template>
 </a-modal>
 <a-modal :visible="settingsOpen" title="生成设置" :footer="false" :mask-closable="!busy" :esc-to-close="!busy" @cancel="settingsOpen=false">
  <a-alert v-if="settingsError" type="error" role="alert">{{settingsError}}</a-alert><form class="task-edit" @submit.prevent="saveSettings"><label for="plan-limit">每日件数上限</label><input id="plan-limit" v-model="settings.daily_plan_limit" type="number" required :disabled="busy"/><label for="rock-limit">大石头件数上限</label><input id="rock-limit" v-model="settings.big_rock_limit" type="number" required :disabled="busy"/><label for="plan-time">每日生成时点（北京时间）</label><input id="plan-time" v-model="settings.generation_time" type="time" required :disabled="busy"/><p class="muted">已有计划保留手动调整，新计划使用新设置。</p><div class="drawer-actions"><a-button :disabled="busy" @click="settingsOpen=false">取消设置</a-button><a-button type="primary" html-type="submit" :loading="busy">保存今日计划设置</a-button></div></form>
 </a-modal>
 <a-modal :visible="historyOpen" title="历史计划（只读）" :footer="false" @cancel="historyOpen=false">
  <form class="task-edit" @submit.prevent="loadHistory"><label for="history-date">计划日期</label><input id="history-date" v-model="historyDate" type="date" required/><a-button html-type="submit">查看历史计划</a-button></form><a-alert v-if="historyError" type="error" role="alert">{{historyError}}</a-alert><p class="muted">历史保留当时选择的任务集合；名称和状态沿用当前任务资料，此处不提供编辑或计划动作。</p><template v-if="history"><p>{{history.plan_date}} · {{historicalTasks.length}} 件</p><p v-if="!history.plan">该日没有已生成计划。</p><div v-for="task in historicalTasks" :key="task.id" class="task-row"><div class="task-copy">{{task.title}}<div class="task-meta">当前状态：{{statusLabel[task.status]}}</div></div></div></template>
 </a-modal>
 <TaskDrawer :task="activeTask" :projects="data.projects" :csrf="props.csrf" :loading="loading" :load-error="error"
   @close="selected=null" @saved="saved" @refresh="refresh" @denied="deny"/>
 </template>
</template>
