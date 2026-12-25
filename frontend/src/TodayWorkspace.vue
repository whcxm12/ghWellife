<script setup lang="ts">
import {duration} from './tasks'
// 今日计划和首页共用任务数据，写入后以重读结果更新列表与详情。
import {ref,computed,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {request,RequestError} from './api'
import {basePath} from './main'
import {type TaskData,type Task,statusLabel} from './tasks'
import {useReceipt} from './use-receipt'
import WorkloadPanel from './WorkloadPanel.vue'
import PlanHistory from './PlanHistory.vue'
import WorkAdvice from './WorkAdvice.vue'
import TaskDrawer from './TaskDrawer.vue'
import {IconCheckCircle,IconStar,IconCalendar,IconRight,IconCheckSquare,IconCheck} from '@arco-design/web-vue/es/icon'
const props=defineProps<{csrf:string;overview?:boolean}>()
const route=useRoute(),router=useRouter()
const data=ref<TaskData|null>(null),loading=ref(false),error=ref(''),query=ref(''),filter=ref<'all'|'done'|'rocks'|'yesterday'>('all'),showDone=ref(false),selected=ref<number|null>(null)
const busy=ref(false),notice=ref(''),confirming=ref<{task:Task;version:string;date:string;interval_days:number;completion_date:string;next_due_date:string}|null>(null)
const settingsOpen=ref(false),settingsError=ref(''),settings=ref({capacity:'',daily_plan_limit:'',big_rock_limit:'',generation_time:''})
const creating=ref(false)
const historyDate=ref<string|null>(null),historyTrigger=ref<{ $el:HTMLButtonElement }>()
const blocked=computed(()=>busy.value||loading.value||!!error.value)
const pendingRefresh=ref('')
function deny(message:string){
 data.value=null;selected.value=null;historyDate.value=null;confirming.value=null
 settingsOpen.value=false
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
const emit=defineEmits<{changed:[]}>()
async function saved(message:string){
 if(props.overview)emit('changed')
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
function openSettings(){settingsError.value='';const v=data.value!.settings;settings.value={capacity:v.capacity?String(v.capacity):'',daily_plan_limit:String(v.daily_plan_limit),big_rock_limit:String(v.big_rock_limit),generation_time:v.generation_time};settingsOpen.value=true}
async function saveSettings(){
 if(blocked.value)return
 busy.value=true;settingsError.value='';try{const result=await request<{settings:TaskData['settings']}>(basePath,'plan/settings',{capacity:settings.value.capacity?Number(settings.value.capacity):null,daily_plan_limit:String(settings.value.daily_plan_limit),big_rock_limit:String(settings.value.big_rock_limit),generation_time:settings.value.generation_time,csrf_token:props.csrf});
 settingsOpen.value=false
 await saved("已保存")
 if(!error.value)notice.value=`已保存：每日 ${result.settings.daily_plan_limit} 件，大石头 ${result.settings.big_rock_limit} 件，北京时间 ${result.settings.generation_time}。已有计划保留手动调整，新计划使用新设置。`
 }catch(e){if(!denied(e))settingsError.value='设置未保存：每日件数至少为 1，大石头件数须在 0 和每日件数之间，时点须有效。输入已保留。'}finally{busy.value=false}}
function closeHistory(){
 historyDate.value=null
 if(route.query.date!==undefined)void router.replace({query:{...route.query,date:undefined}})
 historyTrigger.value?.$el.focus()
}
async function applyBookmark(){
 if(props.overview){await refresh();return}
 if(!data.value && !await refresh())return
 if(route.path==='/daily-plan/settings/')openSettings()
 if(route.query.focus==='rocks')choose('rocks')
 else if(route.query.focus==='yesterday')choose('yesterday')
 else if(route.query.focus==='done')choose('done')
 else filter.value='all'
 historyDate.value=typeof route.query.date==='string'?route.query.date:null
}
watch(()=>route.fullPath,applyBookmark,{immediate:true})
const dateHeading=computed(()=>{
 const date=data.value?.date
 if(!date)return '今天'
 return new Intl.DateTimeFormat('zh-CN',{month:'long',day:'numeric',weekday:'long',timeZone:'Asia/Shanghai'}).format(new Date(date+'T12:00:00+08:00'))
})
function ordered(ids?:number[]){
 const byId=new Map(data.value?.tasks.map(t=>[t.id,t]))
 return (ids||[]).map(i=>byId.get(i)).filter((t):t is Task=>!!t)
}
const today=computed(()=>ordered(data.value?.plan?.task_ids))
const previous=computed(()=>ordered(data.value?.yesterday_ids))
const held=computed(()=>ordered(data.value?.plan?.held_ids))
const {send,verifying}=useReceipt()
const retry=ref<Record<string,unknown>>()
const actionError=ref('')
async function adjust(t?:Task,reschedule=false){
 if(blocked.value)return
 if(t){
  if(reschedule){
   if(!window.confirm('将计划日重排到今天，保持原到期时间？'))return
   retry.value={action:'replan',id:t.id,version:t.version,csrf_token:props.csrf}
  }else{
   if(['waiting','paused','cancelled'].includes(t.status)&&!window.confirm('先恢复为待办，再加入今日计划？'))return
   if(!window.confirm('加入今日计划，保留原计划日与到期时间？'))return
   retry.value={action:'day-action',operation:'join',choice:'keep',id:t.id,version:t.version,csrf_token:props.csrf}
  }
 }
 if(!retry.value)return
 busy.value=true;actionError.value=''
 try{await send(retry.value);retry.value=undefined;await saved('已保存')}
 catch(e){if(!denied(e))actionError.value=(e as Error).message}
 finally{busy.value=false}
}
const done=computed(()=>today.value.filter(t=>t.status==='done'))
const rocks=computed(()=>today.value.filter(t=>data.value?.plan?.big_rock_task_ids.includes(t.id)))
const matches=(t:Task)=>!query.value.trim()||[t.title,t.description,data.value?.projects.find(p=>p.id===t.project_id)?.title||''].join(' ').toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())
const results=computed(()=>(filter.value==='yesterday'?previous.value:filter.value==='done'?done.value:filter.value==='rocks'?rocks.value:today.value).filter(matches))
const pending=computed(()=>results.value.filter(t=>t.status!=='done'))
const completed=computed(()=>results.value.filter(t=>t.status==='done'))
const visibleTasks=computed(()=>[
 ...(props.overview&&filter.value==='all'
  ?[...rocks.value.filter(t=>t.status!=='done'),...pending.value.filter(t=>!rocks.value.includes(t))]
  :pending.value),
 ...(props.overview||filter.value!=='all'||showDone.value?completed.value:[])
].slice(0,props.overview&&filter.value==='all'?5:undefined))
const side=computed(()=>[
 {title:'候选任务',tasks:ordered(data.value?.plan?.candidate_task_ids).filter(t=>!data.value?.plan?.manually_removed_task_ids.includes(t.id)&&!t.schedule_conflict).filter(matches)},
 {title:'排期冲突',tasks:(data.value?.tasks||[]).filter(t=>t.schedule_conflict&&!['done','cancelled'].includes(t.status)).filter(matches)},
 {title:'已手动移出',tasks:(data.value?.tasks||[]).filter(t=>data.value?.plan?.manually_removed_task_ids.includes(t.id)).filter(matches)}])
const activeTask=computed(()=>data.value?.tasks.find(t=>t.id===selected.value)||null)
function choose(value:'all'|'done'|'rocks'|'yesterday'){filter.value=value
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
   <a-button type="primary" :disabled="!data||blocked" @click="creating=true">新建任务</a-button>
   <a-button ref="historyTrigger" :disabled="!data||blocked" @click="historyDate=data?.date??null"><template #icon><IconCalendar/></template>历史计划</a-button>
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
    <a-progress type="circle" :width="48" :percent="data.summary.progress" class="metric-ring">
     <template #text>{{data.summary.progress_percent}}%</template>
    </a-progress>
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
 <router-link v-if="overview" class="work-link" to="/daily-plan/">今日预计 {{data.workload.estimate??'—'}} 分钟 · 实际投入 {{data.workload.actual??'—'}} 分钟 ›</router-link>
 <WorkloadPanel v-else :value="data.workload"/>
 <WorkAdvice :key="data.date" :models="data.advisors" :csrf="csrf"/>
 <div v-if="filter!=='all'" class="filter-banner" role="status">正在查看：{{filter==='done'?'今日已完成':filter==='yesterday'?'昨日未完成':'今日大石头'}} · {{results.length}} 项<a-button size="small" @click="choose('all')">清除筛选</a-button></div>
 <a-alert v-if="!data.plan" type="info">
  今天还没有计划。计划于北京时间 {{data.settings.generation_time}} 自动生成。
  <a-button size="small" :disabled="blocked" :loading="loading" @click="refresh">刷新计划</a-button>
 </a-alert>
 <a-alert v-if="actionError" type="error">{{actionError}} <a-button v-if="verifying" @click="adjust()">核实安排</a-button></a-alert>
 <div class="workspace-grid" :class="{'filtered':!overview&&filter!=='all'}">
  <section class="surface today-panel" aria-label="今日任务">
   <div class="panel-heading">
    <div>
     <h2><IconCheckSquare/> {{overview?'今日主要任务':'今日任务'}} <span class="count">{{results.length}}</span></h2>
     <p v-if="data.plan&&!overview">{{data.plan.capacity?'可用 '+data.plan.capacity+' 分钟':'未设置每日可用时间'}} · {{today.filter(t=>!t.estimate_minutes).length}} 项未估算</p>
     <p v-if="data.plan?.over_time" class="task-over-limit">已超出可用时间，仍保留本人安排</p>
     <span v-if="data.plan?.over_limit" class="task-over-limit">已超额，仍保留本人安排</span>
    </div>
    <router-link v-if="overview" to="/daily-plan/">今日计划 <IconRight/></router-link>
    <div v-else class="today-search">
     <a-input v-model="query" :input-attrs="{'aria-label':'搜索任务',type:'search',placeholder:'搜索任务、说明或项目'}" allow-clear/>
    </div>
   </div>
   <div class="task-tabs" aria-label="今日任务筛选"><a-button size="small" :type="filter==='all'?'primary':'text'" :aria-pressed="filter==='all'" @click="choose('all')">全部任务</a-button><a-button size="small" :type="filter==='rocks'?'primary':'text'" :aria-pressed="filter==='rocks'" @click="choose('rocks')">大石头</a-button><a-button size="small" :type="filter==='done'?'primary':'text'" :aria-pressed="filter==='done'" @click="choose('done')">已完成</a-button><a-button v-if="!overview" :aria-pressed="filter==='yesterday'" size="small" @click="choose('yesterday')">昨日未完成</a-button>
   <a-button v-if="query" size="small" @click="query='';choose('all')">重置查询</a-button><span class="muted">{{results.length}} 件任务</span></div>
   <div v-if="data.plan&&!results.length" class="empty-state">{{query?'没有匹配的任务，试试其他关键词。':filter==='done'?'今天还没有已完成任务。':filter==='yesterday'?'昨日无未完成记录。':filter==='rocks'?'今天没有大石头任务。':'今天没有安排任务。'}}</div>
   <template v-if="filter==='yesterday'">
    <article v-for="t in results" :key="t.id" class="previous">
     <h3>{{t.title}}</h3><p>{{statusLabel[t.status]}} · 到期 {{t.due_at||'未设置'}} {{t.in_plan?' · 已在今日计划':''}}</p>
     <a-button v-if="!t.in_plan" :disabled="blocked||verifying" @click="adjust(t)">加入今日计划</a-button>
     <a-button :disabled="blocked||verifying" @click="adjust(t,true)">重排到今天</a-button>
    </article>
   </template>
   <template v-else>
   <div v-for="task in visibleTasks" :key="task.id" class="task-row" :class="{'completed-row':task.status==='done'}">
    <button class="plan-check" :disabled="blocked||(task.status==='done'&&!task.can_undo)"
      :aria-label="(task.status==='done'?'撤销完成：':'完成：')+task.title"
      :title="task.status==='done'?(task.can_undo?'撤销完成':'不能撤销完成'):'完成'"
      @click="act(task,task.status==='done'?'undo':'complete')">
      <span class="task-marker"><IconCheck v-if="task.status==='done'"/></span>
    </button>
    <div class="task-copy">
     <button class="task-title" :disabled="blocked" @click="selected=task.id">{{task.title}}</button><small>预计 {{duration(task.estimate_minutes,'未估算')}} · 今日 {{duration(task.today_minutes)}}</small><span v-for="tag in data.tags.filter(g=>task.tag_ids.includes(g.id))" :key="tag.id" :style="{borderLeft:'4px solid '+tag.color,paddingLeft:'4px'}">{{tag.name}}</span>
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
   </template>
   <section v-if="!overview&&filter==='all'&&held.length">
    <h3>等待与暂停</h3>
    <p v-for="t in held.filter(matches)" :key="t.id">{{t.title}} · {{statusLabel[t.status]}}
     <a-button :disabled="blocked||verifying" @click="adjust(t)">恢复并加入</a-button>
     <router-link :to="'/tasks/'+t.id+'/'">单独恢复</router-link>
    </p>
   </section>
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
  <a-alert v-if="settingsError" type="error" role="alert">{{settingsError}}</a-alert><form class="task-edit" @submit.prevent="saveSettings"><label for="plan-limit">每日件数上限</label><input id="plan-limit" v-model="settings.daily_plan_limit" type="number" required :disabled="busy"/><label for="rock-limit">大石头件数上限</label><input id="rock-limit" v-model="settings.big_rock_limit" type="number" required :disabled="busy"/><label for="daily-minutes">每日可用分钟（可留空）</label><input id="daily-minutes" v-model="settings.capacity" type="number" min="1" max="1440"/><label for="plan-time">每日生成时点（北京时间）</label><input id="plan-time" v-model="settings.generation_time" type="time" required :disabled="busy"/><p class="muted">已有计划保留手动调整，新计划使用新设置。</p><div class="drawer-actions"><a-button :disabled="busy" @click="settingsOpen=false">取消设置</a-button><a-button type="primary" html-type="submit" :loading="busy">保存今日计划设置</a-button></div></form>
 </a-modal>
 <PlanHistory v-if="historyDate!==null" :date="historyDate" @close="closeHistory" @denied="deny"/>
 <TaskDrawer :defaults="data.task_defaults" :goals="data.goal_names" :tags="data.tags" :create="creating?'today':''" :date="data.date" :task="activeTask" :projects="data.projects" :csrf="props.csrf" :loading="loading" :load-error="error"
   @close="selected=null;creating=false" @saved="saved" @refresh="refresh" @denied="deny"/>
 </template>
</template>
