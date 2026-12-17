<script setup lang="ts">
import GoalAuditTrail from "./GoalAuditTrail.vue"
import {computed,onBeforeUnmount,ref,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {loadSummary,goalAction,type SummaryData} from './goals'
const props=defineProps<{csrf:string}>(),route=useRoute(),router=useRouter()
const data=ref<SummaryData|null>(null),loading=ref(true),loadError=ref(''),selected=ref(''),content=ref(''),generation=ref(''),model=ref(''),error=ref(''),notice=ref(''),busy=ref(false)
const draft=ref<{content:string;model_name:string}|null>(null)
const length=computed(()=>Array.from(content.value.replace(/\r\n?/g,'\n')).length)
const requestedDate=computed(()=>route.path.match(/^\/summaries\/(\d{4}-\d{2}-\d{2})\/$/)?.[1]||String(route.query.date||''))
let readVersion=0
let loadedDate:string|null=null
let retryDate={date:'',navigate:false}

function applySummary(summary:SummaryData) {
 data.value=summary;selected.value=summary.date;content.value=summary.content
 generation.value=summary.generation_time;draft.value=null
}
async function refresh(date=''){applySummary(await loadSummary(date))}

async function readPage(date:string,navigate=false) {
 const version=++readVersion
 retryDate={date,navigate}
 loading.value=true;loadError.value='';error.value=''
 try {
  const summary=await loadSummary(date)
  if(version!==readVersion)return
  applySummary(summary)
  loadedDate=navigate?summary.date:date
  if(navigate)await router.replace('/summaries/'+summary.date+'/')
 } catch(e) {
  if(version===readVersion)loadError.value=(e as Error).message
 } finally {
  if(version===readVersion)loading.value=false
 }
}
watch(requestedDate,date=>{
 if(date!==loadedDate){void readPage(date);return}
 // Back/Forward can return here while another date is still loading.
 readVersion+=1
 loading.value=false
 loadError.value=''
},{immediate:true})
onBeforeUnmount(()=>{readVersion+=1})
async function run(action:string,payload:Record<string,unknown>){busy.value=true;error.value='';notice.value='';try{return await goalAction(action,payload,props.csrf)}catch(e){error.value=(e as Error).message}finally{busy.value=false}}
async function save(){const result=await run('summary/save',{date:data.value!.date,content:content.value});if(result){await refresh(selected.value);notice.value='总结已保存，采用本人最后保存的版本'}}
async function generate(){const result=await run('summary/draft',{date:data.value!.date,model_id:model.value});if(result)draft.value=result as unknown as {content:string;model_name:string}}
async function saveDraft(){if(!draft.value)return;const result=await run('summary/save',{date:data.value!.date,content:draft.value.content});if(result){await refresh(selected.value);notice.value='草稿已确认保存为本人版本'}}
async function cancelDraft(){if(await run('summary/cancel',{date:data.value!.date})){draft.value=null;await refresh(selected.value);notice.value='草稿已取消并记录日志'}}
async function undo(id:string){if(await run('goals/undo',{event_id:id})){await refresh(selected.value);notice.value='已退回并记录新日志'}}
async function settings(){if(await run('summary/settings',{generation_time:generation.value})){await refresh(selected.value);notice.value='自动总结时间已保存'}}
</script>
<template>
 <div class="page-heading"><div><h1>每日总结</h1><p class="muted">回顾执行情况，明确下一步</p></div></div><a-alert v-if="error" type="error" role="alert">{{error}}</a-alert><a-alert v-if="notice" type="success" role="status">{{notice}}</a-alert>
 <p v-if="loading" role="status">正在读取每日总结…</p>
 <a-alert v-if="loadError" type="error" role="alert">{{loadError}} <a-button size="small" @click="readPage(retryDate.date,retryDate.navigate)">重试</a-button></a-alert>
 <div v-if="data && !loading" class="summary-grid"><section class="summary-panel"><form @submit.prevent="readPage(selected,true)"><label for="summary-date">总结日期</label><a-input v-model="selected" :input-attrs="{id:'summary-date',type:'date',required:true}"/><a-button html-type="submit" :disabled="busy">查看日期</a-button></form>
 <a-alert v-if="data.state.status==='pending'" type="warning">总结待补：获准模型均不可用，可直接填写或选模型补写草稿。</a-alert><p v-else-if="data.state.source==='manual'">当前采用本人最后保存的版本。</p><p v-else-if="data.state.source==='ai'">由模型 {{data.state.model_name}} 生成；人工保存后采用本人版本。</p><p v-else>{{data.before_generation?'尚未到总结生成时点。':'总结待补，可直接填写。'}}</p>
 <form @submit.prevent="save"><label for="summary-content">总结内容（最多 200 字）</label><a-textarea v-model="content" :auto-size="{minRows:6,maxRows:14}" :textarea-attrs="{id:'summary-content'}"/><p :class="length>200 ? 'over' : ''" aria-live="polite">{{length}} / 200 字</p><a-button html-type="submit" type="primary" :loading="busy">保存总结</a-button></form></section>
 <section class="summary-panel"><h2>补写草稿</h2><p class="muted">草稿不会自动保存。仅使用本人指定模型及原有最小数据范围。</p><form @submit.prevent="generate"><label for="summary-model">总结草稿模型</label><a-select id="summary-model" aria-label="总结草稿模型" v-model="model" :options="data.models.map(m=>({value:String(m.id),label:m.name}))"/><a-button html-type="submit" :disabled="!model" :loading="busy">生成总结草稿</a-button></form>
 <div v-if="draft" class="summary-draft"><h3>尚未保存的草稿 · {{draft.model_name}}</h3><p class="draft-content">{{draft.content}}</p><a-space wrap><a-button type="primary" :loading="busy" @click="saveDraft">确认保存草稿</a-button><a-button :disabled="busy" @click="cancelDraft">取消总结草稿</a-button></a-space></div>
 <h2>自动总结设置</h2><p class="muted">获准模型按既有顺序回退；失败保留待补状态，人工保存内容优先。</p><form @submit.prevent="settings"><label for="summary-time">每日生成时间（北京时间）</label><a-input v-model="generation" :input-attrs="{id:'summary-time',type:'time',required:true}"/><a-button html-type="submit" :loading="busy">保存生成时间</a-button></form></section><GoalAuditTrail :events="data.audit_events" :busy="busy" @undo="undo"/></div>
</template>
<style scoped>
.summary-grid{display:grid;grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);gap:16px}.summary-panel{min-width:0;background:white;border:1px solid var(--color-border-2);border-radius:6px;padding:20px;overflow-wrap:anywhere}.summary-panel form{display:grid;gap:10px}.summary-panel h2{margin-top:20px}.over{color:rgb(var(--danger-6))}.draft-content{white-space:pre-wrap}.summary-draft{border-top:1px solid var(--color-border-2);margin-top:20px;padding-top:10px}@media(max-width:760px){.summary-grid{grid-template-columns:minmax(0,1fr)}.summary-panel{padding:14px}}
</style>

