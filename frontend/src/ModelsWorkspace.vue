<script setup lang="ts">
import {time,label} from './audit-display'
import OwnerChanges from './OwnerChanges.vue'
import UndoButton from './UndoButton.vue'
import {ref,onMounted} from 'vue'
import {useReceipt} from './use-receipt'
import {request,RequestError} from './api'
import {basePath} from './main'
const revision=ref(''),conflict=ref(false),pending=ref('')
const {send,verifying}=useReceipt()
const props=defineProps<{csrf:string}>()
interface Model {id:number;name:string;base_url:string;model:string;sort_order:number;auto_summary_allowed:boolean;has_api_key:boolean}
interface Audit {undo_of:string|null;object_id:number|string;id:string;at:string;platform:string;operation:string;changed_fields:string[]}
const events=ref<Audit[]>([])
const models=ref<Model[]>([]),loading=ref(true),loadError=ref(''),error=ref(''),message=ref(''),busy=ref(false)
const blank=()=>({id:null as number|null,name:'',base_url:'',api_key:'',model:'',sort_order:'1',auto_summary_allowed:false})
const form=ref(blank()),opened=ref(false)
async function load(){const data=await request<{revision:string;models:Model[];audit_events:Audit[]}>(basePath,'models');revision.value=data.revision;models.value=data.models;events.value=data.audit_events.slice().reverse()}
async function undo(eventId:string){busy.value=true;error.value='';try{pending.value=eventId;await send({event_id:eventId,csrf_token:props.csrf},'models/undo');cancel();message.value='模型普通配置已退回，密钥保持当前配置';await loadWorkspace()}catch(e){error.value=(e as Error).message}finally{busy.value=false}}
function edit(m:Model){error.value='';message.value='';form.value={id:m.id,name:m.name,base_url:m.base_url,api_key:'',model:m.model,sort_order:String(m.sort_order),auto_summary_allowed:m.auto_summary_allowed};opened.value=true}
function cancel(){conflict.value=false;form.value=blank();error.value='';opened.value=false}
async function save(){busy.value=true;error.value='';message.value='';try{pending.value='';await send({...form.value,revision:revision.value,csrf_token:props.csrf},'models/save');cancel();message.value='模型配置已保存';await loadWorkspace()}catch(e){
 if(e instanceof RequestError&&e.status===409){
  conflict.value=true
  try{await load()}catch{await loadWorkspace()}
 }
 error.value=(e as Error).message
}finally{busy.value=false}}
async function loadWorkspace() {
 loading.value=true;loadError.value=''
 try { await load() }
 catch(e) { events.value=[];models.value=[];cancel();loadError.value=(e as Error).message }
 finally { loading.value=false }
}
onMounted(loadWorkspace)
</script>
<template><section class="model-settings"><div class="page-heading"><div><h1>模型设置</h1><p class="muted">手动调用可选择任一模型，自动总结仅使用已授权模型，并按顺序回退。</p></div>
<a-button type="primary" :disabled="busy||loading||!!loadError" @click="cancel();message='';opened=true">新增模型</a-button>
</div><a-alert class="workspace-alert" v-if="error&&!opened" type="error" role="alert">{{error}}</a-alert><p v-if="verifying&&!opened"><a-button @click="undo(pending)">核实模型退回</a-button></p><p v-if="message" role="status">{{message}}</p><p v-if="loading" role="status">正在读取模型设置…</p><a-alert class="workspace-alert" v-else-if="loadError" type="error" role="alert">{{loadError}} <a-button size="small" @click="loadWorkspace">重试</a-button></a-alert><div v-else class="module-grid"><a-drawer :visible="opened" width="min(480px,100vw)" :footer="false" :esc-to-close="!busy&&!verifying" :closable="!busy&&!verifying" :mask-closable="false" @cancel="cancel" :title="form.id?'编辑模型':'新增模型'">
<a-alert class="workspace-alert" v-if="error&&opened" type="error" role="alert">{{error}}</a-alert><section v-if="conflict" class="model-conflict">
 <p>最新配置</p><p v-for="m in models.filter(m=>!form.id||m.id===form.id)" :key="m.id">{{m.name}} · {{m.model}} · {{m.base_url}} · 顺序 {{m.sort_order}} · {{m.auto_summary_allowed?'已授权':'未授权'}}</p>
 <a-button @click="cancel">重新载入并返回列表</a-button>
 </section>
 <form :inert="verifying||conflict" @submit.prevent="save" class="model-form"><label for="model-name">配置名称</label><a-input v-model="form.name" :input-attrs="{id:'model-name',required:true,maxlength:4096}"/><label for="model-url">API 地址</label><a-input v-model="form.base_url" :input-attrs="{id:'model-url',required:true,maxlength:4096}" placeholder="https://api.example.invalid/v1"/><label for="model-key">API 密钥{{form.id?'（留空保留原值）':''}}</label><a-input-password v-model="form.api_key" :input-attrs="{id:'model-key',autocomplete:'new-password',required:!form.id,maxlength:4096}"/><label for="model-id">模型标识</label><a-input v-model="form.model" :input-attrs="{id:'model-id',required:true,maxlength:4096}"/><template v-if="form.id"><label for="model-order">调用顺序</label><a-input v-model="form.sort_order" :input-attrs="{id:'model-order',inputmode:'numeric',required:true}"/></template><a-checkbox v-model="form.auto_summary_allowed">允许自动总结使用此模型</a-checkbox><p class="muted">密钥不会回显。仅在明确授权后，自动总结才可向此模型发送既有最小数据范围。</p><div class="actions"><a-button type="primary" html-type="submit" :loading="busy">保存模型</a-button><a-button :disabled="busy" @click="cancel">取消编辑</a-button></div></form><a-button v-if="verifying" @click="save">核实模型保存</a-button></a-drawer>

<a-card title="已保存模型"><a-empty v-if="!models.length" description="尚未配置模型"/><ol class="module-items"><li v-for="m in models" :key="m.id"><div><strong>{{m.sort_order}}. {{m.name}}</strong><p>{{m.model}}</p><p class="muted">{{m.base_url}}</p><a-tag :color="m.auto_summary_allowed?'green':'gray'">{{m.auto_summary_allowed?'已获准自动总结':'未获准自动总结'}}</a-tag><p class="muted">{{m.has_api_key?'密钥已配置':'尚无密钥'}}</p></div><a-button :disabled="busy" :aria-label="'编辑 '+m.name" @click="edit(m)">编辑</a-button></li></ol></a-card>
<a-card title="模型改动日志" class="model-audit"><a-empty v-if="!events.length" description="暂无改动"/><ol class="module-items"><li v-for="event in events" :key="event.id"><div><strong>{{label(event.operation)}}模型 #{{event.object_id}}</strong>
<p>{{time(event.at)}} · {{label(event.platform)}}</p>
<details><summary>查看变更字段</summary><p>{{event.changed_fields.map(k=>label(k,'其他字段')).join('、')}}</p></details>
<UndoButton v-if="event.operation==='edit' && event.changed_fields.some(field=>!field.startsWith('credential_'))"
 :busy="busy" :undone="events.some(e=>e.undo_of===event.id)" :impact="'将恢复模型 #'+event.object_id+' 此次编辑前的普通配置，保留当前密钥。'+(event.changed_fields.includes('sort_order')?'其他模型的调用顺序也会一起恢复。':'')" @confirm="undo(event.id)"/></div></li></ol><p class="muted">退回仅恢复普通字段；后续模型修改会阻止退回。</p></a-card></div><OwnerChanges v-if="!loading&&!loadError" :csrf="csrf"/></section></template>
