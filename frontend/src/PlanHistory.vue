<script setup lang="ts">
import {onBeforeUnmount,ref,watch} from 'vue'
import {request,RequestError} from './api'
import {basePath} from './main'
import {statusLabel} from './tasks'

interface RecordRow {
 id:number
 title:string|null
 status:string|null
 weight:number|null
 minutes:number|null
 tags:string[]|null
 current:null|{title:string;status:string;deleted:boolean}
}
interface History {
 plan_date:string
 tasks:RecordRow[]
 summary:null|{task_count:number;completed_count:number|null}
}
const props=defineProps<{date:string}>()
const emit=defineEmits<{close:[];denied:[message:string]}>()
const input=ref<HTMLInputElement>()
const day=ref(props.date)
const history=ref<History|null>(null)
const busy=ref(false),error=ref('')
let revision=0
function clear(){
 revision++
 busy.value=false
 error.value=''
 history.value=null
}
watch(day,clear,{flush:'sync'})
onBeforeUnmount(clear)
async function load(){
 clear()
 const version=revision
 busy.value=true
 try{
  const result=await request<History>(basePath,'task-data?date='+encodeURIComponent(day.value))
  if(version===revision)history.value=result
 }catch(e){
  if(version!==revision)return
  if(e instanceof RequestError&&e.accessDenied)emit('denied',e.message)
  else error.value=day.value+' 读取失败，请核对日期后重试。'
 }finally{
  if(version===revision)busy.value=false
 }
}
watch(()=>props.date,date=>{day.value=date;void load()},{immediate:true})
function incomplete(row:RecordRow){
 return [row.title,row.status,row.weight,row.minutes,row.tags].includes(null)
}
</script>

<template>
 <a-modal visible title="历史计划（只读）" :footer="false" @open="input?.focus()" @cancel="emit('close')">
  <form class="task-edit" @submit.prevent="load">
   <label for="history-date">计划日期</label>
   <input id="history-date" ref="input" v-model="day" type="date" required/>
   <a-button html-type="submit" :loading="busy">查看历史计划</a-button>
  </form>
  <p v-if="busy" role="status">正在读取计划…</p>
  <a-alert v-else-if="error" type="error" role="alert">{{error}}</a-alert>
  <section v-else-if="history" class="plan-history" aria-label="当日记录">
   <p v-if="!history.summary" role="status">该日没有已生成计划。</p>
   <p v-else-if="!history.tasks.length" role="status">当日计划中没有任务。</p>
   <template v-else>
    <p role="status">{{history.plan_date}} · {{history.summary.task_count}} 件 ·
     {{history.summary.completed_count===null?'完成数未知':'已完成 '+history.summary.completed_count+' 件'}}
    </p>
    <article v-for="row in history.tasks" :key="row.id">
     <strong>{{row.title||'任务 #'+row.id+' · 名称未知'}}</strong>
     <div v-if="incomplete(row)" class="history-warning">历史数据不完整</div>
     <div>当日状态 · {{row.status?statusLabel[row.status]:'未知'}}</div>
     <div>权重 · {{row.weight??'未知'}}　用时 · {{row.minutes===null?'未知':row.minutes+' 分钟'}}</div>
     <div>标签 · {{row.tags===null?'未知':row.tags.join('、')||'无'}}</div>
     <details v-if="row.current">
      <summary>当前信息</summary>
      <div>{{row.current.title}}</div>
      <div>{{statusLabel[row.current.status]}}{{row.current.deleted?' · 已删除':''}}</div>
     </details>
     <p v-else>当前信息不可用</p>
    </article>
   </template>
  </section>
  <a-button long @click="emit('close')">返回今日计划</a-button>
 </a-modal>
</template>

<style scoped>
.plan-history{line-height:1.75;overflow-wrap:anywhere}
article{border-top:1px solid var(--color-border-2);padding:14px 0}
summary{cursor:pointer;color:#653acd;line-height:40px}
.history-warning{color:#8f5200}
.task-edit{margin-bottom:16px}
</style>
