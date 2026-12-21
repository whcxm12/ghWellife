<script setup lang="ts">
import {recordDestination} from './stock-query'
import {computed} from 'vue'
import {kinds,type RecordItem} from './stock-types'

const props=defineProps<{records:RecordItem[];cutoff:string;day:string;exporting:boolean;stale:boolean}>()
defineEmits<{download:[]}>()
const entries=computed(()=>props.records.filter(r=>r.cash_change!==undefined).reverse())
</script>
<template>
  <a-card title="现金收支明细">
    <div class="heading"><p>截至 {{day}} · 最新在前</p><a-button :disabled="stale" :loading="exporting" @click="$emit('download')">导出现金收支明细</a-button></div>
    <p v-if="!entries.length">暂无影响可用资金的记录。</p>
    <router-link v-for="r in entries" :key="r.id" class="cash-row" :to="recordDestination(r.id,r.kind,cutoff)">
      <span><strong>{{kinds[r.kind]}} #{{r.id}}</strong><small>{{r.occurred_at.replace('T',' ')}} {{r.name||r.code}}</small></span>
      <span>本笔增减 <b>{{r.cash_change!.startsWith('-')?'':'+'}}{{r.cash_change}} 元</b></span>
      <span>变动后余额 <b>{{r.cash_balance}} 元</b></span>
    </router-link>
  </a-card>
</template>
<style scoped>
.heading{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.cash-row{display:grid;grid-template-columns:1.3fr 1fr 1fr;align-items:center;gap:8px;border-top:1px solid var(--color-border-2);padding:12px 0}
small{display:block;color:var(--color-text-3)}strong{color:rgb(var(--primary-6))}span{overflow-wrap:anywhere}
@media(max-width:640px){.cash-row{grid-template-columns:1fr 1fr}.cash-row>span:first-child{grid-column:1/-1}.cash-row b{display:block}}
</style>
