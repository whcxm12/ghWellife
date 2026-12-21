<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { IconTrophy, IconBarChart, IconRight } from '@arco-design/web-vue/es/icon'
import { request } from './api'
import { basePath } from './main'
import type { Section } from './module-pages'
import type { Goal } from './goals'
import TodayWorkspace from './TodayWorkspace.vue'
import ModuleSections from './ModuleSections.vue'

defineProps<{csrf:string}>()
type SummaryGoal = Pick<Goal,'id'|'title'|'kind'|'actual_value'|'target_value'|'period_type'|'progress'>
interface Overview {
  modules: Section[]
  goals: SummaryGoal[]
  portfolio: {count:number;cash:string;repo_occupied:string;total_assets:string|null;
              market_value:string|null;known_market_value:string;valuation_date:string}
}
const data = ref<Overview>()
const error = ref('')
const periods = computed(()=>['week','month'].map(key=>({
  key, title:key==='week'?'本周目标':'本月目标',
  goals:data.value?.goals.filter(g=>g.period_type===key)??[]
})))
const portfolio = computed(()=>data.value?.portfolio)
function amount(value:string|null) {
  if(value===null)return '估值不完整'
  const [whole,cents]=value.split('.')
  return '¥'+whole.replace(/\B(?=(\d{3})+(?!\d))/g,',')+(cents?'.'+cents:'')
}
function ratio(goal:SummaryGoal) {
  return Math.max(0,Math.min(1,Number(goal.actual_value||0)/Number(goal.target_value)))
}
async function load(){
  error.value=''
  try { data.value=await request<Overview>(basePath,'dashboard') }
  catch(e){ error.value=(e as Error).message }
}
onMounted(load)
</script>
<template>
  <a-alert v-if="error" type="error" role="alert">{{error}} <a-button @click="load">重新加载概览</a-button></a-alert>
  <TodayWorkspace :csrf="csrf" overview>
    <template #metrics>
      <router-link class="summary-card" to="/goals/week/">
        <span class="summary-icon goal-icon"><IconTrophy/></span><span>本周目标</span>
        <strong>{{data?periods[0].goals.length:'—'}} <small>项</small></strong>
        <span class="muted">{{!data?'等待数据':periods[0].goals.length?'查看本周进度':'待设定'}}</span>
      </router-link>
      <router-link class="summary-card asset-total" to="/stock/">
        <span class="summary-icon calendar-icon"><IconBarChart/></span><span>股票总资产</span>
        <strong>{{portfolio?amount(portfolio.total_assets):'—'}}</strong>
        <span class="muted">查看股票驾驶舱</span>
      </router-link>
    </template>
    <template #side>
      <aside v-if="data" class="workspace-side goals-aside" aria-label="目标进度">
        <section v-for="period in periods" :key="period.key" class="surface">
          <div class="spread"><h2><IconTrophy/> {{period.title}}</h2>
            <router-link :to="'/goals/'+period.key+'/'">查看 <IconRight/></router-link>
          </div>
          <p v-if="!period.goals.length">{{period.title}}待设定　
            <router-link :to="'/goals/#create-'+period.key+'-title'">前往填写</router-link>
          </p>
          <router-link class="goal-item" v-for="goal in period.goals" :key="goal.id"
              :to="'/goals/'+goal.id+'/'" :title="goal.progress">
            <div class="spread"><b>{{goal.title}}</b><span class="muted">{{goal.kind==='qualitative'||!Number(goal.target_value)?goal.progress:(goal.actual_value||'未登记')+' / '+goal.target_value}}</span></div>
            <a-progress v-if="goal.kind!=='qualitative' && Number(goal.target_value)" :percent="ratio(goal)" :show-text="false" :aria-label="goal.progress"/>
          </router-link>
        </section>
      </aside>
      <p v-else-if="!error" role="status">正在读取统计…</p>
    </template>
  </TodayWorkspace>
  <section v-if="portfolio" class="surface portfolio">
    <div class="spread"><h2><IconBarChart/> 股票概览</h2>
      <router-link to="/stock/">股票驾驶舱 <IconRight/></router-link>
    </div>
    <p class="muted">估值日 {{portfolio.valuation_date}}　
      <router-link to="/stock/positions/" aria-label="查看持有股">持有股票 {{portfolio.count}} 只</router-link>
    </p>
    <div class="portfolio-grid">
      <router-link to="/stock/positions/" aria-label="查看持仓估值">持股价值<strong>{{amount(portfolio.market_value)}}</strong></router-link>
      <router-link to="/stock/funds/?tab=cash" aria-label="查看资金明细">可用资金<strong>{{amount(portfolio.cash)}}</strong></router-link>
      <router-link to="/stock/funds/?tab=repo" aria-label="查看逆回购">逆回购占用<strong>{{amount(portfolio.repo_occupied)}}</strong></router-link>
      <router-link to="/stock/" aria-label="进入股票驾驶舱">总资产<strong>{{amount(portfolio.total_assets)}}</strong></router-link>
    </div>
    <p v-if="portfolio.market_value===null">仅已估值部分合计 {{amount(portfolio.known_market_value)}}，请到持有股补充行情。</p>
  </section>
  <ModuleSections v-if="data?.modules.length" :sections="data.modules"/>
</template>
