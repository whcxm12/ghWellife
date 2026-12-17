<script setup lang="ts">
import {computed,ref} from 'vue'
import {request} from './api'
import {basePath} from './main'
interface Bar {exchange:string;code:string;name:string;date:string;open:string;high:string;low:string;close:string;volume:number}
const props=defineProps<{csrf:string;bars:Bar[];stockKey:string;mode:"chart"|"watch"}>()
const emit=defineEmits<{saved:[];correct:[id:string]}>()
const error=ref(''),message=ref(''),busy=ref(false)
const exchange=ref('SH'),code=ref(''),name=ref('')
const chart=computed(()=>props.bars.filter(b=>b.exchange+b.code===props.stockKey).slice(-90))
const low=computed(()=>Math.min(...chart.value.map(b=>Number(b.low))))
const high=computed(()=>Math.max(...chart.value.map(b=>Number(b.high))))
const maxVolume=computed(()=>Math.max(1,...chart.value.map(b=>b.volume)))
function y(price:string){return 15+(high.value-Number(price))/Math.max(0.01,high.value-low.value)*140}
async function watch(){error.value='';busy.value=true;try{await request(basePath,'stock/watch',{exchange:exchange.value,code:code.value,name:name.value,csrf_token:props.csrf});message.value='已加入自选；持仓大于零时显示在持有股';emit('saved')}catch(e){error.value=(e as Error).message}finally{busy.value=false}}
</script>
<template><a-card :title="{chart:'日 K 行情',watch:'自选管理'}[mode]" class="market">
 <a-alert v-if="error" type="error" role="alert">{{error}}</a-alert><p v-if="message" role="status">{{message}}</p>
 <details v-if="mode==='watch'"><summary>主动加入自选</summary><form @submit.prevent="watch" class="watch-form"><label>交易所<select v-model="exchange" aria-label="自选交易所"><option>SH</option><option>SZ</option><option>BJ</option></select></label><label>股票代码<a-input v-model="code" aria-label="自选股票代码" :max-length="6"/></label><label>股票名称（可选）<a-input v-model="name" aria-label="自选股票名称"/></label><a-button html-type="submit" :loading="busy">加入自选</a-button></form></details>
 <template v-if="mode==='chart'"><h3>不复权日K与成交量</h3><p v-if="!chart.length">选择有行情的股票后查看；仅导入行情不会自动加入自选。</p><template v-else><p>显示最近 {{chart.length}} 个行情日；截至所选估值日期。</p><svg viewBox="0 0 600 240" role="img" aria-label="日K及成交量图"><g v-for="(b,i) in chart" :key="b.date" :transform="`translate(${15+i*570/chart.length},0)`" :class="Number(b.close)>=Number(b.open)?'rise':'fall'"><title>{{b.date}} 开{{b.open}} 高{{b.high}} 低{{b.low}} 收{{b.close}} 量{{b.volume}}</title><line x1="0" x2="0" :y1="y(b.high)" :y2="y(b.low)"/><rect :x="-Math.min(5,200/chart.length)" :y="Math.min(y(b.open),y(b.close))" :width="Math.min(10,400/chart.length)" :height="Math.max(1,Math.abs(y(b.open)-y(b.close)))"/><rect :x="-Math.min(5,200/chart.length)" :y="225-b.volume/maxVolume*50" :width="Math.min(10,400/chart.length)" :height="Math.max(1,b.volume/maxVolume*50)"/></g></svg><details><summary>查看实际行情数据</summary><p v-for="b in chart" :key="b.date">{{b.date}} · 开 {{b.open}} / 高 {{b.high}} / 低 {{b.low}} / 收 {{b.close}} · 成交量 {{b.volume}} <a-button size="mini" @click="emit('correct',[b.exchange,b.code,b.date].join(':'))">更正行情</a-button></p></details></template></template>
</a-card></template>
<style scoped>.market{margin-top:16px;min-width:0}.market p,.preview{overflow-wrap:anywhere}.market details{margin:12px 0}.market summary{cursor:pointer;padding:8px 0}.market label{display:grid;gap:6px;margin:10px 0;min-width:0}.market input[type=file]{width:100%;max-width:100%}.preview{display:block!important}.watch-form{display:grid;gap:8px}svg{width:100%;height:auto}.rise{fill:#d94848;stroke:#d94848}.fall{fill:#16875c;stroke:#16875c}</style>
