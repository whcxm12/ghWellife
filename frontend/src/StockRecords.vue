<script setup lang="ts">
// 成交列表和选中记录。窄屏下也处理从资金明细直接进入的选择。
import {onBeforeUnmount,ref,watch} from 'vue'
import {kinds,type RecordItem} from './stock-types'
const props=defineProps<{title:string;records:RecordItem[];selected?:RecordItem;selectedId?:number}>()
const emit=defineEmits<{select:[id:number];correct:[id:number]}>()
const detail=ref<HTMLElement>()
let pending:AbortController|undefined
function stopPositioning(){
 pending?.abort()
 pending=undefined
}
function positionDetail(){
 const target=detail.value
 if(!pending || !target?.matches(':focus'))return
 target.scrollIntoView({block:'start',behavior:'instant'})
 if(props.records.length)stopPositioning()
}
function focusDetail(){
 stopPositioning()
 const target=detail.value
 if(!target || !matchMedia('(max-width:700px)').matches)return
 target.focus({preventScroll:true})
 pending=new AbortController()
 const {signal}=pending
 for(const event of ['wheel','touchstart','keydown','pointerdown','blur']){
  window.addEventListener(event,stopPositioning,{once:true,passive:true,signal})
 }
 // 先等路由滚动结束。异步列表插入后，只有用户未操作时才再次定位。
 requestAnimationFrame(()=>{if(!signal.aborted)positionDetail()})
}
watch(()=>props.records.length,positionDetail,{flush:'post'})
onBeforeUnmount(stopPositioning)
function select(id:number){
 if(props.selected?.id===id)focusDetail()
 emit('select',id)
}
watch([detail,()=>props.selected?.id],focusDetail,{flush:'post'})
function displayPrice(value:string|null|undefined){return value?Number(value).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:4}):'—'}
</script>
<template><div class="stock-comparison"><a-card :title="title"><p v-if="!records.length">暂无记录。</p><button v-for="r in records" :key="r.id" class="stock-entry stock-record" :aria-pressed="selectedId===r.id" @click="select(r.id)"><strong>#{{r.id}} {{kinds[r.kind]}} {{r.exchange}} {{r.code}} {{r.name}}</strong><p>{{r.occurred_at.replace('T',' ')}}</p><template v-if="r.kind==='buy'||r.kind==='sell'"><p>{{r.quantity}} 股 · 成交单价 ¥{{r.price}}</p><p>单股成本价 ¥{{displayPrice(r.unit_cost)}} · 金额 ¥{{r.cost}}</p></template><p v-else-if="r.kind==='bonus_shares'">实际到账 {{r.quantity}} 股</p><p v-else-if="r.kind==='repo'">本金 ¥{{r.principal}} · 实际扣费 ¥{{r.fee}}</p><p v-else>金额 ¥{{r.amount}}</p></button></a-card>
 <a-card title="选中成交与匹配批次"><p v-if="!selected">从左侧选择记录；手机从上方选择。</p><article v-else ref="detail" class="stock-selected" tabindex="-1"><h2>#{{selected.id}} {{kinds[selected.kind]}} {{selected.name||selected.code}}</h2><a-button size="small" @click="emit('correct',selected!.id)">更正这笔记录</a-button><p>实际发生：{{selected.occurred_at}}</p><template v-if="selected.kind==='buy'||selected.kind==='sell'"><p>{{selected.quantity}} 股 × 成交价 ¥{{selected.price}} · 费用 ¥{{selected.fee}}</p><p>单股成本价 ¥{{displayPrice(selected.unit_cost)}} · 金额 ¥{{selected.cost}}</p><p>金额按完整精度成本计算，单股成本价仅按展示精度取舍。</p><p>已实现盈亏 ¥{{selected.realized}}</p><template v-if="selected.kind==='sell'"><p>卖出净额 ¥{{selected.net}}</p><h3>先进先出匹配买入批次</h3></template><template v-else><p>剩余 {{selected.remaining_quantity}} 股 · 剩余成本 ¥{{selected.remaining_cost}}</p><p>剩余份额持有 {{selected.holding_days}} 天（买入当日零天） · 浮动盈亏 ¥{{selected.unrealized??'估值不完整'}} · 价格日 {{selected.price_date||'—'}}</p><h3>已卖出份额</h3><p v-if="!selected.matches?.length">尚未卖出。</p></template><article v-for="m in selected.matches" :key="m.buy_id+'-'+m.sell_id+'-'+(m.source_buy_id||m.buy_id)" class="stock-entry"><a-button @click="emit('select',selected!.kind==='sell'?m.buy_id:m.sell_id)">查看{{selected.kind==='sell'?'买入':'卖出'}} #{{selected.kind==='sell'?m.buy_id:m.sell_id}}</a-button><p>{{m.quantity}} 股 · 成本 ¥{{m.cost}} · 卖出费用 ¥{{m.fee}}</p><p>已实现盈亏 ¥{{m.realized}} · 持有 {{m.holding_days}} 天</p><p>{{m.buy_at}} → {{m.sell_at}}</p></article><p>交易理由：{{selected.reason}}</p><p v-if="selected.broker_id">券商成交编号：{{selected.broker_id}}</p></template><p v-else-if="selected.kind==='bonus_shares'">实际到账 {{selected.quantity}} 股 · {{selected.allocation_method==='broker'?'券商分批':'按持股比例分配'}}</p><p v-else-if="selected.kind==='repo'">本金 ¥{{selected.principal}} · 实际扣费 ¥{{selected.fee}} · {{selected.term_days}} 天 · 理由：{{selected.reason}}</p><p v-else-if="selected.kind==='repo_return'">原成交 #{{selected.repo_id}} · 实际回款 ¥{{selected.amount}} · 利息 ¥{{selected.interest}}</p><p v-else>金额 ¥{{selected.amount}}</p><template v-if="['dividend','dividend_tax','bonus_shares'].includes(selected.kind)"><p>股权登记日：{{selected.record_date||'未提供'}} · 权益周期：{{selected.attribution_status==='pending'?'待确认':selected.entitlement_cycle_ids?.join('、')}}</p><p>持仓周期：{{selected.cycle_id||'待确认'}}</p><article v-for="a in selected.allocations" :key="a.buy_id"><a-button @click="emit('select',a.buy_id)">来源买入 #{{a.buy_id}}</a-button><p>{{a.quantity}} 股 · 来源买入 {{a.buy_at}} · 权益周期 {{a.entitlement_cycle_id}}</p></article></template><p v-if="selected.note">备注：{{selected.note}}</p><p class="muted">录入：{{selected.recorded_at}}</p></article></a-card></div>
 </template>
<style scoped>
.stock-comparison{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;align-items:start}
.stock-entry{padding:10px 0;border-bottom:1px solid var(--color-border-2)}
.stock-record{display:block;width:100%;text-align:left;background:transparent;color:inherit;border:0;border-bottom:1px solid var(--color-border-2);cursor:pointer}
.stock-record[aria-pressed=true]{background:var(--color-primary-light-1)}
.stock-record:focus-visible{outline:2px solid rgb(var(--primary-6));outline-offset:-2px}
.stock-comparison p{overflow-wrap:anywhere}.stock-comparison :deep(.arco-card-body){min-width:0}
.stock-selected{scroll-margin-top:75px}.stock-selected h2{font-size:18px}
@media(max-width:700px){.stock-comparison{grid-template-columns:minmax(0,1fr)}}
</style>
