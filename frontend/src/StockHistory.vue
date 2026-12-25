<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {request} from './api'
import {basePath} from './main'
const props=defineProps<{csrf:string;target?:{type:string;id:string};confirmDiscard:()=>Promise<boolean>}>(),emit=defineEmits(['saved'])
interface Item {id:number|string;original:Record<string,any>;effective:Record<string,any>;voided:boolean}
interface History {records:Item[];daily_bars:Item[];changes:any[]}
const history=ref<History>({records:[],daily_bars:[],changes:[]}),selected=ref<Item|null>(null),objectType=ref('stock_record'),onlyVoided=ref(false),reason=ref(''),error=ref(''),message=ref(''),busy=ref(false),draft=ref<Record<string,string>>({})
const allocations=ref<{buy_id:string;quantity:string}[]>([])
const labels:Record<string,string>={occurred_at:'实际业务时间（北京时间）',exchange:'交易所',code:'代码',name:'名称',quantity:'股数',price:'成交单价',fee:'费用',amount:'资金金额',reason:'交易理由',note:'备注',broker_id:'券商流水标识',record_date:'股权登记日',entitlement_cycle_id:'权益周期 ID',principal:'逆回购本金',interest:'实际利息',term_days:'期限天数',repo_id:'原逆回购 ID',open:'开盘价',high:'最高价',low:'最低价',close:'收盘价',volume:'成交量',business_order:'当日业务顺序'}
const kinds:Record<string,string>={buy:'买入',sell:'卖出',deposit:'转入',withdrawal:'转出',repo:'逆回购成交',repo_return:'逆回购回款',dividend:'股息',dividend_tax:'实际扣税',bonus_shares:'红股'}
const operations:Record<string,string>={correct:'更正',void:'作废',restore:'恢复'}
function visible(record:Record<string,any>){return Object.entries(record).filter(([key])=>labels[key]||['kind','recorded_at','date'].includes(key))}
function label(key:string){return labels[key]||({kind:'记录类型',recorded_at:'首次录入时间',date:'交易日'} as Record<string,string>)[key]}
function value(key:string,item:any){return key==='kind'?kinds[item]:item??'—'}
const numeric=new Set(['quantity','entitlement_cycle_id','term_days','repo_id','volume','business_order'])
const search=ref('')
const items=computed(()=>[...history.value.records.map(i=>({...i,type:'stock_record'})),...history.value.daily_bars.map(i=>({...i,type:'daily_bar'}))].filter(i=>!onlyVoided.value||i.voided).filter(i=>[
 i.id,kinds[i.effective.kind]||'日K',i.effective.exchange,i.effective.code,i.effective.name,i.effective.occurred_at||i.effective.date
].join(' ').toLowerCase().includes(search.value.trim().toLowerCase())))
const fields=computed(()=>Object.keys(selected.value?.effective||{}).filter(k=>labels[k]&&(objectType.value!=='daily_bar'||['name','open','high','low','close','volume'].includes(k))))
const loading=ref(false),loadError=ref(''),savedPending=ref(false)
const baseline=ref('')
const currentValues=()=>JSON.stringify([draft.value,allocations.value,reason.value])
const dirty=computed(()=>!!selected.value && !savedPending.value && currentValues()!==baseline.value)
defineExpose({dirty,busy})
async function choose(item:Item,type:string){
 if(!dirty.value || await props.confirmDiscard())select(item,type)
}
let loadGeneration=0
async function load(){
 const own=++loadGeneration;loading.value=true;loadError.value=''
 try{
  const result=await request<History>(basePath,'stock/history')
  if(own!==loadGeneration)return
  history.value=result
  if(props.target && !savedPending.value){
    const item=items.value.find(i=>i.type===props.target!.type && String(i.id)===props.target!.id)
    if(item){if(!dirty.value)select(item,item.type)}
    else loadError.value='找不到这条记录，请返回明细后重试。'
  }
  if(savedPending.value){savedPending.value=false;selected.value=null;message.value='更改已保存，历史已刷新，账本已重算'}
 }catch(e){
  if(own!==loadGeneration)return
  loadError.value=(e as Error).message
  if(savedPending.value)message.value='更改已保存，但历史列表未刷新；请重试刷新，当前选择与输入已保留。'
 }finally{if(own===loadGeneration)loading.value=false}
}
function select(item:Item,type:string){selected.value=item;objectType.value=type;draft.value=Object.fromEntries(Object.entries(item.effective).map(([k,v])=>[k,v==null?'':String(v)]));allocations.value=(item.effective.allocations||[]).map((a:any)=>({buy_id:String(a.buy_id),quantity:String(a.quantity)}));reason.value='';baseline.value=currentValues();error.value='';message.value=''}
async function change(operation:string){if(!selected.value||busy.value||savedPending.value)return;busy.value=true;++loadGeneration;loading.value=false;loadError.value='';error.value='';message.value='';try{
 const changes:Record<string,any>={}
 for(const key of fields.value){const original=selected.value.effective[key];if(draft.value[key]!==String(original??''))changes[key]=numeric.has(key)?(draft.value[key]===''?null:Number(draft.value[key])):draft.value[key]}
 if(selected.value.effective.kind==='bonus_shares'){const updated=allocations.value.length?allocations.value.map(a=>({buy_id:Number(a.buy_id),quantity:Number(a.quantity)})):null;const current=selected.value.effective.allocations?.map((a:any)=>({buy_id:a.buy_id,quantity:a.quantity}))||null;if(JSON.stringify(updated)!==JSON.stringify(current))changes.allocations=updated}
 const bar=selected.value.original
 await request(basePath,'stock/history',{operation,object_type:objectType.value,record_id:selected.value.id,exchange:bar.exchange,code:bar.code,day:bar.date,changes,reason:reason.value,csrf_token:props.csrf})
 savedPending.value=true;message.value='更改已保存，正在刷新历史；请勿重复提交。';emit('saved');await load()
 }catch(e){error.value=(e as Error).message}finally{busy.value=false}}
