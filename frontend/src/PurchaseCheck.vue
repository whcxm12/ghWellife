<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {request,RequestError} from './api'
import {basePath} from './main'
import {limits,type Risk} from './review'

type Draft={code:string;exchange:string;quantity:string;price:string;fee:string;occurred_at:string;same_time_order_confirmed:boolean}
const props=defineProps<{draft:Draft;budget:string;csrf:string}>()
const ack=defineModel<string>('ack',{required:true})
const addition=defineModel<boolean>('addition',{required:true})
const detail=ref(false),risk=ref<Risk>(),error=ref(''),pending=ref(false),refresh=ref(0)
defineExpose({pending})
const payload=computed(()=>{
 const {code,exchange,quantity,price,fee,occurred_at,same_time_order_confirmed}=props.draft
 return {code,exchange,quantity:Number(quantity),price,fee,occurred_at,same_time_order_confirmed,
         budget:props.budget.trim(),amounts:detail.value}
})
function hide(){detail.value=false}
function escape(e:KeyboardEvent){if(e.key==='Escape')hide()}
onMounted(()=>{
 window.addEventListener('blur',hide)
 document.addEventListener('visibilitychange',hide)
 document.addEventListener('keydown',escape)
})
onBeforeUnmount(()=>{
 window.removeEventListener('blur',hide)
 document.removeEventListener('visibilitychange',hide)
 document.removeEventListener('keydown',escape)
})
watch(()=>[props.draft.exchange,props.draft.code],hide)
watch([payload,refresh],([input],_,clean)=>{
 ack.value=''
 risk.value=undefined
 error.value=''
 pending.value=false
 if(input.code.length!==6||input.occurred_at.length!==19||!input.price||!input.quantity||!input.fee)return
 let active=true
 pending.value=true
 const timer=window.setTimeout(async()=>{
  try{
   const data=await request<Risk>(basePath,'stock/purchase-check',{...input,csrf_token:props.csrf})
   if(!active)return
   risk.value=data
   addition.value=data.number>0
  }catch(e){
   if(active){addition.value=false;error.value=e instanceof RequestError?e.message:'未取得风险提示，请重新核对。'}
  }finally{if(active)pending.value=false}
 },240)
 clean(()=>{active=false;clearTimeout(timer)})
},{immediate:true,flush:'sync'})
</script>
<template>
<section class="purchase-check" aria-label="买入风险核对" :class="risk?.required?'attention':''">
 <div class="bar">
  <strong>买入风险核对</strong>
  <button type="button" @click="refresh++">刷新提示</button>
 </div>
 <div role="status">
  <p v-if="pending">正在核对成交前的持仓和计划…</p>
  <p v-else-if="error">{{error}} 请修正或刷新提示。</p>
  <p v-else-if="!risk">填好时间、证券、股数、单价和费用后自动核对。切换证券或交易类型会清空决策草稿。</p>
  <template v-else>
   <p><strong>{{risk.number?'第 '+risk.number+' 次加仓':'首次买入'}}</strong>
    {{risk.below?' · 低于原成本':''}} · 原计划{{limits[risk.plan]}}<span v-if="risk.proposed!=='none'"> · 新计划{{limits[risk.proposed]}}</span>
    · 预计占证券市值 {{risk.weight==null?'缺价，无法估算':risk.weight+'%'}}</p>
   <p v-if="risk.number>=3"><strong>已连续追加多次。</strong>请重新检查开仓假设、失效条件和剩余预算。</p>
   <p v-if="risk.plan==='over'||risk.proposed==='over'">累计买入超过计划，请核对可承受损失。更改上限不会取消本次原计划提示。</p>
  </template>
 </div>
 <template v-if="risk">
  <button type="button" @click="detail=!detail">{{detail?'收起预算明细':'显示预算明细'}}</button>
  <p v-if="detail">已投入 {{risk.before}} 元 ＋ 本笔含费 {{risk.cost}} 元 ＝ 累计 {{risk.after}} 元 · 原上限 {{risk.budget||'未设'}}</p>
  <p class="explain">周期累计含已卖部分，采用该周期买入记录最近登记的非空上限，可能含补记。占比用本项成交价及其他持仓此前收盘价估算。同日连续买入合并计次。</p>
  <template v-if="risk.number">
   <strong>加仓前四问</strong>
   <ol><li>如果现在空仓，我还愿意用这笔钱买入吗？</li><li>除了价格下跌，还有什么新事实支持加仓？</li>
    <li>如果判断继续出错，整个账户可能损失多少，能否承受？</li><li>这次加仓仍符合最初的资金计划吗？</li></ol>
   <p>在下方决策记录中填写回答，第二问填入「新增依据」。改动成交时间会清空加仓专属回答。</p>
  </template>
  <p v-else>开仓请先核对买入依据、预期、失效条件，给整个持仓周期留出预算。可在下方记录。</p>
  <label class="confirm" v-if="risk.required"><input type="checkbox" :checked="ack===risk.tag" @change="ack=ack?'':risk.tag"/> 我已核对风险和资金计划，继续记录实际成交</label>
 </template>
</section>
</template>
<style scoped>
.purchase-check{padding:14px 16px;border-radius:8px;background:var(--color-primary-light-1);margin-bottom:12px;line-height:1.6;overflow-wrap:anywhere}
.attention{background:var(--color-warning-light-1);border-inline-start:3px solid rgb(var(--warning-6))}
.bar,.purchase-check label.confirm{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.bar{justify-content:space-between}
button{background:var(--color-bg-2);color:var(--ink);border:1px solid var(--color-border-2);border-radius:6px;padding:5px 9px;cursor:pointer}
ol{padding-left:22px;margin:8px 0}p{margin:8px 0}.explain{font-size:13px;color:var(--quiet)}
</style>
