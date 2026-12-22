<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {request} from './api'
import {basePath} from './main'
import type {Workspace} from './tasks-workspace'
import {statusLabel,type Task} from './tasks'
const props=defineProps<{rows:Task[];data:Workspace;csrf:string}>()
const emit=defineEmits<{save:[action:string,fields:Record<string,unknown>,after:()=>void]}>()
const picked=defineModel<number[]>({required:true})
const choices:Record<string,string>={planned_date:'修改计划日',due_at:'修改到期时间',project:'调整所属项目',goal:'关联目标',unlink:'解除目标关联',
 status:'修改状态',important:'设置重要性',urgent:'设置紧急性',today:'加入今日计划',delete:'移入回收站'}
type Row={id:number;title:string;message:string}
type Preview={token:string;valid:Row[];excluded:Row[];confirm:boolean}
const op=ref('planned_date'),value=ref(''),view=ref<Preview>(),error=ref(''),busy=ref(false),confirmed=ref(false)
const payload=computed(()=>({ids:[...picked.value],operation:op.value,value:String(value.value)}))
watch(payload,()=>{view.value=undefined;confirmed.value=false;error.value=''})
function clear(){picked.value=[];value.value=''}
async function preview(){
 view.value=undefined;confirmed.value=false;busy.value=true;error.value=''
 const draft=payload.value
 try{
  const result=await request<Preview>(basePath,'workspace/action',{action:'batch-preview',...draft,csrf_token:props.csrf})
  if(draft===payload.value)view.value=result
 }catch(e){error.value=(e as Error).message}
 finally{busy.value=false}
}
function apply(){
 if(!view.value)return
 emit('save','batch-apply',{...payload.value,token:view.value.token,confirmed:confirmed.value},clear)
}
</script>
<template>
 <section class="bulk">
  <div class="drawer-actions">
   <a-button v-if="rows.length" @click="picked=[...new Set([...picked,...rows.map(t=>t.id)])]">批选本页</a-button>
   <span role="status">跨页已选 {{picked.length}} 项</span><a-button v-if="picked.length" @click="clear">取消批选</a-button>
  </div>
  <form v-if="picked.length" @submit.prevent="preview">
   <label>批量操作<select v-model="op" @change="value=''"><option v-for="(label,k) in choices" :key="k" :value="k">{{label}}</option></select></label>
   <label v-if="op==='planned_date'||op==='due_at'">新日期（留空清除）<input :type="op==='due_at'?'datetime-local':'date'" v-model="value"></label>
   <label v-if="op==='today'">未来计划日<select v-model="value"><option value="">改为今天并加入</option><option value="keep">提前执行，保留原日期</option></select></label>
   <label v-if="op==='project'">新归属<select v-model="value"><option value="">无归属</option><option v-for="p in data.projects" :key="p.id" :value="String(p.id)">{{p.title}}</option></select></label>
   <label v-if="op==='goal'||op==='unlink'">目标选择<select v-model="value" required><option value="">请选择</option><option v-for="(v,k) in data.goal_names" :key="k" :value="String(k)">{{v}}</option></select></label>
   <label v-if="op==='status'">新状态<select v-model="value" required><option value="">请选择</option><option v-for="(v,k) in statusLabel" :key="k" :value="k">{{v}}</option></select></label>
   <label v-if="['important','urgent'].includes(op)">手动设置<select v-model="value" required><option value="">请选择</option><option value="yes">是</option><option value="no">否</option></select></label>
   <a-button html-type="submit" :loading="busy">预览批量影响</a-button>
   <p v-if="error" role="alert">{{error}}</p>
   <section v-if="view">
    <h3>{{choices[op]}} · 有效 {{view.valid.length}} 项 · 排除 {{view.excluded.length}} 项</h3>
    <p v-for="i in view.valid" :key="i.id">{{i.title}} · {{i.message}}</p>
    <p v-for="i in view.excluded" :key="i.id">排除 {{i.title}} · {{i.message}}</p>
    <label v-if="view.confirm" class="check"><input type="checkbox" v-model="confirmed">我已核对以上影响，确认继续</label>
    <div class="drawer-actions"><a-button @click="view=undefined">取消预览</a-button>
     <a-button type="primary" :disabled="!view.valid.length||view.confirm&&!confirmed" @click="apply">确认有效清单</a-button></div>
   </section>
  </form>
 </section>
</template>
<style scoped>
.bulk{overflow-wrap:anywhere;margin:12px 0}
form,label{display:grid;gap:8px;margin:10px 0;max-width:540px;min-width:0}
input,select{min-height:40px;min-width:0;max-width:100%;font:inherit}.check{display:flex;align-items:center}
</style>
