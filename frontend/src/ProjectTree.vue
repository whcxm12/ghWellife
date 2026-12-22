<script setup lang="ts">
import {computed,ref,nextTick,watch} from 'vue'
import type {Workspace} from './tasks-workspace'
type Project=Workspace['projects'][number]
const props=defineProps<{data:Workspace;project?:Project|null;busy:boolean;error:string}>()
const emit=defineEmits<{save:[action:string,payload:Record<string,unknown>,after:()=>void];refresh:[]}>()
const blank=()=>({title:'',description:'',purpose:'',expected_outcome:'',planned_start:'',planned_end:'',parent_project_id:null as number|null})
const form=ref(blank()),editing=ref(false),preview=ref(false),version=ref(''),message=ref('')
const titleInput=ref<HTMLInputElement>(),trigger=ref<{$el:HTMLButtonElement}>()
const map=computed(()=>new Map(props.data.projects.map(p=>[p.id,p])))
function ancestors(id:number|null){
 const items:Project[]=[]
 while(id!==null){
  const p=map.value.get(id)
  if(!p||items.includes(p))break
  items.unshift(p)
  id=p.parent_project_id
 }
 return items
}
const rows=computed(()=>{
 const ordered:{item:Project;level:number}[]=[]
 const pending=props.data.projects.filter(p=>!p.parent_project_id).reverse().map(item=>({item,level:0}))
 while(pending.length){
  const row=pending.pop()!
  ordered.push(row)
  for(const item of props.data.projects.filter(p=>p.parent_project_id===row.item.id).reverse())
   pending.push({item,level:row.level+1})
 }
 return ordered
})
const children=computed(()=>props.data.projects.filter(p=>p.parent_project_id===props.project?.id))
const descendants=computed(()=>props.data.projects.filter(p=>ancestors(p.parent_project_id).some(a=>a.id===props.project?.id)))
const name=(id:number|null)=>id?map.value.get(id)?.title:'顶层'
const status:Record<string,string>={active:'进行中',not_started:'未开始',completed:'已完成'}
const initial=ref(blank()),returnFocus=ref(false)
function edit(keep=false){
 const p=props.project
 const updated=p?{title:p.title,purpose:p.purpose,expected_outcome:p.expected_outcome,description:p.description,
  planned_start:p.planned_start,planned_end:p.planned_end,parent_project_id:p.parent_project_id}:blank()
 const draft={...updated}
 if(keep)for(const key of Object.keys(updated) as (keyof typeof updated)[]){
  if(form.value[key]!==initial.value[key])Object.assign(draft,{[key]:form.value[key]})
 }
 form.value=draft;initial.value=updated
 editing.value=true;message.value='';preview.value=false;version.value=props.data.project_version
 nextTick(()=>titleInput.value?.focus())
}
function close(){
 editing.value=false;preview.value=false
 returnFocus.value=true
}
watch([returnFocus,()=>props.busy],()=>{
 if(returnFocus.value&&!props.busy){
  nextTick(()=>trigger.value?.$el.focus())
  returnFocus.value=false
 }
},{flush:'post'})
watch(()=>props.project?.id,close)
const stale=computed(()=>props.data.project_version!==version.value)
function submit(){
 const p=props.project,f=form.value
 if(!f.title.trim()){message.value='请填写项目名称';titleInput.value?.focus();return}
 if(f.planned_end&&f.planned_start>f.planned_end){message.value='结束日期不能早于开始日期';return}
 if(p&&ancestors(f.parent_project_id).some(a=>a.id===p.id)){message.value='此调整会形成循环，项目关系未改变';return}
 if(stale.value){message.value='项目层级已变化，请重新打开编辑并核对。';return}
 if(p&&p.parent_project_id!==f.parent_project_id&&!preview.value){preview.value=true;return}
 emit('save',p?'project-edit':'project-create',{...f,tree_version:version.value,...(p?{id:p.id}:{})},close)
}
const linked=ref(0),counted=ref(false),override=ref('')
const options=computed(()=>props.data.tasks.filter(t=>t.project_id!==props.project?.id))
function selectTask(id:number){
 linked.value=id
 const row=props.project?.task_links?.find(l=>l.task_id===id)
 counted.value=!!row?.counted;override.value=String(row?.weight??'')
}
watch(()=>props.project?.id,()=>selectTask(0))
function saveLink(remove=false){
 if(!props.project||!linked.value)return
 emit('save','project-link',{id:props.project.id,task_id:linked.value,tree_version:props.data.project_version,
 counted:counted.value,link_weight:String(override.value),remove},()=>selectTask(0))
}
</script>
<template>
 <section class="surface tree">
  <div class="panel-heading">
   <h2>{{project?.title||'项目树'}}</h2>
   <a-button ref="trigger" type="primary" :disabled="editing" @click="edit()">{{project?'编辑项目':'新建项目'}}</a-button>
  </div>
  <form v-if="editing" class="task-edit" @submit.prevent="submit" @input="preview=false;message=''" @keydown.esc.prevent="close">
   <label>项目名称<input ref="titleInput" v-model="form.title" maxlength="500" aria-required="true"/></label>
   <label>母项目<select v-model="form.parent_project_id" @change="preview=false">
    <option :value="null">顶层</option><option v-for="p in data.projects" :key="p.id" :value="p.id">{{p.title}} · #{{p.id}}</option>
   </select></label>
   <label>项目目的<textarea v-model="form.purpose"/></label>
   <label>说明<textarea v-model="form.description"/></label>
   <label>预期成果<textarea v-model="form.expected_outcome"/></label>
   <label>计划开始<input v-model="form.planned_start" type="date"/></label>
   <label>计划结束<input v-model="form.planned_end" type="date"/></label>
   <a-alert v-if="message" type="warning" role="alert">{{message}}</a-alert>
   <a-alert v-if="preview&&project" role="status">
    {{project.title}} 从「{{name(project.parent_project_id)}}」移至「{{name(form.parent_project_id)}}」。
    随同移动 {{descendants.length}} 个下级项目，保留原有直属任务。
   </a-alert>
   <div class="drawer-actions">
    <a-button @click="close">取消编辑</a-button>
    <a-button v-if="stale" @click="edit(true)">保留输入并重新核对</a-button>
    <a-button v-else html-type="submit" type="primary" :loading="busy">{{preview?'确认移动':'保存项目'}}</a-button>
   </div>
   <p v-if="error" role="alert">{{error}} <a-button @click="emit('refresh')">重新核对</a-button></p>
  </form>
  <template v-if="project">
   <p>母项目 · {{name(project.parent_project_id)}}　{{status[project.status]}}</p>
   <p>说明 · {{project.description||'未填写'}}</p>
   <p>计划 · {{project.planned_start||'未安排'}} 至 {{project.planned_end||'未安排'}}</p>
   <section v-if="project.progress" class="progress">
    <h3>项目及下级汇总 · {{project.progress.percent==null?'暂无有效任务':project.progress.percent+'%'}}</h3>
    <p>完成 {{project.progress.done}} / {{project.progress.count}} 项 · 权重 {{project.progress.done_weight}} / {{project.progress.weight}}</p>
    <h3>跨项目关联</h3>
    <template v-for="link in project.task_links" :key="link.task_id">
     <button v-if="options.some(t=>t.id===link.task_id)" class="link" @click="selectTask(link.task_id)">
      {{options.find(t=>t.id===link.task_id)?.title}} · {{link.counted?'计入 · '+(link.weight??'沿用原权重'):'仅跟踪'}}
     </button>
    </template>
    <form class="task-edit" @submit.prevent="saveLink()">
     <label>关联已有任务<select v-model="linked" @change="selectTask(linked)">
      <option :value="0">请选择任务</option>
      <option v-for="t in options" :key="t.id" :value="t.id">{{t.title}} · #{{t.id}}</option>
     </select></label>
     <label class="check"><input type="checkbox" v-model="counted">计入项目进度</label>
     <label v-if="counted">关联权重<input type="number" v-model="override" step="any" placeholder="沿用原权重"></label>
     <div class="drawer-actions"><a-button html-type="submit" type="primary" :disabled="!linked||busy">保存关联</a-button>
     <a-button v-if="project.task_links?.some(l=>l.task_id===linked)" @click="saveLink(true)">解除关联</a-button></div>
    </form>
   </section>
   <div>子项目 · {{children.length}}</div>
   <router-link v-for="p in children" :key="p.id" :to="'/projects/'+p.id+'/'">{{p.title}}</router-link>
  </template>
  <template v-else>
   <article v-for="{item,level} in rows" :key="item.id" :style="{paddingLeft:Math.min(5,level)*14+'px'}">
    <router-link :to="'/projects/'+item.id+'/'">{{item.title}}</router-link>
    <span>第 {{level+1}} 层 · {{status[item.status]}} · 直属完成 {{item.completed_count}} / {{item.task_count}} · 汇总 {{item.progress?.percent==null?'暂无有效任务':item.progress.percent+'%'}}</span>
   </article>
   <a-empty v-if="!rows.length" description="暂无项目"/>
  </template>
 </section>
</template>
<style scoped>
.tree{overflow-wrap:anywhere;margin-bottom:16px}
article{padding:12px 0;border-bottom:1px solid var(--color-border-2)}
.tree a{display:block;line-height:1.8;font-weight:600;color:#5734ba;padding:6px 0}
.tree span{font-size:13px;color:#60677d}
form{max-width:700px;margin:8px 0 24px}
label{display:grid;gap:5px;min-width:0}
input,select{min-width:0;width:100%;font:inherit;padding:8px;border:1px solid #dedbe8;border-radius:6px}
.check{display:flex;align-items:center}.check input{width:18px;height:18px}
.link{border:none;padding:10px;cursor:pointer;background:#f3f1ff;color:#5036aa;margin:4px;max-width:96%;overflow-wrap:anywhere}
</style>
