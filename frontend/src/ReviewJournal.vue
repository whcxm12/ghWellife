<script setup lang="ts">
import {computed,ref} from 'vue'
import {request,RequestError} from './api'
import {basePath} from './main'
import StockDecision from './StockDecision.vue'
import {blank,limits,operationId,type Receipt,type Review} from './review'
const props=defineProps<{data:Review;csrf:string;confirmDiscard:()=>Promise<boolean>}>()
const emit=defineEmits<{page:[page:number];saved:[];denied:[]}>()
const book=computed(()=>props.data.journal!)
const selected=ref<Receipt>(), form=ref(blank()), busy=ref(false), error=ref(''), initial=ref('')
let operation=''
const dirty=computed(()=>!!selected.value&&initial.value!==JSON.stringify(form.value))
defineExpose({dirty,busy})
async function choose(t?:Receipt){
 if(busy.value||dirty.value&&!await props.confirmDiscard())return
 selected.value=t
 const prev=t?.notes.at(-1)
 form.value=prev?{...blank(),expectation:t?.side==='buy'?prev.expectation||'':'',fresh:t?.addition?prev.fresh||'':'',aligned:t?.addition?prev.aligned||'':'',impact:t?.addition?prev.impact||'':'',intent:prev.intent,basis:prev.basis,invalid:prev.invalid,due:prev.due,budget:prev.budget,reviewed:false}:blank()
 operation=operationId()
 initial.value=JSON.stringify(form.value)
 error.value=''
}
async function save(){
 const row=selected.value
 if(!row||busy.value)return
 busy.value=true
 error.value=''
 try{
  await request(basePath,'stock/decision',{operation,record_id:row.record_id,version:row.version,revision:row.revision,decision:form.value,csrf_token:props.csrf})
  selected.value=undefined
  busy.value=false
  emit('saved')
 }catch(e){
  if(e instanceof RequestError&&e.accessDenied)emit('denied')
  else error.value=e instanceof RequestError?e.message:'未能确认结果，请保留原内容重试或刷新核对。'
 }finally{busy.value=false}
}
</script>
<template>
<h3>决策记录 · 截止日内的成交</h3>
<p>原始理由保留。优先显示待复核记录，后续版本按实际录入时间保存。下方为当前记录状态，包含事后补记，不代表成交前已设计划。</p>
<div class="summary">已记录 {{book.noted}} / {{data.count}} 笔 · 最新为补记 {{book.late}} 笔 · 待复核 {{book.due}} 笔 · 已复核 {{book.complete}} 笔</div>
<div class="item" v-for="t in book.items" :key="t.record_id">
 <div class="toolbar"><strong>{{t.date}}　{{t.alias}} {{data.securities.find(s=>s.alias===t.alias)?.name}} · 第 {{t.cycle}} 周期 · {{t.side==='buy'?'买入':'卖出'}}</strong>
 <a-button :disabled="busy" @click="choose(selected===t?undefined:t)">{{selected===t?'收起':t.version?'查看与补记':'补记决策'}}</a-button></div>
 <p>{{t.source}} · {{t.version}} 个决策版本 <span v-if="t.changed"> · 原成交已更正，请复核</span><span v-if="t.over"> · 超过该记录的计划上限</span><span v-if="t.due"> · 已到复核日</span></p>
 <template v-if="selected===t">
  <p>成交理由（{{t.source}}） · {{t.reason}}</p>
  <p>该周期累计买入 {{t.invested}} 元，含已卖部分。</p>
  <details v-for="n in t.notes" :key="n.version" class="fold">
   <summary>第 {{n.version}} 版 · {{n.recorded.slice(0,16).replace('T',' ')}} · {{n.origin}} · {{n.intent}}</summary>
   <p>依据 · {{n.basis}}</p><p>失效条件 · {{n.invalid||'未记录'}}</p>
   <p v-if="n.expectation">预期 · {{n.expectation}}</p>
   <p v-if="n.fresh||n.impact||n.aligned">空仓仍买 · {{n.fresh||'未回答'}}　可能损失与承受范围 · {{n.impact||'未回答'}}　符合原计划 · {{n.aligned||'未回答'}}</p>
   <p v-if="n.check">录入时核对 · {{n.check.number?'第 '+n.check.number+' 次加仓':'开仓'}} · 累计 {{n.check.after}} 元 · 原计划 {{n.check.budget||'未设'}}（{{limits[n.check.plan]}}）<span v-if="n.check.confirmed"> · 已确认风险</span></p>
   <p>上限 {{n.budget||'未设'}} · 复核日 {{n.due||'未设'}} · {{n.reviewed?'已完成':'未完成'}}</p>
  </details>
  <form @submit.prevent="save"><fieldset :disabled="busy"><legend>新增复盘版本</legend>
   <StockDecision v-model="form" followup :purchase="t.side==='buy'" :addition="t.addition"/>
   <p v-if="form.budget&&Number(t.invested)>Number(form.budget)">累计买入超过这个上限，请核对计划。仍可保存。</p>
   <a-alert v-if="error" type="error" role="alert">{{error}}</a-alert>
   <a-button type="primary" html-type="submit" :loading="busy">保存复盘版本</a-button>
  </fieldset></form>
 </template>
</div>
<div class="controls"><a-button :disabled="book.page<=1||busy" @click="emit('page',book.page-1)">上一页</a-button>第 {{book.page}} 页<a-button :disabled="book.page*12>=data.count||busy" @click="emit('page',book.page+1)">下一页</a-button></div>
</template>
