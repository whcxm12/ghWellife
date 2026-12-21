<script setup lang="ts">
import {ref} from 'vue'
import {request,RequestError} from './api'
import {basePath} from './main'
import {fieldText,fieldLabels,type Field} from './task-edit'
const props=defineProps<{taskId:number;eventId:string}>()
const emit=defineEmits<{denied:[message:string]}>()
type Changes=Partial<Record<Field,{before:string|number|boolean|null;after:string|number|boolean|null}>>
const changes=ref<Changes|null>(null)
const loading=ref(false),error=ref('')
async function toggle(){
 if(changes.value){changes.value=null;return}
 if(loading.value)return
 loading.value=true
 error.value=''
 try{
  const path='tasks/audit?task_id='+props.taskId+'&event_id='+encodeURIComponent(props.eventId)
  changes.value=(await request<{changes:Changes}>(basePath,path)).changes
 }catch(e){
  if(e instanceof RequestError&&e.accessDenied)emit('denied',e.message)
  else error.value='无法读取变更详情，请重试。'
 }finally{loading.value=false}
}
</script>
<template>
 <a-button :loading="loading" size="small" :aria-expanded="!!changes" @click="toggle">{{changes?'收起前后值':'查看前后值'}}</a-button>
 <p v-if="error" role="alert">{{error}}</p>
 <div v-if="changes">
  <p v-if="!Object.keys(changes).length">历史数据不完整，未记录前后值。</p>
  <section v-for="(change,key) in changes" :key="key">
   <strong>{{fieldLabels[key]}}</strong>
   <div class="plain-text">修改前 · {{fieldText(change?.before)}}</div>
   <div class="plain-text">修改后 · {{fieldText(change?.after)}}</div>
  </section>
 </div>
</template>
