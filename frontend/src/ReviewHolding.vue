<script setup lang="ts">
import {computed,ref} from 'vue'
import {signed,tone,type Review} from './review'
const props=defineProps<{data:Review}>()
const event=ref('down'), weight=ref<'median'|'balanced'|'weighted'>('median')
const sample=computed(()=>props.data.events[event.value])
const labels:Record<string,string>={win:'盈利卖出',loss:'亏损卖出',flat:'持平卖出',open:'仍持有'}
const reasons:Record<string,string>={short:'后续不足',rights:'邻近权益',jump:'异常或停牌',missing:'成交日缺价'}
</script>
<template>
<h3>已卖出批次和未卖出的年龄</h3>
<div class="review-stats">
 <div v-for="(title,k) in labels" :key="k"><small>{{title}} · {{data.durations[k].n}} 段</small><b>{{data.durations[k].median??'—'}} 天</b></div>
</div>
<p>按先进先出匹配，显示自然日中位数。一次卖出可对应多段。已卖出按选定期间，未卖出按截止日；两者观察时间不同。</p>
<h3>成交后，价格如何变化？</h3>
<div class="controls">
 <label>事件<select v-model="event"><option value="first">首次买入</option><option value="add">所有加仓</option><option value="down">低于成本加仓</option><option value="sell">全部卖出</option><option value="exit">清仓</option></select></label>
 <label>计算方式<select v-model="weight"><option value="median">事件中位数</option><option value="balanced">各证券中位数的中位数</option><option value="weighted">成交额加权平均</option></select></label>
</div>
<p role="status">共同样本 {{sample.used}} / {{sample.count}} 次 · {{sample.securities}} 只证券
 <span v-for="(n,k) in sample.excluded" :key="k"> · {{reasons[k]}} {{n}}</span></p>
<div v-if="sample.used>=5&&sample.securities>=3" class="review-stats">
 <div v-for="v in sample.stats" :key="v.days"><small>{{v.days}} 个行情日后</small><b :class="tone(v[weight])">{{signed(v[weight])}}%</b>上涨 {{v.up}} / {{sample.used}} 次</div>
</div>
<p v-else class="summary">样本不足 5 次事件或 3 只证券，暂不汇总涨跌幅。请查看具体周期。</p>
<details class="fold"><summary>价格观察的边界</summary>
 同一周期内同日连续同方向成交合并。比较加权成交价和随后第 5、20、60 个有效报价日的不复权收盘价，按三个窗口取共同样本。
 剔除配售、已知股息和红股窗口（前后各延伸 7 天）、相邻价格跳变超过 25% 或报价间隔超过 15 天的窗口。
 卖出后为负表示随后价格较低。窗口可能重叠，未计替代投资和交易成本，不代表实际收益或未来表现。
</details>
</template>
