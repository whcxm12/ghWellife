<script setup lang="ts">
import {computed} from 'vue'
import StockImportSteps from './StockImportSteps.vue'
import {recordDestination} from './stock-query'
import {kinds,type Audit} from './stock-types'

const props=defineProps<{audit:Audit[];receiptId:string;today:string}>()
const entries=computed(()=>props.audit.filter(a=>a.operation==='import' && a.after?.import_source?.receipt_id===props.receiptId))
const groups=computed(()=>[
  {label:'成交',rows:entries.value.filter(a=>a.after?.import_source?.sheet==='股票成交')},
  {label:'资金',rows:entries.value.filter(a=>['资金','逆回购'].includes(a.after?.import_source?.sheet||''))},
  {label:'权益',rows:entries.value.filter(a=>['股息','红股'].includes(a.after?.import_source?.sheet||''))},
  {label:'日 K 行情',rows:entries.value.filter(a=>a.object_type==='daily_bar')},
])
function destination(a:Audit) {
  const row=a.after!
  if(a.object_type==='daily_bar')return {path:'/stock/positions/'+row.exchange+row.code+'/',query:{cutoff:row.date}}
  const day=row.occurred_at?.slice(0,10)||''
  return recordDestination(Number(a.object_id),row.kind!,day>props.today?day:undefined)
}
</script>
<template><a-card class="batch-receipt" title="本批入账明细">
  <StockImportSteps v-if="entries.length" :current="4"/>
  <p v-if="entries.length" role="status">本次已导入 {{entries.length}} 行</p>
  <p v-else>未找到此批次的入账记录。</p>
  <section v-for="group in groups.filter(g=>g.rows.length)" :key="group.label" :aria-label="group.label">
    <h2>{{group.label}}（{{group.rows.length}}）</h2>
    <router-link v-for="a in group.rows" :key="String(a.object_id)" :to="destination(a)">
      <strong>{{a.after?.kind?kinds[a.after.kind]+' #'+a.object_id:a.after?.date+' 日 K'}}</strong>
      <span>{{a.after?.occurred_at?.replace('T',' ')}} {{a.after?.name}} {{a.after?.code}}</span>
      <span v-if="a.after?.quantity">{{a.after.quantity}} 股</span><span v-if="a.after?.amount">{{a.after.amount}} 元</span>
      <small>{{a.after?.import_source?.sheet}} 第 {{a.after?.import_source?.row}} 行</small>
    </router-link>
  </section>
  <router-link to="/stock/data/">返回数据管理</router-link>
</a-card></template>
<style scoped>
section{margin-bottom:16px}section h2{font-size:16px}section a{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap;padding:10px 0;border-top:1px solid var(--color-border-2);overflow-wrap:anywhere}small{color:var(--color-text-3)}
</style>
