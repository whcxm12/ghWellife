<script setup lang="ts">
import {ref,watch} from 'vue'
import {useRoute} from 'vue-router'
import FrontendResult from './FrontendResult.vue'
import {request,RequestError} from './api'
import {basePath} from './main'
import {type Section} from './module-pages'
import ModuleSections from './ModuleSections.vue'
const props=defineProps<{csrf:string}>(),route=useRoute()
interface Page {title:string;sections:Section[];actions:{key:string;label:string;description:string;model_selection:boolean}[];models:{id:number;name:string}[]}
const page=ref<Page|null>(null),status=ref(0),error=ref(''),message=ref(''),busy=ref(false),model=ref('')
const path=()=>route.path.replace(/^\//,'')
async function load(){page.value=await request<Page>(basePath,'module?path='+encodeURIComponent(path()))}
async function run(action:string){
 if(busy.value)return
 busy.value=true;error.value='';message.value=''
 try{
   await request(basePath,'module/action',{path:path(),action,model_id:model.value,csrf_token:props.csrf})
   message.value='操作成功，记录已保存'
   try{await load()}catch(e){
     page.value=null;status.value=e instanceof RequestError?e.status:503
     message.value='操作已保存，重新加载只会读取结果。'
   }
 }catch(e){
   if(e instanceof RequestError && e.accessDenied){page.value=null;status.value=403}
   else error.value=(e as Error).message
 }finally{busy.value=false}
}
async function refresh(){
 page.value=null;status.value=0;error.value='';message.value=''
 try{await load()}catch(e){status.value=e instanceof RequestError?e.status:503}
}
watch(()=>route.path,refresh,{immediate:true})
</script>
<template><p v-if="message && status" role="status">{{message}}</p><FrontendResult v-if="status" :status="status" :retry="status >= 500" @retry="refresh"/><section v-else class="module-page"><p v-if="!page" role="status">正在读取模块…</p><a-alert class="workspace-alert" v-if="error" type="error" role="alert">{{error}}</a-alert><template v-if="page"><div class="page-heading"><h1>{{page.title}}</h1></div><p v-if="message" role="status">{{message}}</p>
<a-card v-for="action in page.actions" :key="action.key" :title="action.label" class="module-action"><p class="muted">{{action.description}}</p>
<form @submit.prevent="run(action.key)"><template v-if="action.model_selection"><label :for="'module-model-'+action.key">本次使用的模型</label><a-select v-model="model" :id="'module-model-'+action.key" aria-label="本次使用的模型" placeholder="选择模型">
<a-option v-for="m in page.models" :key="m.id" :value="String(m.id)"><span class="module-option">{{m.name}}</span></a-option></a-select></template>
<a-button type="primary" html-type="submit" :loading="busy" :disabled="action.model_selection&&!model">{{action.label}}</a-button></form></a-card>
<ModuleSections :sections="page.sections"/></template></section></template>
