<script setup lang="ts">
import {ref,computed,watch} from 'vue'
import {basePath} from './main'
import {request} from './api'
const props=defineProps<{kind:'task'|'project';id:number;csrf:string;removed?:boolean;grouped?:boolean;maintenance?:boolean}>()
const emit=defineEmits<{save:[action:string,fields:Record<string,unknown>,after:()=>void]}>()
const defaultMode=()=>props.removed?'restore':props.kind==='project'?'single':'promote'
const mode=ref(defaultMode()),option=ref(false),error=ref(''),busy=ref(false)
const view=ref<{version:string;projects:string[];tasks:string[];goals:string[];blocked:string[]}>()
const fields=computed(()=>({kind:props.kind,id:props.id,mode:mode.value,option:option.value}))
const labels:Record<string,string>={single:'仅删除当前项目',tree:'删除整棵项目树，保留任务',cascade:'删除整棵项目树和所属任务',restore:'单项恢复',group:'恢复同批删除的事项',promote:'任务升级为项目',demote:'项目转为任务'}
watch(()=>[props.id,props.kind,props.removed],()=>{mode.value=defaultMode();option.value=false;view.value=undefined})
watch(fields,()=>{view.value=undefined;error.value=''})
async function preview(){
 const payload=fields.value
 busy.value=true;error.value=''
 try{
  const result=await request<NonNullable<typeof view.value>>(basePath,'workspace/action',{action:'work-preview',...payload,csrf_token:props.csrf})
  if(payload===fields.value)view.value=result
 }catch(e){error.value=(e as Error).message}
 finally{busy.value=false}
}
function apply(){
 if(!view.value||view.value.blocked.length)return
 if(!window.confirm('确认'+labels[mode.value]+'？涉及 '+view.value.projects.length+' 个项目和 '+view.value.tasks.length+' 项任务。'))return
 emit('save','work-apply',{...fields.value,work_version:view.value.version,confirmed:true},()=>{view.value=undefined})
}
</script>
<template>
 <details class="change">
  <summary>{{removed?'恢复选项':kind==='task'?'升级为项目':'删除或转换项目'}}</summary>
  <p v-if="maintenance&&!removed">维护任务须先解除本次执行关联。</p>
  <template v-else>
   <label>操作范围<select v-model="mode">
    <option v-for="key in removed?(grouped?['restore','group']:['restore']):kind==='task'?['promote']:['single','tree','cascade','demote']" :key="key" :value="key">{{labels[key]}}</option>
   </select></label>
   <label v-if="removed" class="check"><input type="checkbox" v-model="option">一并恢复已删除的上级项目，否则暂不归属</label>
   <label v-if="mode==='promote'" class="check"><input type="checkbox" v-model="option">保留原任务作为首项</label>
   <p v-if="removed">恢复不会覆盖新归属，也不自动加入今日计划。</p>
   <p v-else-if="mode==='single'">直接子项目提升一级，直属任务解除归属。</p>
   <p v-else-if="mode==='demote'||mode==='promote'">保留名称、说明、来源、目标和历史。被替换的原记录可在回收站查看。</p>
   <p v-else>仅处理所属子树，引用项目及外部关联任务保留。</p>
   <a-button :loading="busy" @click="preview">预览变更</a-button>
   <p role="alert" v-if="error">{{error}}</p>
   <section v-if="view">
    <h3>{{labels[mode]}}</h3>
    <p>项目 {{view.projects.length}} 项 · {{view.projects.join('、')||'无'}}</p>
    <p>任务 {{view.tasks.length}} 项 · {{view.tasks.join('、')||'无'}}</p>
    <p>影响目标 {{view.goals.length}} 项 · {{view.goals.join('、')||'无'}}</p>
    <p v-if="view.blocked.length" role="alert">请先移出子项目或处理未完成任务 · {{view.blocked.join('、')}}</p>
    <div class="drawer-actions"><a-button @click="view=undefined">取消变更</a-button>
     <a-button type="primary" :disabled="!!view.blocked.length" @click="apply">确认变更</a-button></div>
   </section>
  </template>
 </details>
</template>
<style scoped>
.change{margin:14px 0;overflow-wrap:anywhere}summary{cursor:pointer;padding:12px 0;color:#5734ba}
label{display:grid;gap:6px;min-width:0;margin:10px 0}.check{display:flex;align-items:center}
select{min-height:40px;max-width:100%;min-width:0;font:inherit}
</style>
