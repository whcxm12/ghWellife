<script setup lang="ts">
import {useRoute} from 'vue-router'
import {quoteImportDestination} from './stock-query'
import {computed} from 'vue'
import type {Holding} from './stock-types'

const route=useRoute()
const props=defineProps<{holdings:Holding[];knownValue:string;complete:boolean;cutoff:string;day:string}>()
const groups=computed(()=>[
  {title:'已估值',rows:props.holdings.filter(s=>s.market_value!=null)},
  {title:'未估值',rows:props.holdings.filter(s=>s.market_value==null)},
])
</script>
<template>
  <a-card title="持有股">
    <p>{{complete?'持股价值合计':'已估值部分合计'}} <strong>¥{{knownValue}}</strong></p>
    <p v-if="!holdings.length">暂无持有股。</p>
    <template v-for="group in groups" :key="group.title">
      <section v-if="group.rows.length" :aria-label="group.title">
        <h2 v-if="group.title==='未估值'">未估值（{{group.rows.length}}）</h2>
        <div v-for="s in group.rows" :key="s.exchange+s.code">
        <router-link class="position-row"
          :to="{path:'/stock/positions/'+s.exchange+s.code+'/',query:{cutoff:cutoff||undefined}}">
          <span><strong>{{s.name||s.code}}</strong><small>{{s.exchange}} {{s.code}}</small></span>
          <span>{{s.quantity}} 股</span>
          <span>{{s.close!=null?'收盘价 ¥'+s.close:'缺少收盘价'}}<small v-if="s.price_date">价格日期 {{s.price_date}}</small></span>
          <strong>{{s.market_value!=null?'市值 ¥'+s.market_value:'未估值'}}</strong>
        </router-link>
        <router-link v-if="s.market_value==null" :to="quoteImportDestination(s.exchange+s.code,day,route.fullPath)" :aria-label="'为 '+s.exchange+s.code+' 补行情'">补行情</router-link>
        </div>
      </section>
    </template>
  </a-card>
</template>
<style scoped>
.position-row{display:grid;grid-template-columns:1.3fr .75fr 1.2fr 1fr;gap:10px;align-items:center;border-top:1px solid var(--color-border-2);padding:12px 0}
.position-row small{display:block;color:var(--color-text-3)}.position-row strong:first-child{color:rgb(var(--primary-6))}
section h2{margin:18px 0 6px}span,strong{overflow-wrap:anywhere}
@media(max-width:640px){.position-row{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style>
