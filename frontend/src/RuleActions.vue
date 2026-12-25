<script setup lang="ts">
import {ref} from 'vue'
import {statusLabel} from './tasks'
import type {Rule} from './tasks-workspace'
const props=defineProps<{rule:Rule}>()
const emit=defineEmits<{save:[action:string,fields:Record<string,unknown>,after:()=>void]}>()
const next=ref(''),afterSkip=ref('')
const day=ref(''),clock=ref(props.rule.due_time),effect=ref('none'),option=ref(false)
const names:Record<string,string>={edit:'修改规则',detach:'解除本次执行关联',release:'恢复联动任务',pause:'暂停',resume:'启用',delete:'删除',restore:'恢复',terminate:'终止',skip:'跳过'}
function apply(operation:string){
 if(['delete','terminate','skip'].includes(operation)&&!window.confirm(
  operation==='skip'?'跳过下一次尚未生成的期次？':operation==='terminate'?'终止后不可再次启用，保留历史任务。确认终止？':'规则移入回收站，保留历史任务。确认删除？'))return
 const {id,rule_version}=props.rule
 const skip=operation==='skip'&&props.rule.frequency==='completion_based'
 emit('save','rule-action',{id,rule_version,operation,day:skip?next.value.slice(0,10):day.value,effect:skip?afterSkip.value:effect.value,option:option.value,clock:skip?next.value.slice(11):clock.value},()=>{})
}
</script>
<template>
 <section aria-label="规则操作">
  <p v-if="rule.resume_error" role="alert">{{rule.resume_error}}</p>
  <template v-if="!rule.terminated">
   <template v-if="!rule.paused">
    <p v-if="rule.held.length">仍暂停 · {{rule.held.join('、')}} <a-button @click="apply('release')">恢复联动任务</a-button></p>
    <label>恢复日期（留空直到人工启用）<input type="date" v-model="day"></label>
    <label>未来未开始的任务<select v-model="effect"><option value="none">只停止生成</option><option value="pause">联动暂停</option><option value="trash">移入回收站</option></select></label>
    <a-button @click="apply('pause')">暂停规则</a-button>
    <template v-if="rule.frequency==='completion_based'">
     <label>跳过后<select v-model="afterSkip"><option value="">请选择</option><option value="pause">暂停规则</option><option value="next">指定下次</option></select></label>
     <label v-if="afterSkip==='next'">新的到期时间<input type="datetime-local" v-model="next"></label>
    </template>
    <a-button :disabled="rule.frequency==='completion_based'&&(!afterSkip||afterSkip==='next'&&!next)" @click="apply('skip')">跳过本次</a-button>
   </template>
   <template v-else>
    <p>{{rule.resume_day?rule.resume_day+' 自动恢复':'等待人工启用'}}，启用时跳过已过期次。</p>
    <template v-if="rule.frequency==='completion_based'">
     <label>下次到期日（原日期已过须重新指定）<input type="date" v-model="day"></label>
     <label>到期时刻<input type="time" v-model="clock"></label>
    </template>
    <label v-if="rule.held.length"><input type="checkbox" v-model="option">同时恢复本次联动暂停的任务 · {{rule.held.join('、')}}</label>
    <a-button type="primary" @click="apply('resume')">启用规则</a-button>
   </template>
   <a-button @click="apply('terminate')">终止规则</a-button>
  </template>
  <a-button status="danger" @click="apply('delete')">删除规则</a-button>
  <h3>生成历史与后续安排</h3>
  <p>上次生成 {{rule.history.rows.at(-1)?.created?.slice(0,16).replace('T',' ')||'暂无记录'}}</p>
  <p v-if="!rule.history.forecast.length">暂无可确定的下一期</p>
  <p v-for="(f,i) in rule.history.forecast" :key="f.due_at">{{i?'后续':'下次'}}生成 {{f.generation}} · 计划 {{f.planned_date}} · 到期 {{f.due_at.replace('T',' ')}}</p>
  <p v-for="(reason,key) in rule.history.failures" :key="key">{{key}} · {{reason}}
   <a-button :disabled="!!rule.paused" @click="emit('save','occurrence-retry',{id:rule.id,day:key,rule_version:rule.rule_version},()=>{})">重试本期</a-button>
  </p>
  <details><summary>已生成 {{rule.history.rows.length}} 期</summary>
   <p v-for="row in rule.history.rows" :key="row.id">{{row.day}} · {{row.title}} · {{statusLabel[row.status]}} {{row.detached?'已解除关联':''}} {{row.deleted?'已删除':''}}</p>
  </details>
  <details v-if="rule.actions.length"><summary>规则操作记录</summary>
   <p v-for="(a,i) in rule.actions" :key="i">{{a.at.slice(0,16).replace('T',' ')}} · {{names[a.action]}} {{a.day}}</p>
  </details>
 </section>
</template>
<style scoped>
section{overflow-wrap:anywhere}label{display:block;margin:12px 0}
select,input:not([type=checkbox]){display:block;width:100%;max-width:360px;margin-top:6px;min-height:40px}
.arco-btn{margin:4px 6px 8px 0;min-height:40px}summary{cursor:pointer}
</style>