onMounted(load)
</script>
<template><details class="stock-history" :open="!!target"><summary>历史更正、作废与恢复</summary><a-card title="历史记录与原始凭证"><a-button @click="load" :loading="loading" :disabled="busy">刷新历史</a-button><p v-if="loading" role="status">正在读取历史…</p><a-alert v-if="loadError" type="error" role="alert">{{loadError}} <a-button @click="load" :disabled="busy">重试</a-button></a-alert><template v-if="!target">
<div class="history-filters"><label>查找历史记录 <input v-model="search" type="search" placeholder="编号、股票、日期或类型"/></label><a-checkbox v-model="onlyVoided">仅查看已作废</a-checkbox></div>
<p v-if="!items.length">暂无符合条件的记录。</p><div class="history-items"><a-button v-for="item in items" :key="item.type+item.id" @click="choose(item,item.type)" :disabled="busy||savedPending">#{{item.id}} {{kinds[item.effective.kind]||'日K'}} {{item.effective.occurred_at||item.effective.date}} {{item.voided?'已作废':'有效'}}</a-button></div></template>
<a-alert v-if="error" type="error" role="alert">{{error}}</a-alert><p v-if="message" role="status">{{message}}</p>
<form v-if="selected" class="history-form" @submit.prevent="change('correct')"><fieldset :disabled="busy||savedPending"><h3>已选 #{{selected.id}} · {{selected.voided?'已作废':'有效'}}</h3><p>更正将按原业务时间重算后续记录。冲突时整次操作不生效。</p><label v-for="field in fields" :key="field" :for="'history-field-'+field">{{labels[field]}}<a-input :input-attrs="{id:'history-field-'+field}" v-model="draft[field]" :disabled="selected.voided"/></label><fieldset v-if="selected.effective.kind==='bonus_shares' && !selected.voided"><legend>券商分批明细（可选）</legend><p>不填写时按登记日持股比例重新计算。填写时各批合计须等于到账股数。</p><div v-for="(allocation,index) in allocations" :key="index" class="allocation-row"><label :for="'history-buy-'+index">来源买入编号<a-input :input-attrs="{id:'history-buy-'+index}" v-model="allocation.buy_id" inputmode="numeric"/></label><label :for="'history-bonus-'+index">到账股数<a-input :input-attrs="{id:'history-bonus-'+index}" v-model="allocation.quantity" inputmode="numeric"/></label><a-button @click="allocations.splice(index,1)">移除此批</a-button></div><a-button @click="allocations.push({buy_id:'',quantity:''})">添加来源批次</a-button></fieldset><label for="history-reason">本次操作原因<a-textarea :textarea-attrs="{id:'history-reason'}" v-model="reason"/></label><div class="history-actions"><a-button v-if="!selected.voided" html-type="submit" type="primary" :loading="busy" :disabled="savedPending">保存更正</a-button><a-button v-if="!selected.voided" status="danger" @click="change('void')" :loading="busy" :disabled="savedPending">作废记录</a-button><a-button v-else @click="change('restore')" :loading="busy" :disabled="savedPending">恢复记录</a-button></div><details><summary>查看原始记录</summary><dl><template v-for="([key,item]) in visible(selected.original)" :key="key"><dt>{{label(key)}}</dt><dd>{{value(key,item)}}</dd></template></dl></details></fieldset></form>
<details v-if="!target"><summary>更正、作废与恢复日志（{{history.changes.length}}）</summary><article v-for="(entry,index) in history.changes" :key="index"><p>#{{entry.object_id}} · {{operations[entry.operation]}} · {{entry.recorded_at}} · {{entry.actor}} / {{entry.platform}}</p><p>原因：{{entry.after.reason}}</p><details><summary>查看变更前后</summary><h4>变更前</h4><dl><template v-for="([key,item]) in visible(entry.before.record)" :key="key"><dt>{{label(key)}}</dt><dd>{{value(key,item)}}</dd></template></dl><h4>变更后</h4><dl><template v-for="([key,item]) in visible(entry.after.record)" :key="key"><dt>{{label(key)}}</dt><dd>{{value(key,item)}}</dd></template></dl></details></article></details></a-card></details></template>
<style scoped>
.stock-history>summary{cursor:pointer;padding:10px 0}
.history-filters{display:flex;gap:12px;align-items:end;flex-wrap:wrap;margin:16px 0}
.history-filters>label:first-child{display:grid;gap:6px;flex:1 1 230px;max-width:440px;min-width:0}
.history-filters input[type=search]{width:100%;min-width:0;min-height:38px;background:var(--color-fill-2);padding:8px;border:var(--line);border-radius:6px;color:var(--ink)}
.history-filters .arco-checkbox{min-height:36px}
.history-form{margin-top:16px}
.history-items .arco-btn{min-height:36px;padding:6px 12px;line-height:1.5}
.history-items,.history-actions{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}.history-items :deep(button){max-width:100%;height:auto;white-space:normal;overflow-wrap:anywhere}.history-form,.history-form>fieldset{display:grid;gap:12px}.allocation-row{display:flex;flex-wrap:wrap;gap:8px;align-items:end;margin:8px 0}.allocation-row label{min-width:0;flex:1 1 100px}fieldset{min-width:0;border:1px solid var(--color-border-2)}.history-form label{display:grid;gap:6px}dd{margin-left:12px;overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere}article{border-bottom:1px solid var(--color-border-2)}</style>
