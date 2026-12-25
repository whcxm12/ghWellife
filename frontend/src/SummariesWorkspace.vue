<script setup lang="ts">
import {useReceipt} from './use-receipt'
import {duration} from './tasks'
// 按实际读到的日期管理总结、草稿与设置。
import {RequestError} from './api'
import GoalAuditTrail from "./GoalAuditTrail.vue"
import {computed,onBeforeUnmount,ref,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import WorkloadPanel from './WorkloadPanel.vue'
import {loadSummary,goalAction,type SummaryData} from './goals'
const props=defineProps<{csrf:string}>(),route=useRoute(),router=useRouter()
const data=ref<SummaryData|null>(null),loading=ref(true),loadError=ref(''),selected=ref(''),content=ref(''),generation=ref(''),model=ref(''),error=ref(''),notice=ref(''),busy=ref(false)
const latest=ref<SummaryData>()
const settingsOpen=ref(false),settingsStale=ref(false)
const draft=ref<{content:string;model_name:string;version:string}|null>(null)
const {send,verifying}=useReceipt()
const savingDraft=ref(false)
const length=computed(()=>Array.from(content.value.replace(/\r\n?/g,'\n')).length)
const requestedDate=computed(()=>route.path.match(/^\/summaries\/(\d{4}-\d{2}-\d{2})\/$/)?.[1]||String(route.query.date||''))
let readVersion=0
let loadedDate:string|null=null
let retryDate={date:'',navigate:false}
const datePending=computed(()=>selected.value!==data.value?.date||!!loadError.value)
const readOnly=computed(()=>busy.value||loading.value||datePending.value||settingsStale.value)

// 拒绝访问时撤下所有旧内容，恢复访问也需先重新读取。
function denied(e:unknown) {
 if(!(e instanceof RequestError)||!e.accessDenied)return false
 data.value=null;loadedDate=null;latest.value=undefined;draft.value=null;content.value='';model.value=''
 settingsOpen.value=false;settingsStale.value=false;notice.value='';generation.value=''
 loadError.value='无权访问每日总结。'+e.message
 return true
}

function applySummary(summary:SummaryData) {
 settingsStale.value=false
 latest.value=undefined;data.value=summary;selected.value=summary.date;content.value=summary.content
 generation.value=summary.generation_time;draft.value=null
}

async function readPage(date:string,navigate=false) {
 const version=++readVersion
 retryDate={date,navigate}
 if(navigate)notice.value=''
 if(date)selected.value=date
 loading.value=true;loadError.value='';error.value=''
 try {
  const summary=await loadSummary(date)
  if(version!==readVersion)return
  applySummary(summary)
  loadedDate=navigate?summary.date:date
  if(navigate)await router.replace('/summaries/'+summary.date+'/')
 } catch(e) {
  if(version===readVersion&&!denied(e)){
   const action=notice.value?'刷新':'读取'
   loadError.value=`${date} 总结${action}失败。${(e as Error).message}`
  }
 } finally {
  if(version===readVersion)loading.value=false
 }
}
watch(requestedDate,date=>{
 notice.value=''
 if(date!==loadedDate){void readPage(date);return}
 // Back/Forward can return here while another date is still loading.
 readVersion+=1
 if(data.value)selected.value=data.value.date
 loading.value=false
 loadError.value=''
},{immediate:true})
onBeforeUnmount(()=>{readVersion+=1})
function keepCurrentDate(){
 if(!data.value||loading.value||busy.value)return
 selected.value=data.value.date
 loadError.value=''
 if(requestedDate.value!==loadedDate){
  loadedDate=data.value.date
  void router.replace('/summaries/'+data.value.date+'/')
 }
}
async function run(action:string,payload:Record<string,unknown>){
 if(readOnly.value||!data.value)return
 const version=readVersion
 busy.value=true;error.value='';notice.value=''
 try{
  const result=action==='summary/save'
   ?await send({...payload,csrf_token:props.csrf},action)
   :await goalAction(action,payload,props.csrf)
  if(version===readVersion)return result
 }catch(e){
  if(version!==readVersion||denied(e))return
  error.value=(e as Error).message
  if(e instanceof RequestError&&e.status===409&&data.value){
   try{
    const fresh=await loadSummary(data.value.date)
    if(version===readVersion)latest.value=fresh
   }catch(failure){if(!denied(failure))error.value+=' 最新稿读取失败。'}
  }
 }
 finally{busy.value=false}
}
async function change(action:string,payload:Record<string,unknown>,message:string){
 const day=data.value!.date
 if(!await run(action,payload))return
 notice.value=message
 data.value=null
 loadedDate=null
 await readPage(day)
}
async function save(){
 savingDraft.value=false
 if(length.value>2000){error.value='总结最多 2000 字，请精简后保存';return}
 await change('summary/save',{date:data.value!.date,content:content.value,summary_version:data.value!.version},'总结已保存，采用本人最后保存的版本')}
async function generate(){const result=await run('summary/draft',{date:data.value!.date,model_id:model.value,summary_version:data.value!.version});if(result)draft.value=result as unknown as {content:string;model_name:string;version:string}}
async function saveDraft(){
 savingDraft.value=true
 if(draft.value)await change('summary/save',{date:data.value!.date,content:draft.value.content,summary_version:draft.value.version},'草稿已确认保存为本人版本')
}
async function cancelDraft(){
 if(!await run('summary/cancel',{date:data.value!.date}))return
 draft.value=null
 notice.value='草稿已取消并记录日志'
 // 取消草稿只改日志，不覆盖同一天未保存的手工输入。
 await reloadSettings()
}
async function undo(id:string){await change('goals/undo',{event_id:id},'已退回并记录新日志')}
async function reloadSettings(){
 const current=data.value
 if(!current||busy.value)return
 busy.value=true
 try{
  const fresh=await loadSummary(current.date)
  if(data.value!==current)return
  current.generation_time=fresh.generation_time
  current.audit_events=fresh.audit_events
  settingsStale.value=false
 }catch(e){if(data.value===current&&!denied(e))settingsStale.value=true}
 finally{busy.value=false}
}
async function settings(){
 const saved=generation.value
 if(!await run('summary/settings',{generation_time:saved})||!data.value)return
 settingsOpen.value=false
 notice.value='自动总结时间已保存'
 data.value.generation_time=saved
 await reloadSettings()
}
</script>
<template>
 <div class="page-heading"><div><h1>每日总结</h1><p class="muted">回顾执行情况，明确下一步</p></div>
 <a-button :disabled="!data||busy||loading||datePending" @click="generation=data!.generation_time;error='';settingsOpen=true">自动总结设置</a-button></div><a-alert v-if="error" type="error" role="alert">{{error}}</a-alert><a-alert v-if="notice" type="success" role="status">{{notice}}</a-alert>
 <a-alert v-if="settingsStale" role="alert" type="warning">设置和日志刷新失败，当前输入已保留。<a-button size="small" :loading="busy" @click="reloadSettings">重试读取设置</a-button></a-alert>
 <p v-if="loading" role="status">正在读取每日总结…</p>
 <a-alert v-if="loadError" type="error" role="alert">{{loadError}} <a-button size="small" @click="readPage(retryDate.date,retryDate.navigate)">重试</a-button></a-alert>
 <div v-if="data && !loading" class="review-grid"><section class="summary-panel"><form @submit.prevent="!busy&&readPage(selected,true)"><label for="summary-date">总结日期</label><a-input :disabled="busy||verifying" v-model="selected" :input-attrs="{id:'summary-date',type:'date',required:true}"/><a-button html-type="submit" :disabled="busy||verifying">查看日期</a-button></form>
 <a-alert v-if="datePending" type="warning" role="status">
   当前内容属于 {{data.date}}。请先查看所选日期，再编辑或保存。
   <a-button size="small" @click="keepCurrentDate">返回 {{data.date}}</a-button>
 </a-alert>
 <a-alert v-if="data.state.status==='pending'" type="warning">总结待补：获准模型均不可用，可直接填写或选模型补写草稿。</a-alert><p v-else-if="data.state.source==='manual'">当前采用本人最后保存的版本。</p><p v-else-if="data.state.source==='ai'">由模型 {{data.state.model_name}} 生成；人工保存后采用本人版本。</p><p v-else-if="data.content">已保留原总结，来源未记录。</p><p v-else>{{data.before_generation?'尚未到总结生成时点。':'总结待补，可直接填写。'}}</p>
 <section aria-label="每日统计">
  <h2>每日统计</h2>
  <p v-if="data.statistics.incomplete">历史数据不完整，仅列出可核实的记录。</p>
  <p>计划 {{data.statistics.planned}} 项 · 计划内完成 {{data.statistics.inside}} · 计划外完成 {{data.statistics.outside}}</p>
  <p>新增 {{data.statistics.added}} · 延期 {{data.statistics.postponed}} · 取消 {{data.statistics.cancelled}} · 逾期 {{data.statistics.late}}</p>
  <h3>日目标</h3>
  <p v-if="!data.statistics.goals.length">暂无记录</p>
  <p v-for="(g,i) in data.statistics.goals" :key="i">{{g}}</p>
  <h3>周月目标与项目进度变化</h3>
  <p v-if="!Object.keys(data.statistics.changes).length">暂无变更记录</p>
  <p v-for="(row,k) in data.statistics.changes" :key="k">{{k}} · {{row.title}} · {{row.start}} → {{row.end}}</p>
  <div v-if="latest"><h3>其他窗口最新稿</h3><p class="draft-content">{{latest.content}}</p>
  <a-button @click="applySummary(latest);error=''">放弃本页输入并采用最新稿</a-button></div>
 <WorkloadPanel :value="data.workload"/>
 </section>
 <details v-if="data.versions.length"><summary>查看旧稿（{{data.versions.length}}）</summary>
  <p v-for="(v,i) in data.versions" :key="i" class="draft-content">{{v}}</p>
 </details>
 <p>当前信息 · 当日实际投入 · {{duration(data.effort_minutes,'未登记或历史数据不完整')}}</p>
 <form @submit.prevent="save"><label for="summary-content">总结内容（最多 2000 字）</label><a-textarea :disabled="readOnly||verifying" v-model="content" :auto-size="{minRows:6,maxRows:14}" :textarea-attrs="{id:'summary-content'}"/><p :class="length>2000 ? 'over' : ''" aria-live="polite">{{length}} / 2000 字</p><a-button html-type="submit" type="primary" :disabled="readOnly||(verifying&&savingDraft)" :loading="busy">{{verifying&&!savingDraft?'核实保存结果':'保存总结'}}</a-button></form></section>
 <section class="summary-panel"><h2>补写草稿</h2><p class="muted">草稿不会自动保存。仅使用本人指定模型及原有最小数据范围。</p><form @submit.prevent="generate"><label for="summary-model">总结草稿模型</label><a-select :disabled="readOnly" id="summary-model" aria-label="总结草稿模型" v-model="model" :options="data.models.map(m=>({value:String(m.id),label:m.name}))"/><a-button html-type="submit" :disabled="!model||readOnly||verifying" :loading="busy">生成总结草稿</a-button></form>
 <div v-if="draft" class="summary-draft"><h3>尚未保存的草稿 · {{draft.model_name}}</h3><p class="draft-content">{{draft.content}}</p><a-space wrap><a-button type="primary" :disabled="readOnly||(verifying&&!savingDraft)" :loading="busy" @click="saveDraft">{{verifying&&savingDraft?'核实草稿保存结果':'确认保存草稿'}}</a-button><a-button :disabled="readOnly||verifying" @click="cancelDraft">取消总结草稿</a-button></a-space></div>
 </section>
 <a-modal v-model:visible="settingsOpen" title="自动总结设置" :footer="false" :mask-closable="false" :closable="!busy" :esc-to-close="!busy">
 <a-alert v-if="error" type="error" role="alert">{{error}}</a-alert><p class="muted">获准模型按既有顺序回退；失败保留待补状态，人工保存内容优先。</p><form class="task-edit" @submit.prevent="settings"><label for="summary-time">每日生成时间（北京时间）</label><a-input :disabled="readOnly" v-model="generation" :input-attrs="{id:'summary-time',type:'time',required:true}"/><a-button html-type="submit" :disabled="readOnly" :loading="busy">保存生成时间</a-button></form></a-modal><GoalAuditTrail :events="data.audit_events" :busy="readOnly" @undo="undo"/></div>
</template>
<style scoped>
.summary-panel>h2:first-child{margin-top:0}
.summary-panel>p+form{margin-top:12px}
.review-grid{display:grid;grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);gap:16px}.summary-panel{min-width:0;background:white;border:1px solid var(--color-border-2);border-radius:6px;padding:20px;overflow-wrap:anywhere}.summary-panel form{display:grid;gap:10px}.summary-panel h2{margin-top:20px}.over{color:rgb(var(--danger-6))}.draft-content{white-space:pre-wrap}.summary-draft{border-top:1px solid var(--color-border-2);margin-top:20px;padding-top:10px}@media(max-width:760px){.review-grid{grid-template-columns:minmax(0,1fr)}.summary-panel{padding:14px}}
.review-grid{align-items:start}.review-grid .summary-panel{border:var(--line);border-radius:var(--radius);padding:var(--panel-pad)}
</style>
