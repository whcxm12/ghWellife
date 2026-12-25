<script setup lang="ts">
import {label as auditLabel,time as auditTime,stockReference} from './audit-display'
import {computed,onBeforeUnmount,ref,watch} from 'vue'
import {useRoute,useRouter,type RouteLocationNormalized} from 'vue-router'
import {readStock,RequestError,downloadWorkbook} from './api'
import {basePath} from './main'
import {createQuoteDraft,type QuoteSession,type WorkbookDraft} from './stock-workbook-draft'
import StockDiscardDialog from './StockDiscardDialog.vue'
import {stockQuery,fundsTabForRecord,recordDestination} from './stock-query'
import {stockLabel,type RecordItem,type State} from './stock-types'
import StockHoldings from './StockHoldings.vue'
import StockCash from './StockCash.vue'
import StockReview from './StockReview.vue'
import StockProfit from './StockProfit.vue'
import StockPosition from './StockPosition.vue'
import StockQuoteImport from './StockQuoteImport.vue'
import StockWatchlist from './StockWatchlist.vue'
import StockRecords from './StockRecords.vue'
import StockRecordForm from './StockRecordForm.vue'
import StockExport from './StockExport.vue'
import StockImportReceipt from './StockImportReceipt.vue'
import StockImport from './StockImport.vue'
import StockRepo from './StockRepo.vue'
import StockHistory from './StockHistory.vue'

const props=defineProps<{csrf:string;workbookDraft:WorkbookDraft;quoteSession:QuoteSession}>()
const route=useRoute(),router=useRouter()
const page=computed(()=>route.path.split('/')[3]?'detail':route.path.split('/')[2]||'overview')
const titles:Record<string,string>={overview:'股票驾驶舱',positions:'持仓与自选',trades:'成交记录',funds:'资金与权益',profit:'盈亏分析',data:'数据管理',detail:'个股详情'}
const cutoff=stockQuery('cutoff'),tab=stockQuery('tab'),symbolFilter=stockQuery('stock'),cycle=stockQuery('cycle')
const reviewing=computed(()=>page.value==='profit' && tab.value==='review')
const lastReview=ref<{start:string;end:string;asset:string}>()
function supplementReview(range:NonNullable<typeof lastReview.value>){
 lastReview.value=range
 void router.push({path:'/stock/data/',query:{view:'quotes',from:'review'}})
}
const reviewEditor=ref<Editor>()
const symbolKey=computed(()=>page.value==='detail'?route.path.split('/')[3]:symbolFilter.value)
const cycleId=computed(()=>Number(cycle.value)||undefined)
const selectedId=computed(()=>Number(route.query.record)||undefined)
const state=ref<State>(),readError=ref(''),exportError=ref(''),message=ref(''),loading=ref(false)
const editing=ref(false),correction=ref<{type:string;id:string}>()
type Editor={dirty:boolean;busy:boolean}
const recordEditor=ref<Editor>(),correctionEditor=ref<Editor>(),historyEditor=ref<Editor>(),repoEditor=ref<Editor>()
const dialog=ref<InstanceType<typeof StockDiscardDialog>>()
function confirmDiscard(title?:string,keep?:string,discard?:string){
 return dialog.value?.ask(title,keep,discard)??Promise.resolve(false)
}
function canClose(...editors:(Editor|undefined)[]){
 if(editors.some(editor=>editor?.busy))return Promise.resolve(false)
 return editors.some(editor=>editor?.dirty)?confirmDiscard():Promise.resolve(true)
}
function canLeave(){
 return canClose(editing.value?recordEditor.value:undefined,correction.value?correctionEditor.value:undefined,historyEditor.value,repoEditor.value,reviewEditor.value)
}
async function closeRecord(){if(await canClose(recordEditor.value))editing.value=false}
async function closeCorrection(event:Event){
 event.preventDefault()
 if(await canClose(correctionEditor.value))correction.value=undefined
}
function dashboardCutoff(location:Pick<RouteLocationNormalized,'path'|'query'>){
 return location.path==='/stock/'?location.query.cutoff:undefined
}
const removeGuard=router.beforeEach((to,from)=>{
 if(to.path==='/login/')return true
 if(dashboardCutoff(to)!==dashboardCutoff(from) || to.path!==from.path || to.query.record!==from.query.record || to.query.tab!==from.query.tab || to.query.view!==from.query.view || to.query.receipt!==from.query.receipt)return canLeave()
 return true
})
onBeforeUnmount(removeGuard)
defineExpose({canLeave})
const filtered=ref<RecordItem[]|null>(null)
const positionTab=computed(()=>tab.value==='watch'?'watch':'held')
const fundsTab=computed(()=>['repo','equity','cash'].includes(tab.value)?tab.value:'funding')
const group=computed(()=>page.value==='detail'?'position':page.value==='trades'?'trade':page.value==='funds'?fundsTab.value:undefined)
const formKinds=computed(()=>page.value!=='funds'?['buy','sell']:fundsTab.value==='equity'?['dividend','dividend_tax','bonus_shares']:['deposit','withdrawal'])
const stock=computed(()=>state.value?.stocks.find(s=>s.exchange+s.code===symbolKey.value))
const symbol=computed(()=>stock.value||state.value?.watchlist.find(s=>s.exchange+s.code===symbolKey.value)
 || (page.value==='detail'?{exchange:symbolKey.value.slice(0,2),code:symbolKey.value.slice(2),name:''}:undefined))
