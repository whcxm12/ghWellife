<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {statusLabel,type Task} from './tasks'
import type {Workspace} from './tasks-workspace'

const props=defineProps<{data:Workspace}>()
const emit=defineEmits<{open:[task:Task]}>()
const route=useRoute(),router=useRouter()
const groups=[
 {key:'all',label:'全部任务'},{key:'todo',label:'待办'},{key:'in_progress',label:'进行中'},
 {key:'done',label:'已完成'},{key:'overdue',label:'逾期'}
]
const quick=[
 {key:'unfinished',label:'未完成'},{key:'due',label:'到期'},{key:'today',label:'今日到期'},
 {key:'unplanned',label:'未安排'},{key:'conflicts',label:'排期冲突'}
]
const scope=computed(()=>[...groups,...quick].find(item=>item.key===route.query.filter)?.key||'unfinished')
const search=ref('')
watch(()=>route.query.q,q=>{search.value=typeof q==='string'?q:''},{immediate:true})
function filter(key:string,q=search.value){
 void router.replace({query:{...route.query,filter:key==='unfinished'?undefined:key,q:q||undefined,page:undefined}})
}
const matching=computed(()=>{
 const q=search.value.trim().toLowerCase()
 return props.data.tasks.filter(t=>!q||[t.title,t.description].some(v=>v?.toLowerCase().includes(q)))
})
function includes(t:Task,key:string){
 switch(key){
  case 'unfinished': return t.status!=='done'
  case 'all': return true
  case 'overdue': return t.overdue
  case 'due': return !!t.due_at&&t.status!=='done'
  case 'today': return t.due_at?.slice(0,10)===props.data.date&&t.status!=='done'
  case 'unplanned': return !t.planned_date&&t.status!=='done'
  case 'conflicts': return t.schedule_conflict
  default: return t.status===key
 }
}
const totals=computed(()=>groups.map(g=>({...g,count:matching.value.filter(t=>includes(t,g.key)).length})))
const results=computed(()=>matching.value.filter(t=>includes(t,scope.value)).sort((a,b)=>
 Number(a.status==='done')-Number(b.status==='done')||
 (a.due_at||'9999-12-31T23:59').localeCompare(b.due_at||'9999-12-31T23:59')||a.id-b.id))
const pages=computed(()=>Math.max(1,Math.ceil(results.value.length/20)))
const page=computed(()=>Math.min(pages.value,Math.max(1,Math.floor(Number(route.query.page)||1))))
const rows=computed(()=>results.value.slice((page.value-1)*20,page.value*20))
function move(next:number){void router.replace({query:{...route.query,page:next===1?undefined:next}})}
function detail(task:Task){
 void router.push({path:'/tasks/'+task.id+'/',query:{...route.query,from:'tasks'}})
}
</script>

<template>
 <div class="task-metrics" aria-label="任务统计">
  <button v-for="g in totals" :key="g.key" type="button" :aria-label="g.label"
   :aria-pressed="scope===g.key" @click="filter(g.key)">
   <span>{{g.label}}</span><strong :class="{'danger-text':g.key==='overdue'&&g.count}">{{g.count}}</strong>
  </button>
 </div>
 <section class="surface list-panel" aria-label="任务查询">
  <div class="search-line">
   <label for="task-query">搜索任务</label>
   <a-input v-model="search" allow-clear placeholder="名称或说明" :input-attrs="{id:'task-query'}"
    @update:model-value="(value:string)=>filter(scope,value)"/>
   <a-button v-if="search" @click="filter(scope,'')">重置搜索</a-button>
  </div>
  <div class="quick">
   <a-button v-for="g in quick" :key="g.key" :aria-pressed="scope===g.key"
    :type="scope===g.key?'primary':'secondary'" @click="filter(g.key)">{{g.label}}</a-button>
  </div>
 </section>
 <section class="surface list-panel" aria-label="任务结果">
  <div class="panel-heading"><h2>查询结果 · {{results.length}} 项</h2><span class="muted">按到期时间优先</span></div>
  <article v-for="t in rows" :key="t.id" class="workspace-item">
   <div class="record">
    <button class="task-name" @click="emit('open',t)">{{t.title}}</button>
    <div class="meta">
     <span>{{statusLabel[t.status]}}</span>
     <span>{{data.projects.find(p=>p.id===t.project_id)?.title||'未关联项目'}}</span>
     <span>计划 {{t.planned_date||'未安排'}}</span>
     <span v-if="t.due_at" :class="{'danger-text':t.overdue}">{{t.overdue?'已逾期':'到期'}} {{t.due_at.replace('T',' ')}}</span>
     <span v-if="t.schedule_conflict" class="danger-text">排期冲突</span>
    </div>
   </div>
   <a-button @click="detail(t)">任务操作</a-button>
  </article>
  <div v-if="!rows.length" class="empty-state">
   <p>{{data.tasks.length?'没有符合条件的记录':'暂无记录'}}</p>
   <a-button v-if="data.tasks.length" @click="filter('unfinished','')">清除条件</a-button>
   <router-link v-else to="/ideas/">从想法建立任务</router-link>
  </div>
  <div v-if="pages>1" class="quick">
   <a-button :disabled="page<=1" @click="move(page-1)">上一页</a-button>
   <span role="status">第 {{page}} / {{pages}} 页</span>
   <a-button :disabled="page>=pages" @click="move(page+1)">下一页</a-button>
  </div>
 </section>
</template>

<style scoped>
.task-metrics{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;margin-bottom:16px}
.task-metrics button{background:var(--paper);border:1px solid var(--color-border-2);border-radius:10px;text-align:left;padding:16px;color:#60677d;cursor:pointer}
.task-metrics button[aria-pressed=true],.task-metrics button:hover{border-color:#7248ec;background:#f6f3ff}
.task-metrics strong{display:block;margin-top:6px;font-size:26px;font-variant-numeric:tabular-nums}
.task-metrics strong:not(.danger-text){color:#202338}
.list-panel{margin-bottom:16px;min-width:0}
.quick,.search-line,.meta,.workspace-item{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.quick{margin-top:16px;gap:8px}
.search-line .arco-input-wrapper{flex:1;min-width:140px;max-width:400px}
.workspace-item{padding:16px 0;border-bottom:1px solid var(--color-border-2);justify-content:space-between}
.record{flex:1;min-width:0;overflow-wrap:anywhere}
.task-name{font:inherit;font-weight:600;background:none;text-align:left;border:0;padding:0;color:#5734ba;cursor:pointer;max-width:100%;overflow-wrap:anywhere}
.meta{font-size:13px;color:#60677d;margin-top:8px;gap:6px 18px}
@media(max-width:768px){
 .task-metrics{grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
 .task-metrics button{padding:10px;font-size:13px}
 .task-metrics strong{font-size:22px}
 .list-panel{padding:14px}
 .workspace-item{display:grid;grid-template-columns:minmax(0,1fr)}
 .workspace-item .arco-btn{justify-self:start}
 .arco-btn,.task-name{min-height:40px}
 .search-line label{width:100%}
}
</style>
