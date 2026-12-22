<script setup lang="ts">
import {period} from './period'
import {matches,keys,includes,compare} from './task-query'
import {sources,statusLabel} from './tasks'
import {computed,onUnmounted,ref,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import BulkActions from './BulkActions.vue'
import Quadrants from './Quadrants.vue'
import TaskColumns from './TaskColumns.vue'
import {type Task} from './tasks'
import type {Workspace} from './tasks-workspace'

const props=defineProps<{data:Workspace;busy:boolean;csrf:string}>()
const emit=defineEmits<{refresh:[];open:[task:Task];toggle:[task:Task];save:[action:string,fields:Record<string,unknown>,after:()=>void]}>()
const route=useRoute(),router=useRouter()
const groups=[
 {key:'all',label:'全部任务'},{key:'todo',label:'待办'},{key:'in_progress',label:'进行中'},
 {key:'done',label:'已完成'},{key:'overdue',label:'逾期'}
]
const quick=[
 {key:'unfinished',label:'未完成'},{key:'due',label:'到期'},{key:'today',label:'今日到期'},
 {key:'unplanned',label:'未安排'},{key:'conflicts',label:'排期冲突'}
]
const picked=ref<number[]>([])
const savedId=ref(0),name=ref('')
const selected=computed(()=>props.data.task_filters.find(i=>i.id===savedId.value))
const f=ref<Record<string,string>>({})
const week=computed(()=>period(f.value.range||'week',props.data.date))
const scope=computed(()=>f.value.filter||'unfinished')
function apply(input:Record<string,unknown>,update=true){
 f.value=Object.fromEntries(keys.map(k=>[k,typeof input[k]==='string'?input[k]:'']))
 if(update)sync()
}
watch(()=>route.query,q=>{
 if(route.path!=='/tasks/')return
 if(!Object.keys(q).length&&props.data.settings.areas.list.view==='quadrants'){
  const saved=props.data.task_filters.find(i=>i.id===props.data.default_filter)
  void router.replace({query:{...saved?.query,view:'quadrants'}})
  return
 }
 const preset=!Object.keys(q).length&&props.data.task_filters.find(i=>i.id===props.data.default_filter)
 if(preset){savedId.value=preset.id;name.value=preset.name;apply(preset.query)}
 else apply(q,false)
},{immediate:true})
function terms(){
 return {...Object.fromEntries(Object.entries(f.value).filter(([,v])=>v)),filter:scope.value}
}
function sync(){
 if(f.value.range)f.value.start=f.value.end=''
 void router.replace({query:{...terms(),view:route.query.view}})
}
let timer:number
watch(()=>props.data.server_time,now=>{
 clearTimeout(timer)
 const tomorrow=Date.parse(props.data.date+'T00:00:00+08:00')+86400000
 timer=window.setTimeout(()=>emit('refresh'),Math.max(1000,tomorrow-Date.parse(now)+100))
},{immediate:true})
onUnmounted(()=>clearTimeout(timer))
function pick(){
 name.value=selected.value?.name||''
 if(!selected.value)return
 apply(selected.value.query)
 if(selected.value.query.range||selected.value.query.filter==='today')emit('refresh')
}
function filter(key:string){
 f.value.filter=key
 f.value.status=''
 sync()
}
function reset(){picked.value=[];savedId.value=0;name.value='';apply({})}
function manage(operation:string){
 if(operation==='delete'&&!window.confirm('删除这条筛选？任务将保留。'))return
 const create=operation==='save'
 const fields=create?{name:name.value,query:terms()}:{id:savedId.value,name:name.value,operation}
 emit('save',create?'filter-save':'filter-manage',fields,()=>{
  if(create||operation==='delete'){name.value='';savedId.value=0}
 })
}
const matching=computed(()=>props.data.tasks.filter(t=>matches(t,f.value,week.value)))
const totals=computed(()=>groups.map(g=>({...g,count:matching.value.filter(t=>includes(t,g.key,props.data)).length})))
const results=computed(()=>matching.value.filter(t=>includes(t,scope.value,props.data)).sort((a,b)=>compare(a,b,f.value.sort)))
const pages=computed(()=>Math.max(1,Math.ceil(results.value.length/props.data.settings.areas.list.size)))
const page=computed(()=>Math.min(pages.value,Math.max(1,Math.floor(Number(route.query.page)||1))))
const rows=computed(()=>results.value.slice((page.value-1)*props.data.settings.areas.list.size,page.value*props.data.settings.areas.list.size))
function move(next:number){void router.replace({query:{...route.query,page:next===1?undefined:next}})}
function detail(task:Task){
 void router.push({path:'/tasks/'+task.id+'/',query:{...route.query,from:'tasks',via:'row'}})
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
   <a-input v-model="f.q" allow-clear placeholder="名称或说明" :input-attrs="{id:'task-query'}"
    @update:model-value="(value:string)=>{f.q=value;sync()}"/>
   <a-button v-if="f.q" @click="f.q='';sync()">重置搜索</a-button>
  </div>
  <div class="quick">
   <a-button v-for="g in quick" :key="g.key" :aria-pressed="scope===g.key"
    :type="scope===g.key?'primary':'secondary'" @click="filter(g.key)">{{g.label}}</a-button>
   <a-button @click="reset">重置筛选</a-button>
  </div>
  <details :open="keys.some(k=>!['q','sort','filter'].includes(k)&&f[k])">
   <summary>组合查询与我的筛选</summary>
   <div class="filters">
    <label>项目范围<select v-model="f.relation" @change="sync"><option value="">所属或关联</option><option value="owner">仅所属</option><option value="linked">仅关联</option></select></label>
    <label>筛选项目<select v-model="f.project" @change="sync"><option value="">全部项目</option><option v-for="p in data.projects" :value="String(p.id)" :key="p.id">{{p.title}}</option></select></label>
    <label>筛选状态<select v-model="f.status" @change="f.filter='all';sync()"><option value="">不限</option><option v-for="(v,k) in statusLabel" :key="k" :value="k">{{v}}</option></select></label>
    <label>筛选标签<select v-model="f.tag" @change="sync"><option value="">不限</option><option v-for="t in data.tags" :key="t.id" :value="String(t.id)">{{t.name}}</option></select></label>
    <label>目标<select v-model="f.goal" @change="sync"><option value="">不限</option><option v-for="(v,k) in data.goal_names" :key="k" :value="String(k)">{{v}}</option></select></label>
    <label>到期区间<select v-model="f.range" @change="sync"><option value="">不限或自定</option><option value="day">今天</option><option value="week">本周</option><option value="month">本月</option></select></label>
    <template v-if="!f.range">
     <label>到期开始<input type="date" v-model="f.start" @change="sync"></label>
     <label>到期结束<input type="date" v-model="f.end" @change="sync"></label>
    </template>
    <p v-else>{{week.start}} 至 {{week.end}}</p>
    <label>计划日<input type="date" v-model="f.planned" @change="sync"></label>
    <label v-for="(title,k) in {important:'重要性',urgent:'紧急性'}" :key="k">{{title}}<select v-model="f[k]" @change="sync"><option value="">不限</option><option value="yes">是</option><option value="no">否</option></select></label>
    <label>来源<select v-model="f.source" @change="sync"><option value="">不限</option><option v-for="(v,k) in sources" :key="k" :value="k">{{v}}</option></select></label>
   </div>
   <p v-if="f.end&&f.end<f.start" role="alert">到期结束不能早于开始。</p>
   <div class="filters">
    <label>我的筛选<select v-model="savedId" @change="pick"><option :value="0">选择已保存的筛选</option><option v-for="item in data.task_filters" :key="item.id" :value="item.id">{{item.name}}{{item.id===data.default_filter?' · 默认':''}}</option></select></label>
    <label>筛选名称<input v-model="name" maxlength="60"></label>
   </div>
   <div class="quick">
    <a-button :disabled="busy||!name.trim()||!!f.end&&f.end<f.start" @click="manage('save')">保存当前筛选</a-button>
    <template v-if="selected"><a-button :disabled="busy||!name.trim()" @click="manage('rename')">改名</a-button>
     <a-button :disabled="busy" @click="manage('default')">设为默认</a-button>
     <a-button :disabled="busy" @click="manage('delete')">删除筛选</a-button></template>
   </div>
  </details>
 </section>
 <section class="surface list-panel" aria-label="任务结果">
  <div class="panel-heading"><h2>查询结果 · {{results.length}} 项</h2><label>排序 <select v-model="f.sort" @change="sync"><option value="">到期优先</option><option value="name">名称</option><option value="newest">最新建立</option></select></label></div>
  <div class="quick">
   <a-button :aria-pressed="route.query.view!=='quadrants'" @click="router.replace({query:{...route.query,view:'list'}})">列表视图</a-button>
   <a-button :aria-pressed="route.query.view==='quadrants'" @click="router.replace({query:{...route.query,view:'quadrants'}})">四象限</a-button>
  </div>
  <Quadrants :busy="busy" v-if="route.query.view==='quadrants'" :data="data" :rows="results" @toggle="emit('toggle',$event)" @open="emit('open',$event)" @save="(a,f,done)=>emit('save',a,f,done)"/>
  <template v-else>
  <BulkActions v-model="picked" :data="data" :rows="rows" :csrf="csrf" @save="(a,f,done)=>emit('save',a,f,done)"/>
  <TaskColumns v-model:picked="picked" :data="data" :rows="rows" @toggle="emit('toggle',$event)" @open="emit('open',$event)" @detail="detail"/>
  </template>
  <div v-if="!rows.length" class="empty-state">
   <p>{{data.tasks.length?'没有符合条件的记录':'暂无记录'}}</p>
   <a-button v-if="data.tasks.length" @click="reset">清除条件</a-button>
   <router-link v-else to="/ideas/">从想法建立任务</router-link>
  </div>
  <div v-if="pages>1&&route.query.view!=='quadrants'" class="quick">
   <a-button :disabled="page<=1" @click="move(page-1)">上一页</a-button>
   <span role="status">第 {{page}} / {{pages}} 页</span>
   <a-button :disabled="page>=pages" @click="move(page+1)">下一页</a-button>
  </div>
 </section>
</template>

<style scoped>
summary{cursor:pointer;padding:14px 0;color:#5734ba}
.filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(165px,100%),1fr));gap:12px;margin-bottom:16px}
.filters label{display:grid;gap:6px;min-width:0}
input,select{min-width:0;max-width:100%;font:inherit;border:1px solid var(--color-border-3);padding:8px;border-radius:6px;min-height:40px}
.task-metrics{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;margin-bottom:16px}
.task-metrics button{background:var(--paper);border:1px solid var(--color-border-2);border-radius:10px;text-align:left;padding:16px;color:#60677d;cursor:pointer}
.task-metrics button[aria-pressed=true],.task-metrics button:hover{border-color:#7248ec;background:#f6f3ff}
.task-metrics strong{display:block;margin-top:6px;font-size:26px;font-variant-numeric:tabular-nums}
.task-metrics strong:not(.danger-text){color:#202338}
.list-panel{margin-bottom:16px;min-width:0}
.quick,.search-line,.meta,.workspace-item{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.quick{margin-top:16px;gap:8px}
.search-line .arco-input-wrapper{flex:1;min-width:140px;max-width:400px}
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