const selected=computed(()=>{
 const snapshot=state.value?.records.find(r=>r.id===selectedId.value)
 const item=filtered.value?.find(r=>r.id===selectedId.value)
 return item ? {...snapshot,...item} : snapshot
})
const records=computed(()=>[...(filtered.value||[])].reverse())
const scope=computed(()=>[route.path,tab.value,symbolKey.value,cycleId.value,cutoff.value,route.query.start,route.query.end,route.query.kind].join('|'))
const displayedCutoff=ref('')
const receiptId=stockQuery('receipt')
const failedReceipts=ref(new Set<string>())
const receiptError=computed(()=>failedReceipts.value.has(receiptId.value))
const ledgerView=computed(()=>{
 if(reviewing.value)return 'review'
 if(page.value==='data')return route.query.view==='audit'&&!receiptId.value?'audit':'receipts'
 return 'workspace'
})
let generation=0
function refresh(){
 if(reviewing.value){
  ++generation
  state.value=undefined
  loading.value=false
  readError.value=''
  filtered.value=null
  return
 }
 return readLedger(page.value==='data'?receiptId.value:'')
}
async function readLedger(receipt:string){
 const current=++generation, requestedCutoff=cutoff.value
 readError.value='';loading.value=true
 try{
   const result=await readStock<State>(basePath,requestedCutoff,ledgerView.value)
   if(current===generation){state.value=result;displayedCutoff.value=requestedCutoff
     failedReceipts.value.delete(receipt)}
 }catch(e){if(current===generation){
   if(e instanceof RequestError && e.accessDenied){
     state.value=undefined
     filtered.value=null
     editing.value=false
     correction.value=undefined
     message.value=''
     exportError.value=''
     readError.value=e.status===403?'无权访问股票账本，请刷新重试。':'登录已失效，请重新登录。'
     return
   }
   readError.value=(e as Error).message
   if(receipt)failedReceipts.value.add(receipt)
 }}
 finally{if(current===generation)loading.value=false}
}
watch([cutoff,ledgerView,()=>props.quoteSession.revision],refresh,{immediate:true})
// Confirmation updates the shared draft before the router opens its receipt.
watch(()=>props.workbookDraft.lastReceipt,receipt=>{
 if(page.value==='data' && !receiptId.value && !quoteSource.value)void readLedger(receipt)
 else void refresh()
})
// A failed receipt must not leave the next workspace displaying a stale ledger.
watch(()=>route.path,()=>{if(readError.value&&!receiptError.value)void refresh()})
watch(scope,()=>{filtered.value=null})
async function changeCutoff(event:Event){
 const input=event.currentTarget as HTMLInputElement
 const requested=input.value
 const failure=await router.replace({query:{...route.query,cutoff:requested||undefined}})
 if(failure && input.value===requested)input.value=cutoff.value
}
watch([()=>route.path,tab,selectedId,()=>dashboardCutoff(route)],()=>{editing.value=false;correction.value=undefined;message.value='';exportError.value=''})
function applyRecords(rows:unknown[]|null){filtered.value=rows as RecordItem[]|null}
function positionPath(key:string){return {path:'/stock/positions/'+key+'/',query:{tab:'watch',cutoff:cutoff.value||undefined}}}
function changeTab(value:string){void router.push({path:route.path,query:{tab:value,cutoff:cutoff.value||undefined}})}
function changeStock(event:Event){
 const key=(event.target as HTMLSelectElement).value
 void router.replace({query:{...route.query,stock:key||undefined,cycle:undefined,record:undefined}})
}
function correct(id:number|string,type='stock_record'){correction.value={type,id:String(id)}}
async function corrected(){correction.value=undefined;await refresh();message.value='更正已保存，账本已重算。'}
async function selectRecord(id:number){
 const record=filtered.value?.find(r=>r.id===id)||state.value?.records.find(r=>r.id===id)
 if(!record)return
 const destination=recordDestination(id,record.kind,cutoff.value)
 if(page.value==='detail'){
   await router.push({...destination,query:{...destination.query,stock:symbolKey.value,cycle:cycleId.value}})
 }else if(page.value==='funds' && destination.path==='/stock/trades/'){
   await router.push(destination)
 }else await router.push({query:{...route.query,record:id}})
}
async function saved(id:number|undefined,day:string){
 const origin=page.value
 editing.value=false
 const previous=cutoff.value||state.value?.valuation_date
 const later=previous&&day>previous
 const targetCutoff=later?day:cutoff.value||undefined
 if(id && (origin==='overview'||origin==='trades')){
   await router.push({path:'/stock/trades/',query:{record:id,cutoff:targetCutoff}})
 }else if(origin==='detail' && later){
   await router.replace({query:{...route.query,cutoff:day}})
 }
 message.value=id?'成交 #'+id+' 已保存。':'流水已保存。'
 if(later&&cutoff.value===day)message.value+='估值日已从 '+previous+' 切换至成交日 '+day+'。'
 await refresh()
}
function goBack(){
 const back=window.history.state?.back
 if(typeof back==='string' && !back.startsWith('/login/')){router.back();return}
 const query={...route.query,record:undefined}
 if(page.value==='detail'){
   const watchOnly=state.value?.watchlist.some(s=>s.exchange+s.code===symbolKey.value)
   void router.replace({path:'/stock/positions/',query:{cutoff:cutoff.value||undefined,tab:watchOnly?'watch':undefined}})
 }else if(page.value==='funds'){
   const tab=selected.value?fundsTabForRecord(selected.value.kind):fundsTab.value
   void router.replace({path:'/stock/funds/',query:{...query,tab}})
 }else void router.replace({path:'/stock/trades/',query})
}
const quoteSource=computed(()=>{
 const from=route.query.from
 if(route.query.view!=='quotes'||typeof from!=='string')return ''
 const path=from.split('?')[0]
 return ['/stock/positions/','/stock/profit/'].includes(path)?from:''
})
const quoteKey=computed(()=>quoteSource.value?router.resolve({
 path:'/stock/data/',query:{view:'quotes',symbol:route.query.symbol,day:route.query.day,from:quoteSource.value}
}).fullPath:'data')
function quoteDraft(){
 return props.quoteSession.drafts[quoteKey.value] ??= createQuoteDraft()
}
const pendingQuotes=computed(()=>Object.entries(props.quoteSession.drafts)
 .filter(([path,draft])=>path!=='data' && (draft.token || draft.busy))
 .map(([path,draft])=>({path,filename:draft.filename,symbol:router.resolve(path).query.symbol,day:router.resolve(path).query.day})))
