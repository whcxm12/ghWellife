<script setup lang="ts">
// 成交与资金录入。通过原生标签聚焦其中的选择控件。
import {computed,onMounted,reactive,ref,watch} from 'vue'
import PurchaseCheck from './PurchaseCheck.vue'
import StockDecision from './StockDecision.vue'
import {blank,operationId} from './review'
import {kinds} from './stock-types'
import {request} from './api'
import {basePath} from './main'
const props=defineProps<{csrf:string;allowed:string[];symbol?:{exchange:string;code:string;name:string}}>()
const emit=defineEmits<{saved:[id:number|undefined,day:string];cancel:[]}>()
const error=ref(''),busy=ref(false)
const form=reactive({kind:props.allowed[0],amount:'',occurred_at:'',exchange:props.symbol?.exchange || 'SH',code:props.symbol?.code || '',name:props.symbol?.name || '',quantity:'',price:'',fee:'',reason:'',broker_id:'',note:'',same_time_order_confirmed:false,record_date:'',cycle_id:'',allocations:''})
const decision=ref(blank()), include=ref(false)
const operation=operationId()
const ack=ref(''),addition=ref(false)
const checker=ref<{pending:boolean}>()
watch([form,decision,include],()=>{ack.value=''},{deep:true,flush:'sync'})
watch(()=>form.occurred_at,()=>{
 addition.value=false
 decision.value.fresh=''
 decision.value.aligned=''
 decision.value.impact=''
},{flush:'sync'})
watch(()=>[form.kind,form.exchange,form.code],()=>{
 ack.value=''
 addition.value=false
 decision.value=blank()
 include.value=false
},{flush:'sync'})
const initial=JSON.stringify(form)
const dirty=computed(()=>include.value||JSON.stringify(form)!==initial)
defineExpose({dirty,busy})
const kindLabel=ref<HTMLLabelElement>()
onMounted(()=>kindLabel.value?.control?.focus())
const isTrade=computed(()=>['buy','sell'].includes(form.kind))
const isDistribution=computed(()=>['dividend','dividend_tax','bonus_shares'].includes(form.kind))
async function save(){if(busy.value||checker.value?.pending)return;busy.value=true;error.value='';try{
 let allocations: {buy_id:number;quantity:number}[]|undefined
 if(form.kind==='bonus_shares'&&form.allocations.trim()){
  allocations=form.allocations.split(',').map(part=>{const values=part.trim().split(':');if(values.length!==2||!values.every(v=>/^\d+$/.test(v.trim())))throw new Error('券商分批请按 买入记录号:股数 填写，多批用英文逗号分隔');return {buy_id:Number(values[0]),quantity:Number(values[1])}})
 }
 const result = await request<{record_id?:number}>(basePath,'stock/record',{...form,...(ack.value?{ack:ack.value}:{}),...(include.value&&isTrade.value?{decision:addition.value?decision.value:{...decision.value,fresh:'',impact:'',aligned:''},operation}:{}),allocations,cycle_id:form.cycle_id?Number(form.cycle_id):undefined,quantity:Number(form.quantity),csrf_token:props.csrf})
 emit('saved', result.record_id, form.occurred_at.slice(0,10))
 }catch(e){error.value=(e as Error).message}finally{busy.value=false}}
