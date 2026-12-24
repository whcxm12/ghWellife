<script setup lang="ts">
import {computed,ref} from 'vue'
import {assets,batchTypes,signed,sum,tone,type Review} from './review'
const props=defineProps<{data:Review}>()
const kind=ref('all'), omit=ref(''),stage=ref('all')
const rows=computed(()=>props.data.batches.filter(b=>kind.value==='all'||(kind.value==='add'?b.type!=='first':b.type===kind.value)))
const active=computed(()=>rows.value.filter(b=>b.alias!==omit.value&&(stage.value==='all'||b.open===(stage.value==='open'))))
const positive=computed(()=>active.value.filter(b=>Number(b.p)>0).length)
const result=computed(()=>sum(active.value.map(b=>b.p)))
const groups=computed(()=>props.data.securities.map(s=>{
 const items=active.value.filter(b=>b.alias===s.alias)
 return {s,items,p:sum(items.map(b=>b.p))}
}).filter(o=>o.items.length).sort((a,b)=>Number(a.p)-Number(b.p)))
const ranks=computed(()=>props.data.securities.filter(s=>s.full.p!=null).slice().sort((a,b)=>Number(a.full.p)-Number(b.full.p)))
const worst=computed(()=>ranks.value.find(s=>Number(s.full.p)<0))
const best=computed(()=>ranks.value.slice().reverse().find(s=>Number(s.full.p)>0))
</script>
<template>
<section class="batches">
 <h3>首笔与追加资金贡献</h3>
 <p>截至 {{data.end}} 的完整周期，含交易费用，股息和配售另计。按成交前的剩余含费单位成本区分加仓，低于成本不代表加仓动机。</p>
 <div class="controls">
   <label>批次状态<select v-model="stage"><option value="all">全部状态</option><option value="open">仍持有 · 暂估</option><option value="done">已卖出</option></select></label>
   <label>买入事件<select v-model="kind"><option value="all">全部买入</option><option value="add">所有加仓</option><option v-for="(label,key) in batchTypes" :key="key" :value="key">{{label}}</option></select></label>
   <label v-if="data.securities.length>1">单项对照<select v-model="omit"><option value="">保留全部</option><option v-if="worst" :value="worst.alias">扣除累计最大拖累 {{worst.alias}}</option><option v-if="best" :value="best.alias">扣除累计最大盈利 {{best.alias}}</option></select></label>
 </div>
 <div class="summary" role="status">贡献 <b :class="tone(result)">{{signed(result)}} {{data.unit}}</b>　{{active.length}} 次买入 · {{positive}} 次正贡献 · {{groups.length}} 只证券<br/>
 <small>计入成本 {{sum(active.map(b=>b.cap))?.toFixed(2)??'待核实'}} {{data.unit}} · 按原分母对照，不模拟替代投资。各批次独立取舍。</small></div>
 <p v-if="!groups.length">没有符合条件的买入事件。</p>
 <details v-for="{s,items,p} in groups" :key="s.alias" class="fold">
  <summary>{{s.alias}} {{s.name||assets[s.asset]}} · {{items.length}} 次 · <b :class="tone(p)">{{signed(p)}}</b></summary>
  <div class="batch" v-for="(b,i) in items" :key="i">
   <span>第 {{b.cycle}} 周期 · {{b.day}} {{batchTypes[b.type]}} · {{b.open?'仍持有':'已卖出'}}</span>
   <span>投入 {{b.cap??'待核实'}} {{data.unit}} · 占累计 {{b.share??'—'}}%</span>
   <span v-if="b.gap!=null">相对原成本 {{signed(b.gap)}}% <span v-if="b.prior">（原成本 {{b.prior}} 元）</span></span>
   <strong :class="tone(b.p)">贡献 {{signed(b.p)}}</strong>
  </div>
 </details>
</section>
</template>
