<script setup lang="ts">
import {ref,computed,onMounted,nextTick} from 'vue'
import {request,RequestError} from './api'
import {basePath} from './main'
import {time,label} from './audit-display'
import {statusLabel} from './tasks'
import {operations} from './task-edit'
import {useReceipt} from './use-receipt'
const props=defineProps<{csrf:string}>()
type Entry={id:string;kind:string;object_id:string|number;operation:string;at:string;platform:string;actor:string;fields:string[]}
type Row={kind:string;object_id:string|number;fields:Record<string,{before:unknown;after:unknown}>}
type Detail={creation:boolean;changes:Row[];allowed:boolean;reason:string;version:string}
const kinds:Record<string,string>={task:'任务',project:'项目',idea:'想法',goal:'目标',maintenance_rule:'维护规则',daily_plan:'今日计划',task_tag:'标签',effort:'耗时'}
const actions:Record<string,string>={...operations,tag_save:'保存标签',tag_retire:'停用标签',idea_change:'修改想法',create_idea:'记录想法',create_project:'创建项目',edit_project:'修改项目',goal_action:'变更目标',save_schedule:'保存规则',rule_action:'变更规则',correct_history:'更正历史',include_today:'安排今日任务',day_action:'变更今日安排',scope:'调整范围',lifecycle:'调整目标',carry:'结转目标',work_change:'变更事项'}
const fields:Record<string,string>={
 annual:'年度日期',origin:'起始日',monthly_goal_id:'所属月目标',correction:'历史更正',reason:'更正原因',progress:'进度',
 title:'名称',description:'说明',status:'状态',created_at:'创建时间',deleted_at:'删除时间',completed_at:'完成时间',weight:'权重',source_idea_id:'来源想法',
 project_id:'所属项目',planned_date:'计划日',due_at:'到期时间',estimate_minutes:'预计分钟',value_basis:'价值依据',next_action:'下一步',
 priority_override:'手动象限',immediate_response:'即时响应',tag_ids:'标签',resume_date:'恢复日',completion_note:'完成说明',maintenance_rule_id:'维护规则',
 maintenance_due_date:'原期次',original_rule_id:'原规则',effort:'投入明细',parent_project_id:'上级项目',purpose:'目的',expected_outcome:'预期成果',
 references:'引用项目',task_links:'关联任务',planned_start:'计划开始',planned_end:'计划结束',text:'内容',state:'状态',tasks:'任务',projects:'项目',
 period:'周期',period_type:'周期类型',kind:'类别',completion_criterion:'完成标准',actual_value:'实际值',achieved:'达成',target_value:'目标值',
 parent_goal_id:'上级目标',task_ids:'任务',project_ids:'项目',scope:'范围',cancelled_at:'取消时间',carried_to:'结转目标',stopped:'停止结转',
 frequency:'频率',paused:'暂停',resume_day:'恢复日期',terminated:'终止',due_time:'到期时刻',lead_days:'提前天数',interval_days:'间隔天数',
 next_due_date:'下次到期',first_due_date:'首次到期',weekdays:'星期',month_days:'每月日期',start_date:'起始日',end_date:'结束日',template:'模板',
 skipped:'已跳过',failures:'生成失败',limit_backlog:'限制积压',date:'日期',required_task_ids:'必选任务',big_rock_task_ids:'大石头',
 candidate_task_ids:'候选',manually_removed_task_ids:'手动移出',manual_ids:'手动加入',held_ids:'暂停与等待',limit:'件数上限',big_rock_limit:'大石头上限',
 capacity:'可用时间',name:'名称',color:'颜色',active:'启用',order:'顺序',minutes:'分钟',day:'日期',at:'时间',note:'说明',task_id:'任务',counted:'计入进度'
}
function show(v:unknown):string{
 if(v==null||v==='')return '无'
 if(typeof v==='boolean')return v?'是':'否'
 if(Array.isArray(v))return v.map(show).join('、')||'无'
 if(typeof v==='object')return Object.entries(v).map(([k,n])=>(fields[k]||k)+' '+show(n)).join(' · ')||'无'
 return statusLabel[String(v)]||String(v)
}
const items=ref<Entry[]>([]),busy=ref(false),error=ref(''),notice=ref(''),kind=ref(''),limit=ref(12)
const impact=ref<HTMLElement>()
const selected=ref(''),detail=ref<Detail>(),payload=ref<Record<string,unknown>>()
const {send,verifying}=useReceipt()
const results=computed(()=>items.value.filter(i=>!kind.value||i.kind===kind.value))
function fail(e:unknown){
 if(e instanceof RequestError&&e.accessDenied){items.value=[];detail.value=undefined}
 error.value=(e as Error).message
}
async function load(){
 busy.value=true;error.value='';detail.value=undefined;selected.value=''
 try{items.value=(await request<{items:Entry[]}>(basePath,'workspace/changes')).items}
 catch(e){fail(e)}finally{busy.value=false}
}
async function open(id:string){
 busy.value=true;error.value='';selected.value=id;detail.value=undefined;notice.value=''
 try{
  detail.value=await request<Detail>(basePath,'workspace/changes?event='+id)
  await nextTick()
  impact.value?.focus()
 }
 catch(e){fail(e)}finally{busy.value=false}
}
async function undo(){
 if(!detail.value||busy.value)return
 if(!verifying.value){
  if(!window.confirm('将同时退回下列 '+detail.value.changes.length+' 项变更。确认撤回？'))return
  payload.value={action:'change-undo',event_id:selected.value,change_version:detail.value.version,csrf_token:props.csrf}
 }
 busy.value=true;error.value=''
 try{await send(payload.value!);notice.value='已撤回，已新增撤回记录。';await load()}
 catch(e){fail(e)}finally{busy.value=false}
}
onMounted(load)
</script>
<template>
 <section class="surface ledger" aria-label="业务改动日志">
  <h2>业务改动日志</h2>
  <p v-if="notice" role="status">{{notice}}</p>
  <p v-if="error" role="alert">{{error}}</p>
  <p v-if="busy" role="status">正在核对记录…</p>
  <fieldset :disabled="busy||verifying">
   <div class="ledger-controls">
    <label>记录类型<select v-model="kind" @change="limit=12;detail=undefined"><option value="">全部</option><option v-for="(v,k) in kinds" :key="k" :value="k">{{v}}</option></select></label>
    <a-button @click="load">重新读取日志</a-button>
   </div>
   <p v-if="!results.length&&!busy&&!error">暂无改动记录</p>
   <article v-for="(e,i) in results.slice(0,limit)" :key="e.id+i">
    <strong>{{kinds[e.kind]}} #{{e.object_id}} · {{actions[e.operation]||label(e.operation,'变更')}}</strong>
    <p>{{time(e.at)}} · {{e.actor==='scheduler'?'系统自动执行':label(e.platform)+(e.actor==='ai_confirmed'?' · AI 建议确认':' · 本人')}}</p>
    <p>{{e.fields.map(k=>fields[k]).join('、')}}</p>
    <a-button @click="open(e.id)">核对影响</a-button>
   </article>
   <a-button v-if="results.length>limit" @click="limit+=12">更多记录</a-button>
  </fieldset>
  <section v-if="detail" ref="impact" tabindex="-1" class="impact" aria-label="影响范围">
   <h3>影响范围 · {{detail.changes.length}} 项</h3>
   <div v-for="(row,i) in detail.changes" :key="i">
    <strong>{{kinds[row.kind]}} #{{row.object_id}}</strong>
    <p v-for="(change,k) in row.fields" :key="k">{{fields[k]}} · {{show(change.before)}} → {{show(change.after)}}</p>
   </div>
   <p v-if="detail.creation&&detail.allowed">撤回新建会将事项移入回收站，标签将停用。</p>
   <p v-if="detail.reason">{{detail.reason}}</p>
   <div class="ledger-controls">
    <a-button v-if="detail.allowed" :disabled="busy" @click="undo">{{verifying?'核实撤回结果':'撤回此次变更'}}</a-button>
    <a-button :disabled="busy||verifying" @click="detail=undefined">收起影响</a-button>
   </div>
  </section>
 </section>
</template>
<style scoped>
.ledger{margin-top:18px;min-width:0;overflow-wrap:anywhere}fieldset{border:0;padding:0;min-width:0}
article,.impact{padding:12px 0;border-top:1px solid #ddd}
.ledger-controls,label{display:flex;align-items:center;flex-wrap:wrap;gap:10px}
.ledger-controls{margin:12px 0}
select,.arco-btn{min-height:40px;max-width:100%}
select{color:inherit;background:white;border:var(--line);border-radius:7px;padding:0 12px}
</style>
