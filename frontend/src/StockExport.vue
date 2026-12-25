<script setup lang="ts">
import {onBeforeUnmount,computed, reactive, ref, watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {request, downloadWorkbook} from './api'
import {stockQuery} from './stock-query'
import {stockLabel} from './stock-types'
import {basePath} from './main'
interface Stock {exchange:string;code:string;name:string;cycles:{id:number;ordinal:number}[]}
interface Filters {stock:string;cycle_id?:number;start:string;end:string;kind:string;cutoff?:string}
interface Report {profit:{profit:string|null;explanation:string};notes:string;formula:string;contributions:{record_id:number;explanation:string;opening_prices_text:string;closing_prices_text:string}[]}
interface View extends Report {record_count:number;daily_bar_count:number}
interface Details extends Report {records:{id:number}[];daily_bars:unknown[]}
const props=defineProps<{csrf:string;stocks:Stock[];stockKey:string;cycleId?:number;cutoff:string;revision:unknown;group?:string;management?:boolean;stale:boolean}>()
const emit=defineEmits<{filtered:[records:unknown[]|null]}>()
const route=useRoute(),router=useRouter()
function resetFilters(){
 const query={...route.query}
 if(props.management)query.view='export'
 for(const key of ['stock','cycle','start','end','kind','record'])delete query[key]
 void router.replace({query})
}
const start=stockQuery('start'),end=stockQuery('end'),choice=stockQuery('kind')
const kind = computed({get:()=>optionsForPage.value.some(o=>o[0]===choice.value)?choice.value:props.group||'',set:(value:string)=>{choice.value=value}})
const view=ref<View|null>(null),error=ref(''),message=ref(''),busy=ref(false),loading=ref(false)
const custom=reactive<Filters>({stock:'',start:'',end:'',kind:''})
const options=[['','全部类型'],['funding','资金流水'],['deposit','仅转入'],['withdrawal','仅转出'],['equity','全部股息与红股'],['trade','股票成交'],['dividend','股息入账'],['tax','实际后扣税'],['bonus','红股入账'],['repo','通用回购逆回购'],['daily_bar','日K行情'],['buy','仅买入'],['sell','仅卖出']]
const optionsForPage=computed(()=>{
 if(props.group==='position')return [['position','全部成交与权益'],...options.filter(([key])=>['trade','buy','sell','equity','dividend','tax','bonus'].includes(key))]
 const groups:Record<string,string[]>={trade:['trade','buy','sell'],funding:['funding','deposit','withdrawal'],equity:['equity','dividend','tax','bonus'],repo:['repo']}
 return props.group?options.filter(o=>groups[props.group!]?.includes(o[0])):options
})
const current=computed<Filters>(()=>({stock:props.stockKey,cycle_id:props.cycleId,start:start.value,end:end.value,kind:kind.value,cutoff:props.cutoff}))
const customStock=computed(()=>props.stocks.find(s=>s.exchange+s.code===custom.stock))
let generation=0
onBeforeUnmount(()=>{generation++})
async function refresh(){const own=++generation;error.value='';message.value='';loading.value=true;view.value=null;emit('filtered',null);try{
 const query=new URLSearchParams();Object.entries(current.value).forEach(([k,v])=>{if(v!==undefined&&v!=='')query.set(k,String(v))})
 if(props.management)query.set('preview','summary')
 const result=await request<View|Details>(basePath,'stock/export-view?'+query.toString())
 if(own!==generation)return
 if('records' in result){
   view.value={...result,record_count:result.records.length,daily_bar_count:result.daily_bars.length}
   emit('filtered',result.records)
 }else view.value=result
 }catch(e){if(own===generation)error.value=(e as Error).message}finally{if(own===generation)loading.value=false}}
watch([current,()=>props.revision],refresh,{immediate:true})
watch(()=>custom.stock,()=>{custom.cycle_id=undefined})
async function download(filters:Filters){if(busy.value)return;busy.value=true;error.value='';message.value='';try{
 await downloadWorkbook(basePath,'stock/export',{filters,csrf_token:props.csrf});message.value='工作簿已下载，导出范围已记入操作追溯。'
 }catch(e){error.value=(e as Error).message}finally{busy.value=false}}
</script>
<template><a-card :title="management?'筛选与 Excel 导出':'筛选条件'" class="stock-export">
<a-alert v-if="error" type="error" role="alert">{{error}}</a-alert><p v-if="message" role="status">{{message}}</p>

<div class="filters"><slot/><label for="export-start">开始日期<input id="export-start" type="date" v-model="start"/></label><label for="export-end">结束日期<input id="export-end" type="date" v-model="end"/></label><label for="export-kind">记录类型<a-select id="export-kind" v-model="kind"><a-option v-for="o in optionsForPage" :key="o[0]" :value="o[0]">{{o[1]}}</a-option></a-select></label>
<a-button @click="resetFilters">重置筛选</a-button>
</div>
<div class="result-tools">
<p v-if="loading" role="status">正在读取筛选结果…</p><template v-if="view"><p>当前结果：{{view.record_count}} 条业务记录<span v-if="management">，{{view.daily_bar_count}} 条行情</span>。区间股票盈亏：¥{{view.profit.profit??'估值不完整'}}</p><p v-if="management">{{view.profit.explanation}}</p><p v-if="!view.record_count&&!view.daily_bar_count">当前没有匹配记录。仍可下载含条件、表头与区间说明的工作簿。</p><details v-if="management"><summary>查看计算说明与价格日期</summary><p>{{view.formula}}</p><p>{{view.notes}}</p><article v-for="r in view.contributions" :key="r.record_id"><p>#{{r.record_id}}：{{r.explanation}}</p><p>期初：{{r.opening_prices_text}}</p><p>期末：{{r.closing_prices_text}}</p></article></details></template>
<a-button :disabled="!view||loading||stale" :loading="busy" @click="download(current)">导出当前筛选结果</a-button></div>
<details v-if="management"><summary>指定另一组范围导出</summary><form @submit.prevent="download(custom)" class="filters">
<label for="export-custom-stock">指定股票<a-select id="export-custom-stock" v-model="custom.stock"><a-option value="">全部股票</a-option><a-option v-for="s in stocks" :key="s.exchange+s.code" :value="s.exchange+s.code">{{stockLabel(s)}}</a-option></a-select></label>
<label for="export-custom-cycle">指定交易周期<a-select id="export-custom-cycle" v-model="custom.cycle_id" :disabled="!custom.stock" allow-clear><a-option v-for="c in customStock?.cycles||[]" :key="c.id" :value="c.id">第 {{c.ordinal}} 周期</a-option></a-select></label>
<label for="export-custom-start">指定开始日期<input id="export-custom-start" type="date" v-model="custom.start"/></label><label for="export-custom-end">指定结束日期<input id="export-custom-end" type="date" v-model="custom.end"/></label>
<label for="export-custom-kind">指定记录类型<a-select id="export-custom-kind" v-model="custom.kind"><a-option v-for="o in options" :key="o[0]" :value="o[0]">{{o[1]}}</a-option></a-select></label>
<p v-if="customStock" class="selected-stock">指定股票 · {{stockLabel(customStock)}}</p>
<a-button html-type="submit" :loading="busy">导出指定范围</a-button></form></details>
</a-card></template>
<style scoped>
.result-tools{display:flex;gap:8px;flex-wrap:wrap;align-items:center;justify-content:space-between;border-top:var(--line);margin-top:16px;padding-top:10px}
.filters :slotted(label),.filters label{display:grid;grid-template-columns:minmax(0,1fr);gap:6px;min-width:0}
.filters :slotted(.selected-stock),.filters .selected-stock{order:1;grid-column:1/-1;min-width:0;margin:0;overflow-wrap:anywhere}
.stock-export{margin-top:0;min-width:0}.filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(160px,100%),1fr));gap:12px;align-items:end}.filters input{width:100%;box-sizing:border-box;min-width:0;border:1px solid var(--color-border-2);border-radius:4px;padding:7px;background:var(--color-fill-2);color:var(--color-text-1)}.stock-export p{overflow-wrap:anywhere}.stock-export details{margin-top:12px}.stock-export summary{padding:10px 0;cursor:pointer}.stock-export :deep(.arco-btn){max-width:100%}
</style>
