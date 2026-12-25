<script setup lang="ts">
import {computed,ref} from 'vue'
import {signed,tone,type Review} from './review'
const props=defineProps<{data:Review}>()
const emit=defineEmits<{month:[value:string]}>()
const month=ref(props.data.end.slice(0,7))
const d=computed(()=>props.data.discipline)
const frequent=computed(()=>props.data.securities.flatMap(s=>s.cycles.filter(c=>c.held&&c.adds>=3).map(c=>({s,c}))))
const label=(alias:string)=>props.data.securities.find(s=>s.alias===alias)?.name||alias
const kinds=['first','add'] as const
</script>
<template>
<section class="discipline" aria-label="交易纪律复盘">
 <div class="toolbar">
  <h3>按月检查交易纪律</h3>
  <div class="controls">
   <label>复盘月份<input type="month" v-model="month" :max="data.today.slice(0,7)"/></label>
   <button class="action primary" :disabled="!month||month>data.today.slice(0,7)" @click="emit('month',month)">按月复盘</button>
  </div>
 </div>
 <p>当前为 {{data.start}} 至 {{data.end}}。按月复盘会同步上方日期，保留资产类型。</p>
 <h3>盈利是否依赖单一证券？</h3>
 <div class="review-stats">
  <div><small>全部贡献 · {{data.unit}}</small><b :class="tone(data.total.p)">{{signed(data.total.p)}}</b></div>
  <div><small>暂扣最大亏损 {{d.worst?label(d.worst):''}}</small><b :class="tone(d.afterLoss)">{{d.afterLoss==null?'—':signed(d.afterLoss)}}</b></div>
  <div><small>再扣最大盈利 {{d.best?label(d.best):''}}</small><b :class="tone(d.afterBoth)">{{d.afterBoth==null?'—':signed(d.afterBoth)}}</b></div>
 </div>
 <p v-if="data.missing.length">区间边界缺价，暂不进行极值对照。</p>
 <p v-else-if="!d.worst">本期没有负贡献项，无需暂扣。</p>
 <p v-else-if="!d.best">本期没有正贡献项，无法做双项对照。</p>
 <p v-else-if="d.fragile" class="summary">暂扣最大拖累后有盈利，再扣最大盈利后已无盈利。请核对集中度。</p>
 <p class="note">按当期证券净贡献排序，并列时只取一项。对照保持原分母，不改变账本，也不影响下方批次。</p>
 <h3>首笔和加仓，哪一类亏损更重？</h3>
 <div class="pair">
  <article v-for="key in kinds" :key="key">
   <h3>{{d[key].n}} 次{{key==='first'?'首次买入':'加仓'}}</h3>
   <template v-if="d[key].n">
    <strong :class="tone(d[key].total)">{{signed(d[key].total)}} {{data.unit}}</strong>
    <p>{{d[key].wins}} 盈 · {{d[key].losses}} 亏 · {{d[key].flat}} 平 · {{d[key].missing}} 缺价 · {{d[key].open}} 暂估</p>
    <p v-if="d[key].missing">缺价，暂不判断盈亏幅度。</p>
    <template v-else>
     <dl><dt>平均盈利</dt><dd>{{d[key].win??'—'}}</dd><dt>平均亏损绝对额</dt><dd>{{d[key].loss??'—'}}</dd>
      <dt>平均亏损 ÷ 平均盈利</dt><dd>{{d[key].ratio??'不可比'}}</dd></dl>
     <p v-if="d[key].larger">平均一笔亏损超过平均一笔盈利，请检查亏损较大的批次。</p>
     <p v-if="d[key].worst">最大单次拖累 {{label(d[key].worst!)}} · {{signed(d[key].drag)}}</p>
    </template>
   </template>
   <p v-else>本期没有此类事件。</p>
  </article>
 </div>
 <p class="note">只看本期发生的买入，按截止日估值。同日同周期连续买入合并，剔除配售，计入费用，股息另列。在持批次含浮动变化。没有盈利或亏损时比值不可比。</p>
 <h3>期末仍持有且加仓至少三次</h3>
 <p v-if="!frequent.length">没有符合条件的持仓周期。</p>
 <div v-for="{s,c} in frequent" :key="s.alias" class="item">
  <b>{{label(s.alias)}} · 第 {{c.ordinal}} 周期 · 加仓 {{c.adds}} 次</b>
  <p>累计投入 {{c.capital}} {{data.unit}} · 周期贡献 {{signed(c.p)}} · 占全部证券市值 {{s.weight==null?'待核实':s.weight+'%'}}</p>
 </div>
 <details class="fold"><summary>每月复核五项纪律</summary>
  <ol><li>对照周期累计投入与开仓预算，卖出不冲减累计额。</li><li>第三次起每次加仓重看四问。</li>
   <li>回到「决策记录」，对照开仓依据、预期和失效条件。</li><li>核对平均亏损与盈利，追溯最大拖累。</li>
   <li>检查暂扣最大盈亏后，其他交易是否仍有盈利。</li></ol>
 </details>
</section>
</template>