const dataView=stockQuery('view')
const dataSections=[
 ['import','批量导入'],['quotes','日 K 行情'],['export','指定导出'],['history','历史更正'],['audit','操作追溯']
]
const defaultData=ref('import')
watch(()=>route.path,()=>{
 if(page.value==='data')defaultData.value=props.quoteSession.drafts.data?.token&&!props.workbookDraft.token?'quotes':'import'
},{immediate:true})
const activeData=computed(()=>{
 if(dataSections.some(([k])=>k===dataView.value))return dataView.value
 if(['start','end','kind'].some(key=>route.query[key]))return 'export'
 return defaultData.value
})
const lastReceipt=computed(()=>props.workbookDraft.lastReceipt || state.value?.audit.slice().reverse().find(a=>a.operation==='import' && a.after?.import_source?.receipt_id)?.after?.import_source?.receipt_id)
async function workbookSaved(receipt:string){
 await router.push({path:'/stock/data/',query:{receipt}})
}
async function quotesSaved(){
 const from=quoteSource.value
 if(from){
   if(window.history.state?.back===from)router.back()
   else await router.replace(from)
 }
}
const exporting=ref(false)
async function exportList(view:'watch'|'held'|'cash'){
 if(exporting.value||loading.value||readError.value||displayedCutoff.value!==cutoff.value)return
 exporting.value=true;exportError.value=''
 try{
   await downloadWorkbook(basePath,'stock/export',{csrf_token:props.csrf,filters:{view,cutoff:cutoff.value}})
   message.value=view==='cash'?'现金收支明细已导出。':'当前股票列表已导出。'
 }catch(e){exportError.value=(e as Error).message}finally{exporting.value=false}
}
function begin(){editing.value=true;message.value=''}
</script>
<template>
<section class="stock-workspace">
  <StockDiscardDialog ref="dialog"/>
  <div class="page-heading">
    <div><h1>{{state&&page==='detail'?(symbol?.name||symbolKey)+' · 个股详情':titles[page]}}</h1><p v-if="state&&page==='detail'" class="muted">{{symbolKey}}</p></div>
    <div class="actions">
      <a-button v-if="state&&(page==='detail'||selectedId)" :disabled="loading" @click="goBack">返回</a-button>
      <a-button v-if="state&&['overview','detail','trades'].includes(page)" type="primary" :disabled="editing||(page==='detail'&&!symbol)" @click="begin">记一笔成交</a-button>
      <a-button v-if="!reviewing" @click="refresh" :loading="loading">刷新</a-button>
    </div>
  </div>
  <div v-if="page==='profit'" class="actions category-switch" role="group" aria-label="盈亏视图">
    <a-button :aria-pressed="!reviewing" :type="reviewing?'text':'primary'" @click="tab=''">区间报表</a-button>
    <a-button :aria-pressed="reviewing" :type="reviewing?'primary':'text'" @click="tab='review'">个人复盘</a-button>
  </div>
  <StockReview v-if="reviewing" ref="reviewEditor" :resume="route.query.resume==='review'?lastReview:undefined" @quotes="supplementReview" :csrf="csrf" :confirm-discard="confirmDiscard"/>
  <a-alert v-if="readError" type="error" role="alert">{{readError}}</a-alert>
  <a-alert v-if="state&&exportError" type="error" role="alert">{{exportError}}</a-alert>
  <p v-if="state&&message" role="status">{{message}}</p>
  <p v-if="!state && loading" role="status">正在读取股票账本…</p>
  <a-button v-if="readError && state && displayedCutoff!==cutoff" @click="cutoff=displayedCutoff">返回上次估值日</a-button>
  <div v-if="state" v-show="displayedCutoff===cutoff" class="stock-content">
    <StockRecordForm ref="recordEditor" v-if="editing" :key="route.path+tab" :csrf="csrf" :allowed="formKinds" :symbol="page==='detail'?symbol:undefined" @saved="saved" @cancel="closeRecord"/>
    <label v-if="['overview','positions','detail'].includes(page)" class="cutoff">估值截止日期 <input id="valuation-date" type="date" :value="cutoff" @change="changeCutoff"/> <span class="muted">估值日 {{state.valuation_date}}</span></label>
    <div v-if="cutoff && ['overview','positions','detail','trades','funds'].includes(page)" class="actions historical-cutoff">
      <span>截至 {{cutoff}}</span><a-button @click="cutoff=''">查看当前</a-button>
    </div>
    <template v-if="page==='overview'">
      <router-link class="review-link" :to="{path:'/stock/profit/',query:{tab:'review',week:'1',cutoff:state.valuation_date}}">打开本周复盘 →</router-link>
      <div class="metrics">
        <router-link :to="{path:'/stock/positions/',query:{cutoff:cutoff||undefined}}"><span>持股价值</span><strong>{{state.market_value===null?'估值不完整':'¥'+state.market_value}}</strong></router-link>
        <router-link :to="{path:'/stock/funds/',query:{tab:'cash',cutoff:cutoff||undefined}}"><span>可用资金</span><strong>¥{{state.cash}}</strong></router-link>
        <router-link :to="{path:'/stock/funds/',query:{tab:'repo',cutoff:cutoff||undefined}}"><span>逆回购占用</span><strong>¥{{state.repo_occupied}}</strong></router-link>
        <details class="asset-detail"><summary><span>总资产</span><strong>{{state.total_assets===null?'估值不完整':'¥'+state.total_assets}}</strong></summary><p>可用资金 ¥{{state.cash}} ＋ 持股价值 {{state.market_value===null?'估值不完整':'¥'+state.market_value}} ＋ 逆回购占用 ¥{{state.repo_occupied}}</p></details>
      </div>
      <a-alert v-if="!state.valuation_complete" type="warning">估值不完整，以下持有股缺少收盘价：{{state.unvalued_holdings.map(h=>h.exchange+h.code).join('、')}}</a-alert>
      <div class="actions"><router-link :to="{path:'/stock/positions/',query:{cutoff:cutoff||undefined}}">持有股（{{state.holdings.length}}）</router-link><router-link :to="{path:'/stock/positions/',query:{tab:'watch',cutoff:cutoff||undefined}}">自选股（{{state.watchlist.length}}）</router-link><router-link :to="{path:'/stock/trades/',query:{cutoff:cutoff||undefined}}">查看成交记录</router-link></div>
      <StockProfit :stale="loading||!!readError" summary :cutoff="cutoff" :revision="state"/>
    </template>
    <template v-if="page==='positions'">
      <div class="actions category-switch" role="group" aria-label="股票范围"><a-button :type="positionTab==='held'?'primary':'secondary'" @click="changeTab('held')">持有股</a-button><a-button :type="positionTab==='watch'?'primary':'secondary'" @click="changeTab('watch')">自选股</a-button><a-button :loading="exporting" :disabled="loading||!!readError" @click="exportList(positionTab)">导出当前股票列表</a-button></div>
      <StockHoldings v-if="positionTab==='held'" :holdings="state.holdings" :known-value="state.known_market_value" :complete="state.valuation_complete" :cutoff="cutoff" :day="state.valuation_date"/>
      <a-card v-else title="自选股">
        <p v-if="!state.watchlist.length">暂无自选股。</p>
        <router-link class="position-row" v-for="s in state.watchlist" :key="s.exchange+s.code" :to="positionPath(s.exchange+s.code)"><strong>{{s.name||s.code}}</strong><span>{{s.exchange}} {{s.code}} · {{s.quantity}} 股</span></router-link>
      </a-card>
      <StockWatchlist v-if="positionTab==='watch'" :csrf="csrf" @saved="refresh"/>
    </template>
    <StockPosition v-if="page==='detail'" :stock="stock"/>
    <StockReview v-if="page==='detail'&&stock" :key="symbolKey+displayedCutoff" :instrument="symbolKey" :end="displayedCutoff" :csrf="csrf" :confirm-discard="confirmDiscard" :revision="state"/>
    <template v-if="page==='funds'">
      <div class="actions category-switch" role="group" aria-label="资金分类"><a-button v-for="[key,label] in [['cash','现金收支明细'],['funding','转入转出'],['equity','股息与红股'],['repo','逆回购']]" :key="key" :aria-pressed="fundsTab===key" :type="fundsTab===key?'primary':'text'" @click="changeTab(key)">{{label}}</a-button></div>
      <p>账面可用资金 <strong>¥{{state.cash}}</strong></p>
      <a-button v-if="['funding','equity'].includes(fundsTab) && !editing" @click="begin">新增流水</a-button>
      <StockCash v-if="fundsTab==='cash'" :records="state.records" :cutoff="cutoff" :day="state.valuation_date" :exporting="exporting" :stale="loading||!!readError" @download="exportList('cash')"/>
      <StockRepo ref="repoEditor" v-if="fundsTab==='repo'" :csrf="csrf" :repos="state.repos" :occupied="state.repo_occupied" :net-income="state.repo_net_income" @saved="refresh"/>
    </template>
    <template v-if="page==='trades'||page==='detail'||(page==='funds'&&fundsTab!=='cash')">
      <StockExport :stale="loading||!!readError" :key="page+tab" :csrf="csrf" :stocks="state.stocks" :stock-key="symbolKey" :cycle-id="cycleId" :cutoff="cutoff" :group="group" :revision="state" @filtered="applyRecords">
    <template v-if="page==='trades'||(page==='funds'&&fundsTab==='equity')">
      <label>筛选股票 <select :value="symbolKey" @change="changeStock"><option value="">全部股票</option><option v-for="s in state.stocks" :key="s.exchange+s.code" :value="s.exchange+s.code">{{stockLabel(s)}}</option></select></label>
      <label>交易周期 <select v-model="cycle" :disabled="!stock"><option value="">全部周期</option><option v-for="c in stock?.cycles||[]" :value="String(c.id)" :key="c.id">第 {{c.ordinal}} 周期</option></select></label>
      <p v-if="stock" class="selected-stock">已选股票 · {{stockLabel(stock)}}</p>
    </template>
      </StockExport>
      <StockRecords :title="page==='funds'?'资金与权益记录':page==='detail'?'个股记录':'成交列表'" :records="records" :selected="selected" :selected-id="selectedId" @select="selectRecord" @correct="correct"/>
    </template>
    <StockProfit :stale="loading||!!readError" :csrf="csrf" v-if="page==='profit'" :revision="state"/>
    <template v-if="page==='data'">
      <router-link v-if="lastReview&&route.query.from==='review'" :to="{path:'/stock/profit/',query:{tab:'review',resume:'review'}}">返回个人复盘</router-link>
      <p v-if="receiptId && loading" role="status">正在读取本批入账明细…</p>
      <p v-else-if="receiptId && receiptError" role="status">{{receiptId===workbookDraft.lastReceipt?'本批已入账，明细读取失败。':'本批明细读取失败。'}}请点击刷新重试。</p>
      <StockImportReceipt v-else-if="receiptId" :receipt-id="receiptId" :audit="state.audit" :today="state.valuation_date"/>
      <template v-else-if="quoteSource">
        <p>补行情 · {{route.query.symbol}} · 估值日 {{route.query.day}}</p>
        <StockQuoteImport :session="quoteSession" :key="quoteKey" expanded :csrf="csrf" :draft="quoteDraft()" :confirm-discard="confirmDiscard" @saved="quotesSaved"/>
        <router-link :to="quoteSource">返回原页面</router-link>
      </template>
      <template v-else>
      <a-button v-if="quoteSession.drafts.data?.token&&activeData!=='quotes'" @click="dataView='quotes'">继续日 K 预览</a-button>
      <a-button v-if="workbookDraft.token&&activeData!=='import'" @click="dataView='import'">继续工作簿预览</a-button>
      <router-link v-for="preview in pendingQuotes" :key="preview.path" :to="preview.path">继续补行情 · {{preview.symbol}} · {{preview.day}} {{preview.filename}}</router-link>
      <router-link v-if="lastReceipt" :to="{path:'/stock/data/',query:{receipt:lastReceipt}}">查看最近一次入账明细</router-link>
      <div class="actions category-switch" role="group" aria-label="数据操作">
        <a-button v-for="[key,label] in dataSections" :key="key" :type="activeData===key?'primary':'text'"
          :aria-pressed="activeData===key" @click="dataView=key">{{label}}</a-button>
      </div>
      <StockImport v-show="activeData==='import'" :draft="workbookDraft" :confirm-discard="confirmDiscard" :csrf="csrf" @saved="workbookSaved"/>
      <StockQuoteImport v-if="activeData==='quotes'" :session="quoteSession" :key="quoteKey" :csrf="csrf" :draft="quoteDraft()" :confirm-discard="confirmDiscard"/>
      <StockExport :stale="loading||!!readError" v-if="activeData==='export'" management :csrf="csrf" :stocks="state.stocks" stock-key="" cutoff="" :revision="state"/>
      <StockHistory v-if="activeData==='history'" ref="historyEditor" :confirm-discard="confirmDiscard" :csrf="csrf" @saved="refresh"/>
      <a-card v-if="activeData==='audit'" title="操作追溯">
        <p v-if="!state.audit.length">暂无操作。</p>
        <p v-for="(a,i) in [...state.audit].reverse()" :key="i">
          {{auditTime(a.recorded_at)}} · {{a.actor==='owner'?'本人':a.actor}} · {{auditLabel(a.platform)}} ·
          {{auditLabel(a.operation,'变更')}} · {{auditLabel(a.object_type,'记录')}}{{stockReference(a)}}
        </p>
      </a-card>
      </template>
    </template>
    <a-modal :visible="!!correction" title="更正记录" :footer="false" :width="'min(620px, 94vw)'" @cancel="closeCorrection">
      <StockHistory ref="correctionEditor" :confirm-discard="confirmDiscard" v-if="correction" :key="correction.type+correction.id" :csrf="csrf" :target="correction" @saved="corrected"/>
    </a-modal>
  </div>
