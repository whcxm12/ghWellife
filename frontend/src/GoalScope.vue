<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {useReceipt} from './use-receipt'
import type {Workspace} from './tasks-workspace'
import {request} from './api'
import {basePath} from './main'
import TaskDrawer from './TaskDrawer.vue'
import type {GoalsData,Goal} from './goals'
import {statusLabel} from './tasks'
const props=defineProps<{data:GoalsData;goal:Goal;csrf:string;busy:boolean;checking:boolean}>()
const emit=defineEmits<{save:[fields:Record<string,unknown>];refresh:[]}>()
const increment=ref<number|null>(null),mode=ref('whole'),tasks=ref<number[]>([]),projects=ref<number[]>([])
watch(()=>props.goal,g=>{
 increment.value=g.scope?.increment||null
 mode.value=g.scope?.mode||'whole'
 tasks.value=(g.scope?.tasks||[]).filter(id=>g.available?.includes(id))
 projects.value=(g.scope?.projects||[]).filter(id=>g.covered?.includes(id))
},{immediate:true})
const options=computed(()=>props.data.tasks.filter(t=>props.goal.available?.includes(t.id)))
const targets=computed(()=>props.data.projects.filter(p=>props.goal.covered?.includes(p.id)))
const ws=ref<Workspace>(),current=ref(0),error=ref(''),loading=ref(false),notice=ref('')
const task=computed(()=>ws.value?.tasks.find(t=>t.id===current.value)||null)
const {send,verifying}=useReceipt()
const impact=(id:number)=>props.data.goals.filter(g=>g.included?.includes(id)).map(g=>g.title).join('、')
async function open(id:number){
 if(loading.value)return
 loading.value=true;error.value=''
 try{
  ws.value=await request<Workspace>(basePath,'workspace')
  current.value=id
  if(!task.value)error.value='任务已变化，请重新读取。'
 }catch(e){error.value=(e as Error).message}
 finally{loading.value=false}
}
function refreshed(){
 current.value=0
 emit('refresh')
}
async function complete(){
 const t=task.value
 if(!t||loading.value)return
 const day=ws.value!.date
 const days=t.maintenance?.frequency==='completion_based'?t.maintenance.interval_days:0
 const next=new Date(Date.parse(day)+Number(days)*86400000).toISOString().slice(0,10)
 if(days&&!verifying.value&&!window.confirm('实际完成日 '+day+'，间隔 '+days+' 天，下期到期日 '+next+'。确认完成？'))return
 loading.value=true;error.value=''
 try{
  await send({action:'status',id:t.id,version:t.version,status:'done',confirmed:!!days,
   ...(days?{completion_date:day}:{}),csrf_token:props.csrf})
  notice.value='已完成，关联目标 · '+impact(t.id)
  refreshed()
 }catch(e){error.value=(e as Error).message}
 finally{loading.value=false}
}
</script>
<template>
 <section v-if="goal.whole&&goal.execution" class="scope">
  <h3>本期与整体</h3>
  <p>本期 {{goal.execution.done}} / {{goal.execution.count}} · 整体 {{goal.whole.done}} / {{goal.whole.count}}</p>
  <p v-if="goal.pending?.length">待确认项目成果 · {{targets.filter(p=>goal.pending?.includes(p.id)).map(p=>p.title).join('、')}}</p>
  <label>执行范围<select v-model="mode" :disabled="checking">
   <option value="whole">整体累计</option><option value="increment">本期新增</option><option value="selected">指定任务或子项目</option>
  </select></label>
  <label v-if="mode==='increment'">本期要求新增项数<input type="number" min="1" v-model.number="increment"></label>
  <fieldset v-if="mode==='selected'" :disabled="checking">
   <legend>选择本期范围</legend>
   <label v-for="p in targets" :key="'p'+p.id"><input type="checkbox" v-model="projects" :value="p.id">整个项目 · {{p.title}}</label>
   <label v-for="t in options" :key="'t'+t.id"><input type="checkbox" v-model="tasks" :value="t.id">指定任务 · {{t.title}}</label>
  </fieldset>
  <a-button :loading="busy" :disabled="mode==='increment'&&(!increment||increment<1||!Number.isInteger(increment))" @click="emit('save',{id:goal.id,mode,increment:mode==='increment'?increment:null,ids:mode==='selected'?tasks:[],projects:mode==='selected'?projects:[],work_version:data.work_version})">{{checking?'核实范围':'保存本期范围'}}</a-button>
  <p v-if="notice" role="status">{{notice}}</p>
  <p v-if="error" role="alert">{{error}} <a-button @click="emit('refresh')">重新读取</a-button></p>
  <article v-for="t in options.filter(t=>goal.included?.includes(t.id))" :key="t.id">
   <a-button :disabled="loading||verifying" @click="open(t.id)">{{t.title}}</a-button>
   <p>{{statusLabel[t.status]}} · 影响目标 {{impact(t.id)}}</p>
  </article>
  <TaskDrawer v-if="ws" :task="task" :tags="ws.tags" :goals="ws.goal_names" :projects="ws.projects" :csrf="csrf"
   :allow-complete="!verifying" :loading="loading" :load-error="error" @complete="complete" @saved="refreshed"
   @close="current=0" @refresh="open(current)" @denied="refreshed"/>
  <a-button v-if="verifying" @click="complete">核实任务结果</a-button>
 </section>
</template>
<style scoped>
.scope{min-width:0;overflow-wrap:anywhere}
label{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin:8px 0;min-height:38px}
fieldset{min-width:0;max-height:260px;overflow:auto}select{min-height:40px;max-width:100%;font:inherit}
article{margin:10px 0;border-top:1px solid #dedbe8;padding-top:12px}
article button{white-space:normal;overflow-wrap:anywhere;min-height:40px;height:auto;max-width:100%}
</style>
