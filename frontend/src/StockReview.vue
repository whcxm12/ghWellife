<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {useRoute} from 'vue-router'
import {readReview,RequestError} from './api'
import {basePath} from './main'
import {assets,signed,tone,type Review} from './review'
import ReviewBatches from './ReviewBatches.vue'
import ReviewHolding from './ReviewHolding.vue'
import ReviewSources from './ReviewSources.vue'
import ReviewDiscipline from './ReviewDiscipline.vue'
import ReviewJournal from './ReviewJournal.vue'

const props=defineProps<{csrf:string;confirmDiscard:()=>Promise<boolean>;instrument?:string;end?:string;revision?:unknown;resume?:{start:string;end:string;asset:string}}>()
const emit=defineEmits<{quotes:[range:{start:string;end:string;asset:string}]}>()
const query=useRoute().query
const str=(key:string)=>typeof query[key]==='string'?String(query[key]):''
const start=ref(''),end=ref(props.end||str('cutoff')),asset=ref('all')
const view=ref('sources'),data=ref<Review>(),status=ref(''),error=ref(''),busy=ref(false),shield=ref(false)
const editor=ref<{dirty:boolean;busy:boolean}>()
const dirty=computed(()=>!!editor.value?.dirty),saving=computed(()=>!!editor.value?.busy)
defineExpose({dirty,busy:saving})
const revealed=ref(false),cash=ref(false),inspection=ref('')
const tabs={sources:'盈亏来源',cycles:'持仓周期',batches:'加仓复盘',holding:'持有与退出',discipline:'交易纪律',journal:'决策记录'}
const cycles=['closed','held'] as const
const card=ref<HTMLElement>()
const changed=computed(()=>data.value&&(data.value.end!==end.value||data.value.start!==start.value||appliedAsset.value!==asset.value))
const appliedAsset=ref('all')
let generation=0
function mask(){
 ++generation
 shield.value=true
 data.value=undefined
 revealed.value=false
 cash.value=false
 inspection.value=''
 status.value=''
 error.value=''
 busy.value=false
}
function visibility(){if(document.hidden)mask()}
function escape(event:KeyboardEvent){if(event.key==='Escape'&&(data.value||busy.value))mask()}
async function allow(){
 const current=generation
 return !saving.value&&(!dirty.value||await props.confirmDiscard())&&current===generation&&!shield.value
}
async function load(page=1){
 if(document.hidden){mask();return}
 const own=++generation
 shield.value=false
 busy.value=true
 data.value=undefined
 error.value=''
 try{
  const result=await readReview<Review>(basePath,{start:start.value,end:end.value,asset:asset.value,
    reveal:!!props.instrument||revealed.value,cash:!!props.instrument||cash.value,page,journal:view.value==='journal'&&cash.value,
    instrument:props.instrument||inspection.value})
  if(own!==generation)return
  data.value=result
  appliedAsset.value=asset.value
  end.value=result.end
  start.value=result.start
 }catch(e){
  if(own!==generation)return
  if(e instanceof RequestError&&e.accessDenied){mask();return}
  error.value=e instanceof RequestError?e.message:'复盘读取失败，请检查网络后重试。'
 }finally{if(own===generation)busy.value=false}
}
async function apply(action:string,page=1){
 if(!await allow())return
 status.value=''
 if(action!=='unit')inspection.value=''
 if(action==='all'){start.value='';end.value=''}
 if(action==='year'){start.value=(end.value||data.value?.today||'').slice(0,4)+'-01-01'}
 if(action==='reveal'){revealed.value=!revealed.value;cash.value=false}
 if(action==='unit')cash.value=!cash.value
 await load(page)
}
async function switchView(v:string){
 if(!await allow())return
 view.value=v
 status.value=''
 if(inspection.value||data.value?.journal||(v==='journal'&&cash.value)){inspection.value='';await load()}
}
function inspect(alias:string){
 const key=data.value?.securities.find(s=>s.alias===alias)?.key
 if(!key||!revealed.value)return
 inspection.value=key
 view.value='journal'
 void load()
 card.value?.focus()
}
async function paging(n:number){
 if(!await allow())return
 await load(n)
 card.value?.focus()
}
function saved(){
 const page=data.value?.journal?.page
 status.value='复盘版本已保存，原交易理由未修改。'
 void load(page)
}
async function byMonth(value:string){
 if(!/^\d{4}-(0[1-9]|1[0-2])$/.test(value)||!data.value||!await allow()||!data.value)return
 const last=new Date(Date.UTC(Number(value.slice(0,4)),Number(value.slice(5)),0)).toISOString().slice(0,10)
 start.value=value+'-01'
 end.value=last<data.value.today?last:data.value.today
 status.value=''
 await load()
}
async function byYear(e:Event){
 const input=e.target as HTMLSelectElement
 const year=input.value
 input.value=''
 if(!year||!await allow()||!data.value)return
 start.value=year+'-01-01'
 end.value=year+'-12-31'>data.value.today?data.value.today:year+'-12-31'
 inspection.value=''
 await load()
}
function fromReport(){
 if(props.resume){
  start.value=props.resume.start
  end.value=props.resume.end
  asset.value=props.resume.asset
  return
 }
 if(str('week')==='1'&&end.value){
  const d=new Date(end.value+'T00:00:00Z')
  if(Number.isFinite(d.getTime())){
   d.setUTCDate(d.getUTCDate()-(d.getUTCDay()+6)%7)
   start.value=d.toISOString().slice(0,10)
  }
  return
 }
 const period=str('period'),anchor=str('anchor')
 if(period==='custom'){start.value=str('start');end.value=str('end');return}
 if(!/^\d{4}-\d{2}-\d{2}$/.test(anchor))return
 const y=Number(anchor.slice(0,4)),m=Number(anchor.slice(5,7))
 const size=period==='year'?12:period==='quarter'?3:1
 const month=Math.floor((m-1)/size)*size
 start.value=new Date(Date.UTC(y,month,1)).toISOString().slice(0,10)
 const limit=new Date(Date.UTC(y,month+size,0)).toISOString().slice(0,10)
 const now=new Date(Date.now()+8*3600000).toISOString().slice(0,10)
 end.value=limit>now?now:limit
}
onMounted(()=>{
 window.addEventListener('blur',mask)
 document.addEventListener('visibilitychange',visibility)
 document.addEventListener('keydown',escape)
 if(!props.instrument){fromReport();void load()}
})
watch(()=>props.revision,()=>{if(props.instrument&&data.value)void load()})
onBeforeUnmount(()=>{
 ++generation
 window.removeEventListener('blur',mask)
 document.removeEventListener('visibilitychange',visibility)
 document.removeEventListener('keydown',escape)
})
</script>
<template>
<section class="review" ref="card" tabindex="-1" aria-label="个人复盘">
 <template v-if="instrument">
  <a-button v-if="!busy&&!data" @click="load()">查看首笔与追加资金贡献</a-button>
  <ReviewBatches v-if="data" :data="data"/>
 </template>
 <template v-else-if="shield">
  <div class="summary">复盘已隐藏，未提交的试填已清除。 <a-button @click="load()">重新查看匿名复盘</a-button></div>
 </template>
 <template v-else>
  <div class="toolbar"><h2>个人复盘</h2>
   <div class="controls">
    <a-button @click="apply('reveal')" :disabled="busy||saving">{{revealed?'切回匿名':'显示证券名称'}}</a-button>
    <a-button v-if="revealed" @click="apply('unit')" :disabled="busy||saving">{{cash?'切换为份数':'显示金额'}}</a-button>
    <a-button @click="mask">隐藏数据</a-button>
   </div>
  </div>
  <p class="note">默认仅显示匿名贡献。显示证券和金额后可在「决策记录」查看原始理由及决策。按 Esc 或窗口失焦会清除未提交的复盘输入并隐藏结果。</p>
  <fieldset class="controls" :disabled="busy||saving">
   <label>开始日期<input type="date" v-model="start"/></label>
   <label>截止日期<input type="date" v-model="end"/></label>
   <label>资产类型<select v-model="asset"><option v-for="(title,k) in assets" :key="k" :value="k">{{title}}</option></select></label>
   <button class="action" @click="apply('all')">全期</button>
   <button class="action" @click="apply('year')" :disabled="!end">截止日当年</button>
   <label v-if="data">按年查看<select value="" @change="byYear"><option value="" disabled>选择年份</option>
    <option v-for="i in Math.min(150,Number(data.today.slice(0,4))-Number(data.first.slice(0,4))+1)" :key="i">{{Number(data.today.slice(0,4))-i+1}}</option>
   </select></label>
   <button class="action primary" @click="apply('filter')">查询复盘</button>
  </fieldset>
  <p v-if="status" role="status">{{status}}</p>
  <p v-if="changed" role="status">筛选条件已改变，请查询后查看新结果。</p>
  <template v-if="data">
   <p class="note">当前结果 {{data.start}} 至 {{data.end}} · {{assets[appliedAsset]}} · {{data.unit}}<span v-if="!cash">，截至期末的全账累计买入成本折为 10,000 份，含重复投入。份数不是账户收益率。</span></p>
   <div class="review-stats">
    <div><small>本期净贡献</small><b :class="tone(data.total.p)">{{signed(data.total.p)}}</b></div>
    <div><small>卖出已实现</small><b>{{signed(data.total.real)}}</b></div>
    <div><small>浮动变化</small><b>{{signed(data.total.change)}}</b></div>
    <div><small>净股息</small><b>{{signed(data.total.dividend)}}</b></div>
   </div>
   <p>全期 {{signed(data.full.p)}} · 截止日当年 {{signed(data.year.p)}} · 账户逆回购另计 {{signed(data.repo)}}</p>
   <p class="note">期末在持 {{data.cycles.held.n}} 个周期 · 其中有估值 {{data.cycles.held.n-data.cycles.held.missing}} 个 · {{data.count}} 笔历史成交</p>
   <div v-if="data.missing.length" role="alert" class="summary">估值不完整，缺价项未按零计算。
    <span v-for="m in data.missing" :key="m.alias+m.boundary">{{m.alias}} {{m.boundary==='opening'?data.opening:data.end}}　</span>
    <a-button @click="emit('quotes',{start:data.start,end:data.end,asset:appliedAsset})">到数据管理补行情</a-button>
   </div>
   <p v-if="!data.securities.length">当前范围暂无证券记录。</p>
   <template v-else>
    <div v-if="inspection" class="summary">只看所选证券 · {{data.securities[0].name}} <a-button @click="switchView('sources')">返回全部证券</a-button></div>
    <div class="controls review-tabs" role="group" aria-label="复盘主题">
     <button class="action" v-for="(title,k) in tabs" :key="k" :aria-pressed="view===k" @click="switchView(k)">{{title}}</button>
    </div>
    <ReviewSources v-if="view==='sources'" :data="data" @inspect="inspect"/>
    <template v-else-if="view==='cycles'">
     <h3>完整周期 · 截至 {{data.end}}</h3>
     <div class="pair">
      <article v-for="k in cycles" :key="k">
       <h3>{{k==='closed'?'已清仓':'仍在持有'}} · {{data.cycles[k].n}} 个周期</h3>
       <strong :class="tone(data.cycles[k].p)">{{signed(data.cycles[k].p)}} {{data.unit}}</strong>
       <p>{{data.cycles[k].wins}} 盈 / {{data.cycles[k].losses}} 亏 / {{data.cycles[k].flat}} 平 / {{data.cycles[k].missing}} 缺价</p>
       <p>{{data.securities.filter(s=>s.cycles.some(c=>c.held===(k==='held'))).length}} 只证券，同一证券可跨多个周期。</p>
       <p>盈利中位数 {{data.cycles[k].medianWin??'—'}} · 亏损中位数 {{data.cycles[k].medianLoss??'—'}}</p>
       <p>持有中位数 {{data.cycles[k].days??'—'}} 天</p>
       <p>平均盈利 ÷ 平均亏损绝对额 {{data.cycles[k].ratio??'不可比'}}</p>
      </article>
     </div>
     <p>从零仓到清仓算一次。部分卖出仍计入在持周期，含已兑现部分。未归属周期的权益另列。逐个周期的成本和回落见「盈亏来源」。</p>
    </template>
    <ReviewBatches v-else-if="view==='batches'" :data="data"/>
    <ReviewDiscipline v-else-if="view==='discipline'" :data="data" @month="byMonth"/>
    <ReviewHolding v-else-if="view==='holding'" :data="data"/>
    <template v-else>
     <p>截至期末 {{data.count}} 笔成交，{{data.inferred}} 条理由属系统推断，不能用来判断真实动机。</p>
     <ReviewJournal v-if="data.journal" ref="editor" :data="data" :csrf="csrf" :confirm-discard="confirmDiscard" @page="paging" @saved="saved" @denied="mask"/>
     <p v-else>请依次开启「显示证券名称」和「显示金额」，再查看或补记决策。</p>
    </template>
   </template>
   <details class="fold"><summary>口径与限制</summary>
    <p>本期净贡献＝卖出已实现＋期末浮盈亏−期初浮盈亏＋实收净股息。单项独立取舍。持仓按截止日或此前最近有效收盘价估值，分类根据市场及代码段推定。全期从最早记录到所选截止日。</p>
    <p>区间筛选适用于本期贡献、卖出期限和成交后观察。持仓周期、加仓与决策记录显示截至期末的完整历史。历史复盘不构成买卖指令。</p>
   </details>
  </template>
 </template>
 <p v-if="busy" role="status">正在核对交易与行情…</p>
 <a-alert v-if="error" type="error" role="alert">{{error}} <a-button @click="load()">重试</a-button></a-alert>
</section>
</template>
<style src="./stock-review.css"></style>