</section>
</template>
<style scoped>
.stock-content{display:grid;grid-template-columns:minmax(0,1fr);gap:var(--panel-gap);min-width:0}
.stock-workspace{display:grid;grid-template-columns:minmax(0,1fr);gap:14px;min-width:0;overflow-wrap:anywhere}
.page-heading{margin-bottom:0;flex-wrap:wrap}
.page-heading>div:first-child{flex:0 1 auto;min-width:0}
.page-heading h1{line-height:1.4;margin:0}
.page-heading .muted{margin:6px 0 0}
.page-heading .actions{flex-shrink:0;max-width:100%}
.actions,.cutoff{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
/* 数字按完整金额占宽，空间不足时让整张卡换行。 */
.metrics{display:flex;flex-wrap:wrap;gap:12px}
.metrics>*{flex:1 1 165px;max-width:100%;overflow-wrap:break-word;background:var(--color-bg-2);border:var(--line);border-radius:var(--radius);padding:var(--panel-pad)}
.asset-detail summary{cursor:pointer;list-style:none}
.asset-detail summary::-webkit-details-marker{display:none}
.asset-detail summary span::after{content:'';display:inline-block;width:6px;height:6px;border:solid currentColor;border-width:0 1.5px 1.5px 0;transform:rotate(45deg);margin:0 0 3px 8px}
.asset-detail[open] summary span::after{transform:rotate(225deg);margin-bottom:0}
.metrics strong,.metrics span{display:block}
.actions a,.position-row strong{color:rgb(var(--primary-6))}
.position-row strong{flex:1 1 12rem;min-width:0}.position-row{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;padding:12px 0;border-bottom:1px solid var(--color-border-2)}select,input{max-width:100%;border:1px solid var(--color-border-2);background:var(--color-bg-2);padding:6px;border-radius:4px}.stock-workspace>*{min-width:0}
.category-switch{gap:6px;background:var(--paper);border:var(--line);padding:6px;border-radius:var(--radius);width:fit-content;max-width:100%}
.category-switch .arco-btn{padding-inline:12px}
.cutoff{font-size:13px;color:var(--quiet)}
.metrics strong{font-size:23px;color:var(--ink);letter-spacing:-.4px;margin-top:6px}.metrics span{color:var(--quiet);font-size:14px}
.metrics a:hover{border-color:var(--accent)}.metrics a:hover strong{color:var(--accent)}
select{width:100%;min-width:0;height:34px;background:var(--color-fill-2);color:var(--ink)}
@media(max-width:768px){.page-heading{gap:10px;align-items:center}.metrics{gap:8px}.metrics strong{font-size:17px}.metrics>*{flex-basis:calc(50% - 4px);padding:12px}.category-switch .arco-btn{font-size:13px;padding-inline:8px}.category-switch{gap:4px}}
</style>
