<script setup lang="ts">
import {useRoute} from 'vue-router'
import {computed,ref,watch} from 'vue'
import {request} from './api'
import {basePath} from './main'
import {statusLabel,type Task} from './tasks'
import type {Correction,Delta} from './tasks-workspace'
const props=defineProps<{task:Task;csrf:string;today:string;records:Correction[]}>()
const emit=defineEmits<{save:[action:string,fields:Record<string,unknown>,after:()=>void]}>()
const day=ref(''),reason=ref(''),ids=ref<number[]>([]),plan=ref(false),error=ref(''),loading=ref(false)
const preview=ref<{plan?:Delta;goals:Correction['goals'];version:string}>()
const route=useRoute()
const requested=computed(()=>String(route.query.correction||''))
watch(requested,value=>{
 if(/^\d{4}-\d{2}-\d{2}$/.test(value)&&value<props.today)day.value=value
},{immediate:true})
const previous=computed(()=>props.records.filter(c=>c.id===props.task.id))
watch(day,()=>{preview.value=undefined;error.value=''})
function diff(d:Delta){
 return [d.before,d.after].map(v=>[statusLabel[v.status]||'状态未知',v.minutes==null?'用时未知':v.minutes+' 分钟',v.progress].filter(Boolean).join(' · ')).join(' → ')
}
async function load(){
 loading.value=true;error.value='';preview.value=undefined;ids.value=[];plan.value=false
 const selected=day.value
 try{
  const result=await request<NonNullable<typeof preview.value>>(basePath,'workspace/action',{
   action:'history-preview',id:props.task.id,day:selected,csrf_token:props.csrf})
  if(day.value===selected)preview.value=result
 }catch(e){error.value=(e as Error).message}
 finally{loading.value=false}
}
function submit(){
 if(!preview.value||!window.confirm('仅更正所选记录，保留原总结和其他周期。确认继续？'))return
 emit('save','history-adjust',{id:props.task.id,day:day.value,ids:ids.value,option:plan.value,reason:reason.value,impact_version:preview.value.version},
  ()=>{preview.value=undefined;reason.value=''})
}
</script>
<template>
 <details class="correction" :open="!!requested&&requested===day">
  <summary>更正历史记录</summary>
  <p>补录后可将实际完成与分日用时更新到已结算记录。未保存快照的旧记录不推算。</p>
  <label>更正日期<input v-model="day" type="date" :disabled="loading"></label>
  <a-button :disabled="!day||day>=today" :loading="loading" @click="load">预览历史差异</a-button>
  <p v-if="error" role="alert">{{error}}</p>
  <form v-if="preview" @submit.prevent="submit">
   <p v-if="!preview.plan&&!preview.goals.length">历史数据不完整，未找到可更正的快照。</p>
   <label v-if="preview.plan"><input type="checkbox" v-model="plan">当日计划 · {{diff(preview.plan)}}</label>
   <label v-for="g in preview.goals" :key="g.id"><input type="checkbox" v-model="ids" :value="g.id">{{g.period}} · {{g.title}} · {{diff(g)}}</label>
   <label>更正原因<textarea required v-model="reason"/></label>
   <a-button html-type="submit" :disabled="!reason.trim()||!plan&&!ids.length">确认更正所选记录</a-button>
  </form>
  <section v-for="c in previous" :key="c.event_id">
   <h4>{{c.day}} · {{c.reason}}</h4>
   <p v-if="c.plan">当日计划 · {{diff(c.plan)}}</p>
   <p v-for="g in c.goals" :key="g.id">{{g.period}} · {{g.title}} · {{diff(g)}}</p>
  </section>
 </details>
</template>
<style scoped>
.correction{overflow-wrap:anywhere;margin:16px 0}label,summary{display:block;margin:12px 0;cursor:pointer}
textarea,input,.arco-btn{max-width:100%;min-height:40px;vertical-align:middle}
</style>
