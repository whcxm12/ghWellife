<script setup lang="ts">
import {onBeforeUnmount,computed, ref, watch} from 'vue'
import {request,downloadWorkbook} from './api'
import {useRoute} from 'vue-router'
import {stockQuery,quoteImportDestination,recordDestination} from './stock-query'
const route=useRoute()
import {basePath} from './main'
const props=defineProps<{revision:unknown;stale:boolean;summary?:boolean;cutoff?:string;csrf?:string}>()
interface Price {key:string;price_date:string|null;close:string|null;quantity:number;cost:string;boundary?:string}
interface Row {key?:string;cycle_id?:number;record_id?:number;kind?:string;label:string;realized:string;opening_unrealized:string;closing_unrealized:string;net_dividend:string;profit:string|null;opening_prices:Price[];closing_prices:Price[];missing_prices:Price[]}
interface Report {anchor:string;start:string;end:string;opening_date:string;formula:string;total:Row;stocks:Row[];cycles:Row[];trades:Row[];repo_net_income:string}
const period=stockQuery('period','month'),anchor=stockQuery('anchor'),start=stockQuery('start'),end=stockQuery('end')
const dimension=stockQuery('dimension','stocks')
function destination(row:Row){
 if(row.record_id && row.kind)return recordDestination(row.record_id,row.kind,report.value?.end)
 return {path:'/stock/positions/'+row.key+'/',query:{cycle:row.cycle_id,cutoff:report.value?.end}}
}
const report=ref<Report|null>(null),error=ref(''),loading=ref(false)
let generation=0
onBeforeUnmount(()=>{generation++})
async function load(){
 const current=++generation
 error.value=''
 const custom=period.value==='custom' && !props.summary
 if(custom && (!start.value||!end.value)){report.value=null;loading.value=false;return}
 loading.value=true
 const query=new URLSearchParams({period:custom||props.summary?'month':period.value,anchor:props.cutoff||anchor.value})
 if(custom){query.set('start',start.value);query.set('end',end.value)}
 try{
   const result=await request<Report>(basePath,'stock/profit?'+query.toString())
   if(current===generation)report.value=result
 }catch(e){if(current===generation){error.value=(e as Error).message;report.value=null}}
 finally{if(current===generation)loading.value=false}
}
watch([period,anchor,start,end,()=>props.revision],load,{immediate:true})
const exporting=ref(false)
async function exportResult(){
 if(props.stale || exporting.value || !report.value || loading.value)return
 exporting.value=true
 try{
   await downloadWorkbook(basePath,'stock/export',{csrf_token:props.csrf,filters:{
     view:'profit',dimension:dimension.value,start:report.value.start,end:report.value.end}})
 }catch(e){error.value=(e as Error).message}finally{exporting.value=false}
}
function missingQuotes(row:Row) {
 const quotes=new Map<string,Price>()
 for(const price of row.missing_prices)quotes.set(price.key+price.boundary,price)
 return [...quotes.values()]
}
const rows=computed(()=>{
 const key=dimension.value
 return (key==='stocks'||key==='cycles'||key==='trades')?report.value?.[key]||[]:[]
})
</script>
<template><a-card title="期间盈亏" class="profit"><div v-if="!summary" class="profit-filters"><div><label for="profit-period">期间</label><a-select id="profit-period" aria-label="盈亏期间" v-model="period"><a-option value="month">月</a-option><a-option value="quarter">季</a-option><a-option value="year">年</a-option><a-option value="custom">指定区间</a-option></a-select></div><template v-if="period==='custom'"><label>开始日期<input type="date" v-model="start"/></label><label>结束日期<input type="date" v-model="end"/></label></template><label v-else>期间内日期<input aria-label="盈亏日期" type="date" v-model="anchor"/></label><div><label for="profit-dimension">分析维度</label><a-select id="profit-dimension" aria-label="盈亏维度" v-model="dimension"><a-option value="stocks">股票</a-option><a-option value="cycles">交易周期</a-option><a-option value="trades">逐笔</a-option></a-select></div></div>
<a-alert v-if="error" type="error">{{error}} <a-button @click="load">重试</a-button></a-alert><p v-if="loading" role="status">正在计算期间盈亏…</p>
<template v-else-if="report"><p class="profit-total">{{report.start}} 至 {{report.end}} · 区间股票盈亏 <strong>{{report.total.profit==null?'估值不完整':'¥'+report.total.profit}}</strong></p><details v-if="summary"><summary>计算说明</summary><p>{{report.formula}}</p><p>{{report.total.realized}} ＋ {{report.total.closing_unrealized}} − {{report.total.opening_unrealized}} ＋ {{report.total.net_dividend}} ＝ {{report.total.profit??'估值不完整'}}</p><p>期初 {{report.opening_date}} · 期末 {{report.end}}</p></details><router-link v-if="summary" :to="{path:'/stock/profit/',query:{anchor:cutoff||report.anchor}}">查看盈亏分析</router-link><template v-else><a-button :loading="exporting" :disabled="stale||loading" @click="exportResult">导出本次盈亏分析</a-button><p>账户逆回购期间净收益 ¥{{report.repo_net_income}}（账户单列）</p><p>逐笔按事件贡献汇总：卖出计已实现，剩余买入或红股份额计浮盈变动，股息与后扣税计实收；同一匹配份额只计一次。</p>
<article v-for="r in [report.total,...rows]" :key="r.label" class="profit-row"><h3>{{r.label}} · {{r.profit==null?'估值不完整':'¥'+r.profit}}</h3><router-link v-if="r.key" :to="destination(r)">{{r.record_id?'查看记录':r.cycle_id?'查看交易周期':'查看个股详情'}}</router-link><a-alert v-if="r.missing_prices.length" type="warning"><p v-for="p in missingQuotes(r)" :key="p.key+String(p.boundary)">{{p.key}} {{p.boundary==='opening'?'期初':'期末'}}缺价 · {{p.boundary==='opening'?report.opening_date:report.end}} <router-link :to="quoteImportDestination(p.key,p.boundary==='opening'?report.opening_date:report.end,route.fullPath)">补行情</router-link></p></a-alert><details><summary>计算说明 · {{r.label}}</summary><p>{{report.formula}}</p><p>{{r.realized}} ＋ {{r.closing_unrealized}} − {{r.opening_unrealized}} ＋ {{r.net_dividend}} ＝ {{r.profit??'估值不完整'}} 元</p><p>期初时点 {{report.opening_date}}；期末时点 {{report.end}}。只使用时点或此前最近的不复权收盘价。</p><template v-for="boundary in (['opening_prices','closing_prices'] as const)" :key="boundary"><p>{{boundary==='opening_prices'?'期初':'期末'}}浮盈 = 持股数 × 收盘价 − 剩余成本</p><p v-if="!r[boundary].length">无剩余持仓，浮盈 0.00。</p><p v-for="(p,i) in r[boundary]" :key="i">{{p.key}}：{{p.quantity}} × {{p.close??'缺价'}} − {{p.cost}}，价格日 {{p.price_date??'缺价'}}。</p></template></details></article><p v-if="!rows.length">本期间暂无该维度记录。</p></template></template></a-card></template>
<style scoped>.profit{min-width:0}.profit-filters{display:flex;gap:12px;flex-wrap:wrap}.profit-filters>div,.profit-filters>label{display:grid;gap:6px;min-width:100px;max-width:100%}.profit-filters input{box-sizing:border-box;max-width:100%;padding:7px;background:var(--color-fill-2);border:1px solid var(--color-border-2);color:var(--color-text-1)}.profit-row{padding:10px 0;border-top:1px solid var(--color-border-2);overflow-wrap:anywhere}.profit-row h3{font-size:15px}.profit summary{cursor:pointer;padding:8px 0}.profit details+a{display:inline-block;margin-top:6px;color:var(--accent)}.profit :deep(.arco-card-body){min-width:0}.profit-total{color:var(--quiet);padding:14px;background:var(--canvas);border-radius:8px;overflow-wrap:anywhere}
.profit-total strong{display:block;font-size:24px;color:var(--ink);margin-top:6px}
.profit-filters{align-items:end;row-gap:14px}
.profit-total{line-height:1.6}
.profit-row>a{display:inline-block;color:var(--accent);margin-bottom:6px}
.profit-row h3{margin-top:6px}
</style>
