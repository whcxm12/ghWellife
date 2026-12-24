<script setup lang="ts">
import {computed,ref,nextTick} from 'vue'
import {assets,signed,sum,tone,type Review} from './review'
const props=defineProps<{data:Review}>()
const emit=defineEmits<{inspect:[alias:string]}>()
const rows=computed(()=>props.data.securities.slice().sort((a,b)=>Number(a.period.p)-Number(b.period.p)))
const selected=ref(rows.value[0]?.alias)
const pick=computed(()=>rows.value.find(s=>s.alias===selected.value))
const excluded=ref<string[]>([])
const net=computed(()=>{
 if(props.data.total.p==null)return null
 const minus=sum(rows.value.filter(s=>excluded.value.includes(s.alias)).map(s=>s.period.p))
 return minus===null?null:Math.round((Number(props.data.total.p)-minus)*100)/100
})
const scale=computed(()=>Math.max(.01,...rows.value.map(s=>Math.abs(Number(s.period.p)))))
const largest=computed(()=>rows.value.filter(x=>x.weight!=null).sort((a,b)=>Number(b.weight)-Number(a.weight)))
const rankings=computed(()=>['period','full'].map((scope,i)=>{
 const key=i?'full':'period'
 const ranked=rows.value.filter(s=>s[key].p!=null).sort((a,b)=>Number(a[key].p)-Number(b[key].p))
 const list=(sign:number)=>ranked.filter(s=>sign*Number(s[key].p)>0).sort((a,b)=>sign*(Number(b[key].p)-Number(a[key].p)))
   .slice(0,3).map(s=>s.alias+' '+signed(s[key].p)).join('、')||'无'
 return {scope,label:i?'全期':'本期',positive:list(1),negative:list(-1)}
}))
const loss=computed(()=>rows.value.find(x=>x.period.p!=null&&Number(x.period.p)<0))
const detail=ref<HTMLElement>()
const origin=ref<HTMLElement>()
async function choose(alias:string,e:Event){
 origin.value=e.currentTarget as HTMLElement
 selected.value=alias
 await nextTick()
 detail.value?.focus()
}
</script>
<template>
<div class="summary">
 <div v-if="largest.length">期末最大持仓 {{largest[0].alias}} · 占证券市值 {{largest[0].weight}}%　前 {{Math.min(3,largest.length)}} 项合计 {{largest.slice(0,3).reduce((t,r)=>t+Number(r.weight),0).toFixed(2)}}%</div>
 <div v-if="loss">{{loss.alias===largest[0]?.alias?'同一项也是本期最大拖累':'本期最大拖累 '+loss.alias}} · {{signed(loss.period.p)}} {{data.unit}}</div>
 <div v-else-if="data.total.p!=null">本期没有负贡献证券。</div>
 <div v-if="data.offset!=null">该项亏损相当于本期全部正贡献的 {{data.offset}}%。</div>
 <div v-if="data.unassignedCount">全期有 {{data.unassignedCount}} 项权益尚未归属周期 · 贡献 {{signed(data.unassigned)}} {{data.unit}}</div>
</div>
<div class="pair" v-if="rows.length>1">
 <article v-for="r in rankings" :key="r.scope"><strong>{{r.label}} · 各取前三项</strong>
  <p>盈利 {{r.positive}}</p><p>拖累 {{r.negative}}</p>
 </article>
</div>
<div class="split">
 <div>
  <h3>本期贡献排行</h3>
  <p>按净贡献从低到高排列。编号仅在本组条件下有效。</p>
  <button type="button" class="rank" v-for="s in rows" :key="s.alias" :aria-pressed="selected===s.alias" @click="choose(s.alias,$event)">
   <span>{{s.alias}} · {{s.name||assets[s.asset]}} <small v-if="s.key">{{s.key}}</small></span>
   <span class="track"><i :class="tone(s.period.p)" :style="{width:Math.abs(Number(s.period.p))/scale*50+'%'}"/></span>
   <strong :class="tone(s.period.p)">{{signed(s.period.p)}} {{excluded.includes(s.alias)?'已扣':''}}</strong>
  </button>
 </div>
 <div v-if="pick" ref="detail" class="security" tabindex="-1">
  <h3>{{pick.alias}} · {{pick.name||assets[pick.asset]}} {{pick.key}} · {{pick.held?'在持':'已清仓'}}</h3>
  <p v-if="pick.priceDate">估值所用收盘日 {{pick.priceDate}}</p>
  <p v-if="pick.stale">价格距截止日 {{pick.stale}} 个自然日。</p>
  <dl><dt>本期净贡献</dt><dd>{{signed(pick.period.p)}}</dd><dt>卖出已实现</dt><dd>{{signed(pick.period.real)}}</dd>
   <dt>浮动变化</dt><dd>{{signed(pick.period.change)}}</dd><dt>净股息</dt><dd>{{signed(pick.period.dividend)}}</dd>
   <dt>本年 / 全期</dt><dd>{{signed(pick.year.p)}} / {{signed(pick.full.p)}}</dd></dl>
  <div v-if="data.total.p!=null" class="summary">
   <label><input type="checkbox" v-model="excluded" :value="pick.alias"/> 暂扣 {{pick.alias}} 的本期贡献</label>
   <p role="status">其余合计 <b :class="tone(net)">{{signed(net)}} {{data.unit}}</b></p>
   <p v-if="net!=null&&Number(data.total.p)*net<0">结果受单项影响较大，扣除前后盈亏方向不同。</p>
   <small>已扣 {{excluded.join('、')||'无'}}。只作算术对照，分母固定，未模拟资金改投。分项取舍可能有尾差。</small>
   <a-button size="small" v-if="excluded.length" @click="excluded=[]">全部恢复</a-button>
  </div>
  <details class="fold" v-for="c in pick.cycles" :key="c.ordinal">
   <summary>第 {{c.ordinal}} 周期 · {{c.held?'在持':'已清仓'}} {{c.days}} 天 · {{signed(c.p)}}</summary>
   <p>完整周期累计买入 {{c.capital}}，已实现 {{signed(c.real)}}，剩余浮盈亏 {{signed(c.change)}}，净股息 {{signed(c.dividend)}}。</p>
   <p>累计结果为负的报价日 {{c.below}} / {{c.priced}}。日终最高贡献 {{signed(c.peak)}}，到末次报价回落 {{c.giveback??'—'}}。峰值仅供事后复盘。</p>
  </details>
  <div class="controls"><a-button v-if="data.reveal" @click="emit('inspect',pick.alias)">查看该证券的成交与决策</a-button>
  <a-button v-if="origin" @click="origin?.focus()">返回选中行</a-button></div>
 </div>
</div>
</template>
