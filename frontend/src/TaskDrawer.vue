<script setup lang="ts">
import {ref,watch,nextTick} from 'vue'
import {request} from './api'
import {basePath} from './main'
import {type Task,type Project,statusLabel} from './tasks'
const props=defineProps<{task:Task|null;projects:Project[];csrf:string}>()
const emit=defineEmits<{close:[];saved:[id:number];refresh:[]}>()
const editing=ref(false),busy=ref(false),error=ref(''),saved=ref(false)
type AuditEvent={id:string;at:string;operation:string;actor:string;platform:string;changed_fields:string[];undo_of:string|null}
const events=ref<AuditEvent[]>([]),auditBusy=ref(false),auditError=ref('')
const fieldLabels:Record<string,string>={title:'任务名称',description:'任务说明',project_id:'所属项目',planned_date:'计划执行日',due_at:'到期时间'}
const platformLabels:Record<string,string>={web:'网页端',feishu:'飞书聊天',system:'系统自动处理'}
async function loadAudit(){if(!props.task)return;const id=props.task.id;auditBusy.value=true;auditError.value='';try{const result=await request<{events:AuditEvent[]}>(basePath,'tasks/audit?task_id='+id);if(props.task?.id===id)events.value=result.events}catch(e){if(props.task?.id===id)auditError.value=(e as Error).message}finally{auditBusy.value=false}}
watch(()=>[props.task?.id,props.task?.version],()=>{events.value=[];if(props.task)loadAudit()})
async function undo(event:AuditEvent){if(!props.task)return;busy.value=true;auditError.value='';try{await request(basePath,'tasks/undo',{event_id:event.id,csrf_token:props.csrf});saved.value=true;emit('saved',props.task.id);await loadAudit()}catch(e){auditError.value=(e as Error).message}finally{busy.value=false}}
const form=ref({title:'',description:'',project_id:null as number|null,planned_date:'',due_at:''})
watch(()=>props.task?.id,()=>{editing.value=false;error.value='';saved.value=false})
function edit(){if(!props.task)return;form.value={title:props.task.title,description:props.task.description,project_id:props.task.project_id,planned_date:props.task.planned_date||'',due_at:(props.task.due_at||'').slice(0,16)};editing.value=true;error.value='';nextTick(()=>document.getElementById('edit-title')?.focus())}
function cancel(){editing.value=false;error.value='';nextTick(()=>document.getElementById('edit-task-button')?.focus())}
async function save(){if(!props.task)return;busy.value=true;error.value='';try{await request(basePath,'tasks/edit',{id:props.task.id,version:props.task.version,...form.value,csrf_token:props.csrf});editing.value=false;saved.value=true;emit('saved',props.task.id);await loadAudit()}catch(e){error.value=(e as Error).message}finally{busy.value=false}}
</script>
<template>
 <a-drawer :visible="!!task" width="min(560px, 100vw)" :footer="false" :mask-closable="!editing&&!busy" :esc-to-close="!busy" :closable="!busy" @cancel="emit('close')" :title="editing?'编辑任务':'任务详情'">
 <template v-if="task">
  <a-alert v-if="saved&&!editing" type="success" role="status">已保存，列表已更新。</a-alert>
  <a-alert v-if="error" type="error" role="alert">{{error}}</a-alert>
  <form v-if="editing" class="task-edit" @submit.prevent="save">
   <label for="edit-title">任务名称</label><a-input v-model="form.title" :input-attrs="{id:'edit-title',required:true}" :disabled="busy"/>
   <label for="edit-description">任务说明</label><textarea id="edit-description" v-model="form.description" :disabled="busy" rows="5"></textarea><small class="muted">可选，最多 10000 字，保留换行。</small>
   <label for="edit-project">所属项目</label><select id="edit-project" v-model="form.project_id" :disabled="busy"><option :value="null">未关联项目</option><option v-for="project in projects" :value="project.id" :key="project.id">{{project.title}}{{project.status==='completed'?'（已完成）':''}}</option></select>
   <label for="edit-planned">计划执行日</label><input id="edit-planned" type="date" v-model="form.planned_date" :disabled="busy"/>
   <label for="edit-due">到期时间（北京时间）</label><input id="edit-due" type="datetime-local" v-model="form.due_at" :disabled="busy"/>
   <div class="drawer-actions"><a-button html-type="submit" type="primary" :loading="busy">保存任务</a-button><a-button :disabled="busy" @click="cancel">取消编辑</a-button></div>
   <a-button v-if="error.includes('已变更')||error.includes('不存在')" :disabled="busy" @click="cancel();emit('refresh')">放弃输入并刷新</a-button>
  </form>
  <div v-else class="task-details"><div class="drawer-actions"><a-button id="edit-task-button" type="primary" @click="edit">编辑任务</a-button><router-link :to="'/tasks/'+task.id+'/'" custom v-slot="{href,navigate}"><a-button :href="href" @click="navigate($event);emit('close')">更多任务操作</a-button></router-link></div><h2>{{task.title}}</h2><dl><dt>任务说明</dt><dd class="plain-text">{{task.description||'暂无说明'}}</dd><dt>执行状态</dt><dd>{{statusLabel[task.status]||task.status}}</dd><dt>所属项目</dt><dd>{{projects.find(p=>p.id===task?.project_id)?.title||'未关联项目'}}</dd><dt>计划执行日</dt><dd>{{task.planned_date||'未安排'}}</dd><dt>到期时间（北京时间）</dt><dd>{{task.due_at?.replace('T',' ')||'未设置'}}</dd><dt>价值依据</dt><dd class="plain-text">{{task.value_basis||'未填写'}}</dd><dt>即时响应</dt><dd>{{task.immediate_response?'需要':'不需要'}}</dd><dt>下一步</dt><dd class="plain-text">{{task.next_action||'未填写'}}</dd><template v-if="task.maintenance"><dt>维护规则</dt><dd>{{task.maintenance.title}}<span v-if="task.maintenance.frequency==='completion_based'"> · 完成后 {{task.maintenance.interval_days}} 天</span></dd></template></dl><p class="muted">通过更多任务操作调整执行状态、价值依据、即时响应、下一步和象限。</p></div>
  <section v-if="!editing" aria-label="操作日志">
   <h3>操作日志</h3><p class="muted">仅记录修改字段，不显示字段值。退回会检查后续修改，成功后保留新日志。</p>
   <a-alert v-if="auditError" type="error" role="alert">{{auditError}}</a-alert>
   <a-button :loading="auditBusy" :disabled="busy" @click="loadAudit">刷新日志</a-button>
   <p v-if="!auditBusy&&!events.length">暂无编辑日志。</p>
   <ol class="audit-events"><li v-for="event in [...events].reverse()" :key="event.id">
    <p>{{new Date(event.at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}}（北京时间） · {{event.operation==='undo'?'退回':'编辑'}} · {{platformLabels[event.platform]||event.platform}} · {{event.actor==='owner'?'本人':event.actor}}</p>
    <p>任务 #{{task.id}} · {{event.changed_fields.map(field=>fieldLabels[field]||field).join('、')}}</p>
    <a-button v-if="event.operation==='edit'" :disabled="busy||events.some(item=>item.undo_of===event.id)" :loading="busy" @click="undo(event)">{{events.some(item=>item.undo_of===event.id)?'已退回':'退回此次编辑'}}</a-button>
   </li></ol>
  </section>
 </template>
 </a-drawer>
</template>

<style scoped>
.audit-events{padding-left:1.3rem;overflow-wrap:anywhere}.audit-events li{margin-block:1rem}
</style>
