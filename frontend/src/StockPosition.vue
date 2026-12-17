<script setup lang="ts">
import type {Holding} from './stock-types'
import {computed} from 'vue'
import {stockQuery} from './stock-query'
defineProps<{stock?:Holding}>()
const cycle=stockQuery('cycle')
const cycleId=computed(()=>Number(cycle.value)||undefined)
function displayPrice(value:string|null|undefined){return value?Number(value).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:4}):'—'}
</script>
<template><a-card title="股票与交易周期"><template v-if="stock"><h2>{{stock.name||stock.code}} · {{stock.exchange}} {{stock.code}}</h2><p>交易周期 {{stock.cycle_count}} 个 · 当前 {{stock.quantity}} 股 · 已实现盈亏 ¥{{stock.realized}} · 实收净股息 ¥{{stock.net_dividend}}</p><p>收盘价 ¥{{stock.close||'缺少行情'}} · 价格日期 {{stock.price_date||'—'}} · 持股价值 ¥{{stock.market_value||'估值不完整'}}</p><p>剩余成本 ¥{{stock.cost}} · 剩余加权平均买入价 ¥{{displayPrice(stock.average_price)}} · 平均成本价 ¥{{displayPrice(stock.unit_cost)}}</p><p>当前周期首笔买入：{{stock.first_buy_at||'尚无实际买入'}} · 最晚买入：{{stock.latest_buy_at||'—'}}</p><div class="stock-filters"><a-button @click="cycle=''">所有周期</a-button><a-button v-for="c in stock.cycles" :key="c.id" @click="cycle=String(c.id)" :type="cycleId===c.id?'primary':'secondary'">第 {{c.ordinal}} 周期 · {{c.closed_at?'已结束':'进行中'}}</a-button></div><article v-for="c in stock.cycles.filter(c=>!cycleId||c.id===cycleId)" :key="c.id"><p>第 {{c.ordinal}} 周期（ID {{c.id}}）：{{c.opened_at}} → {{c.closed_at||'进行中'}} · 已实现盈亏 ¥{{c.realized}} · 实收净股息 ¥{{c.net_dividend}}</p></article></template><p v-else>当前持仓 0 股，尚无交易周期。</p></a-card></template>
<style scoped>.stock-filters{display:flex;flex-wrap:wrap;gap:8px}p{overflow-wrap:anywhere}</style>