</script>
<template><a-card :title="isTrade?'记一笔成交':'新增流水'">
<a-alert v-if="error" type="error" role="alert">{{error}}</a-alert>
<form @submit.prevent="save" class="stock-form">
 <label ref="kindLabel">记录类型<a-select id="stock-kind" @click.prevent v-model="form.kind"><a-option v-for="kind in allowed" :key="kind" :value="kind">{{kinds[kind]}}</a-option></a-select></label>
 <label for="stock-time">实际发生时间（北京时间，必填时分秒）<a-input :input-attrs="{id:'stock-time'}" v-model="form.occurred_at" placeholder="2026-12-01T09:30:00"/></label>
 <a-checkbox v-model="form.same_time_order_confirmed">已核对券商顺序：本条排在已有同秒记录之后（仅同秒时需确认）</a-checkbox>
 <label v-if="!isTrade && form.kind!=='bonus_shares'" for="stock-amount">资金金额（元）<a-input :input-attrs="{id:'stock-amount'}" v-model="form.amount" inputmode="decimal" placeholder="例如 5000.00"/></label>
 <template v-if="isTrade||isDistribution"><label for="stock-exchange">交易所<a-select id="stock-exchange" :disabled="!!symbol" v-model="form.exchange"><a-option value="SH">上海</a-option><a-option value="SZ">深圳</a-option><a-option value="BJ">北京</a-option></a-select></label>
 <label for="stock-code">股票代码<a-input :input-attrs="{id:'stock-code'}" v-model="form.code" :disabled="!!symbol" inputmode="numeric" :max-length="6"/></label>
 <label for="stock-name">股票名称（可选）<a-input :input-attrs="{id:'stock-name'}" v-model="form.name"/></label>
 <label v-if="isTrade||form.kind==='bonus_shares'" for="stock-quantity">{{form.kind==='bonus_shares'?'实际到账红股数':'成交股数'}}<a-input :input-attrs="{id:'stock-quantity'}" v-model="form.quantity" inputmode="numeric"/></label>
 <label v-if="isTrade" for="stock-price">成交单价（元）<a-input :input-attrs="{id:'stock-price'}" v-model="form.price" inputmode="decimal"/></label>
 <label v-if="isTrade" for="stock-fee">交易费用（元，零费用填 0）<a-input :input-attrs="{id:'stock-fee'}" v-model="form.fee" inputmode="decimal"/></label>
 <label v-if="isTrade" for="stock-reason">交易理由<a-textarea :textarea-attrs="{id:'stock-reason'}" v-model="form.reason"/></label>
 <div v-if="isTrade" class="decision-entry">
   <PurchaseCheck ref="checker" v-if="form.kind==='buy'" :draft="form" :budget="include?decision.budget:''" :csrf="csrf" v-model:ack="ack" v-model:addition="addition"/>
   <a-checkbox v-model="include">记录决策依据（可选）</a-checkbox>
   <template v-if="include"><p>与成交同时保存。历史成交标为事后补记，不改变原交易理由。</p><StockDecision v-model="decision" :purchase="form.kind==='buy'" :addition="addition"/>
   <p v-if="addition&&(decision.fresh==='否'||decision.aligned==='否'||decision.fresh==='待核实'||decision.aligned==='待核实')" role="status">有回答为否或待核实，请重新检查原假设，并设置下次复核日期。</p></template>
 </div>
 <label for="stock-broker">券商成交编号（可选）<a-input :input-attrs="{id:'stock-broker'}" v-model="form.broker_id"/></label></template>
 <template v-if="isDistribution"><label for="stock-record-date">股权登记日（红股必填）<a-input :input-attrs="{id:'stock-record-date'}" v-model="form.record_date" placeholder="2026-01-31"/></label><label for="stock-entitlement-cycle">权益周期 ID（可选）<a-input :input-attrs="{id:'stock-entitlement-cycle'}" v-model="form.cycle_id" inputmode="numeric"/></label><p>股息按到账日计入现金；缺登记日且多个周期可能时，周期待确认。后扣税填写实际扣款正数。</p><label v-if="form.kind==='bonus_shares'" for="stock-allocations">券商分批明细（可选，买入记录号:股数）<a-input :input-attrs="{id:'stock-allocations'}" v-model="form.allocations" placeholder="2:3,3:7"/></label><p v-if="form.kind==='bonus_shares'">无券商分批时按登记日持股比例分整数股，尾差按最大余数分配。</p></template>
 <label for="stock-note">备注（可选）<a-textarea :textarea-attrs="{id:'stock-note'}" v-model="form.note"/></label>
 <div class="form-actions">
 <a-button type="primary" html-type="submit" :disabled="checker?.pending" :loading="busy">保存入账</a-button>
 <a-button :disabled="busy" @click="emit('cancel')">取消</a-button>
 </div></form>
</a-card></template>
<style scoped>
.decision-entry{grid-column:1/-1;min-width:0}.stock-form{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(220px,100%),1fr));gap:14px}
.stock-form>label:not(.arco-checkbox){display:grid;align-content:start;gap:6px;min-width:0}
.stock-form>.arco-checkbox{align-self:center}
.form-actions{grid-column:1/-1;display:flex;gap:10px;flex-wrap:wrap;justify-content:flex-end;border-top:var(--line);padding-top:14px}
@media(max-width:768px){.form-actions .arco-btn{flex:1;min-height:40px}}
</style>
