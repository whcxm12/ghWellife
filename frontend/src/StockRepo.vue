<script setup lang="ts">
import {computed,reactive,ref} from 'vue'
import {request} from './api'
import {basePath} from './main'
export interface Repo {id:number;code:string;occurred_at:string;term_days:number;principal:string;fee:string;reason:string;return_id:number|null;available_date?:string;amount?:string;interest?:string;net_income?:string}
const props=defineProps<{csrf:string;repos:Repo[];occupied:string;netIncome:string}>()
const emit=defineEmits<{saved:[]}>()
const error=ref(''),message=ref(''),busy=ref(false)
const form=reactive({kind:'repo',code:'',term_days:'',principal:'',fee:'',reason:'',broker_id:'',repo_id:'',amount:'',interest:'',occurred_at:'',note:'',same_time_order_confirmed:false})
const baseline=ref(JSON.stringify(form))
const dirty=computed(()=>JSON.stringify(form)!==baseline.value)
defineExpose({dirty,busy})
let confirmationId=crypto.randomUUID()
async function save(){if(busy.value)return;busy.value=true;error.value='';message.value=''
 try{await request(basePath,'stock/record',{...form,term_days:Number(form.term_days),repo_id:Number(form.repo_id),confirmation_id:confirmationId,csrf_token:props.csrf})
 baseline.value=JSON.stringify(form)
 message.value='逆回购已保存；新增另一笔请点击「开始另一笔记录」';emit('saved')
 }catch(e){error.value=(e as Error).message}finally{busy.value=false}}
function newEntry(){confirmationId=crypto.randomUUID();message.value='';error.value=''}
</script>
<template><a-card title="通用回购逆回购" class="repo-card">
 <p>本金占用 ¥{{occupied}} · 账户逆回购净收益 ¥{{netIncome}}</p><p>净收益 = 已到账利息 − 实际扣费；独立于股票及交易周期盈亏。总资产包含占用本金。</p>
 <a-alert v-if="error" type="error" role="alert">{{error}}</a-alert><p v-if="message" role="status">{{message}}</p>
 <details><summary>录入逆回购成交或到期回款</summary><form class="repo-form" @submit.prevent="save">
 <label for="repo-kind">逆回购记录类型<select id="repo-kind" v-model="form.kind" @change="newEntry"><option value="repo">逆回购成交</option><option value="repo_return">到期回款</option></select></label>
 <label for="repo-time">{{form.kind==='repo'?'成交':'资金恢复可用'}}日期和时间（北京时间）<a-input :input-attrs="{id:'repo-time'}" v-model="form.occurred_at" placeholder="2026-12-01T10:00:00"/></label>
 <p>按券商实际顺序填写时分秒；只有日期且顺序影响余额时请先核实。</p>
 <template v-if="form.kind==='repo'">
 <label for="repo-code">品种代码<a-input :input-attrs="{id:'repo-code'}" v-model="form.code"/></label>
 <label for="repo-term">期限（天）<a-input :input-attrs="{id:'repo-term'}" v-model="form.term_days" inputmode="numeric"/></label>
 <label for="repo-principal">本金（元）<a-input :input-attrs="{id:'repo-principal'}" v-model="form.principal" inputmode="decimal"/></label>
 <label for="repo-fee">实际扣费（元，零费用填 0）<a-input :input-attrs="{id:'repo-fee'}" v-model="form.fee" inputmode="decimal"/></label>
 <label for="repo-reason">交易理由<a-textarea :textarea-attrs="{id:'repo-reason'}" v-model="form.reason"/></label>
 <label for="repo-broker">券商流水编号（可选）<a-input :input-attrs="{id:'repo-broker'}" v-model="form.broker_id"/></label>
 </template><template v-else>
 <label for="repo-original">关联原成交<select id="repo-original" v-model="form.repo_id"><option value="">请选择</option><option v-for="r in repos" :value="String(r.id)" :key="r.id">#{{r.id}} {{r.code}} {{r.occurred_at.slice(0,10)}} ¥{{r.principal}} {{r.return_id?'已回款':'占用中'}}</option></select></label>
 <label for="repo-amount">实际回款（含本金，元）<a-input :input-attrs="{id:'repo-amount'}" v-model="form.amount" inputmode="decimal"/></label>
 <label for="repo-interest">到账利息（元）<a-input :input-attrs="{id:'repo-interest'}" v-model="form.interest" inputmode="decimal"/></label>
 </template>
 <a-checkbox v-model="form.same_time_order_confirmed">已核对券商顺序：排在已有同秒记录之后</a-checkbox>
 <label for="repo-note">备注（可选）<a-input :input-attrs="{id:'repo-note'}" v-model="form.note"/></label>
 <div class="repo-actions"><a-button type="primary" html-type="submit" :loading="busy">保存逆回购</a-button><a-button @click="newEntry">开始另一笔记录</a-button></div>
 </form></details>
 <p v-if="!repos.length">暂无逆回购记录。</p><article v-for="r in repos" :key="r.id" class="repo-entry"><h3>#{{r.id}} {{r.code}} · {{r.return_id?'已回款':'本金占用中'}}</h3><p>成交 {{r.occurred_at}} · {{r.term_days}} 天 · 本金 ¥{{r.principal}} · 实际扣费 ¥{{r.fee}}</p><p>交易理由：{{r.reason}}</p><p v-if="r.return_id">回款 #{{r.return_id}} · 恢复可用 {{r.available_date}} · 实际回款 ¥{{r.amount}} · 利息 ¥{{r.interest}} · 净收益 ¥{{r.net_income}}</p></article>
</a-card></template>
<style scoped>.repo-card{margin-top:16px}.repo-card p,.repo-entry{overflow-wrap:anywhere}.repo-form{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(230px,100%),1fr));gap:14px;margin:12px 0}
.repo-form label:not(.arco-checkbox){display:grid;align-content:start;gap:6px;min-width:0}
.repo-form .arco-checkbox{align-self:center}
.repo-actions{grid-column:1/-1;display:flex;flex-wrap:wrap;gap:10px;justify-content:flex-end}
@media(max-width:480px){.repo-actions .arco-btn{width:100%;min-height:40px}}
.repo-form select{min-width:0;width:100%;padding:8px;color:var(--color-text-1);background:var(--color-fill-2);border:1px solid var(--color-border-2)}.repo-entry{border-bottom:1px solid var(--color-border-2)}summary{cursor:pointer;padding:12px 0}</style>
