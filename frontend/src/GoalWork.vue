<script setup lang="ts">
import {computed,ref,nextTick} from 'vue'
import TaskDrawer from './TaskDrawer.vue'
import {request} from './api'
import {basePath} from './main'
import type {Workspace} from './tasks-workspace'
import {type Work,type GoalsData,workCount,emptyWork} from './goals'
const props=defineProps<{data:GoalsData;csrf:string;goal?:number}>()
const w=defineModel<Work>({required:true})
const workspace=ref<Workspace>(),editing=ref(false),error=ref(''),busy=ref(false)
async function draft(){
 busy.value=true;error.value=''
 try{
  workspace.value=await request<Workspace>(basePath,'workspace')
  await nextTick()
  editing.value=true
 }catch(e){error.value=(e as Error).message}
 finally{busy.value=false}
}
const count=computed(()=>workCount(w.value))
const tasks=computed(()=>props.data.tasks.filter(t=>w.value.tasks.includes(t.id)))
const projects=computed(()=>props.data.projects.filter(p=>w.value.projects.includes(p.id)))
function toggle(id:string){
 if(w.value.moves.includes(id))w.value.moves=w.value.moves.filter(m=>m!==id)
}
</script>
<template>
 <details class="work">
  <summary>复用或新建任务、项目 · 已选 {{count}} 项</summary>
  <p>单项直接关联，多项组成新项目。下列新建内容随目标一起保存。</p>
  <fieldset v-if="data.tasks.length"><legend>已有任务</legend>
   <label v-for="t in data.tasks" :key="t.id"><input type="checkbox" v-model="w.tasks" :value="t.id" @change="toggle('t'+t.id)">{{t.title}} · #{{t.id}}</label>
  </fieldset>
  <fieldset v-if="data.projects.length"><legend>已有项目</legend>
   <label v-for="p in data.projects" :key="p.id"><input type="checkbox" v-model="w.projects" :value="p.id" @change="toggle('p'+p.id)">{{p.title}} · #{{p.id}}</label>
  </fieldset>
  <div class="drawer-actions">
   <a-button :loading="busy" @click="draft">从目标新建任务</a-button>
   <a-button @click="w.new_projects.push('')">从目标新建项目</a-button>
  </div>
  <p v-if="error" role="alert">{{error}}</p>
  <TaskDrawer :defaults="workspace.settings.areas.task" :date="workspace.date" v-if="workspace" :goals="Object.fromEntries(Object.entries(workspace.goal_names).filter(([id])=>Number(id)!==goal))"
   :tags="workspace.tags" :projects="workspace.projects" :csrf="csrf" :create="editing?'draft':''"
   :task="null" :loading="false" load-error="" @draft="row=>w.new_tasks.push(row)" @close="editing=false"/>
  <div v-for="(row,i) in w.new_tasks" :key="'t'+i">新任务 · {{row.title}} · {{row.project_id?'保留原归属':'无原归属'}}
   <a-button @click="w.new_tasks.splice(i,1)">移除新任务</a-button></div>
  <div v-for="(_,i) in w.new_projects" :key="'p'+i"><label>新项目名称<input v-model="w.new_projects[i]" required maxlength="500"></label>
   <a-button @click="w.new_projects.splice(i,1)">移除新项目</a-button></div>
  <section v-if="count>1">
   <h3>组合预览</h3>
   <label>组合项目名称<input v-model="w.title" maxlength="500" required></label>
   <p v-for="t in tasks" :key="t.id">{{t.title}} · {{!t.project_id?'归入新项目':w.moves.includes('t'+t.id)?'移动到新项目':'保留所属，关联计入'}}
    <label v-if="t.project_id"><input v-model="w.moves" type="checkbox" :value="'t'+t.id">移动任务「{{t.title}}」</label>
   </p>
   <p v-for="p in projects" :key="p.id">{{p.title}} · {{!p.parent_project_id?'成为子项目':w.moves.includes('p'+p.id)?'移为子项目':'引用并保留原树'}}
    <label v-if="p.parent_project_id"><input v-model="w.moves" type="checkbox" :value="'p'+p.id">移动项目「{{p.title}}」</label>
   </p>
   <p>新任务 {{w.new_tasks.length}} 项按归属加入组合，新项目 {{w.new_projects.length}} 项作为子项目。</p>
  </section>
  <a-button v-if="count" @click="w=emptyWork()">取消组合</a-button>
 </details>
</template>
<style scoped>
.work{min-width:0;overflow-wrap:anywhere;margin:10px 0}
summary{cursor:pointer;color:#5734ba;padding:12px 0}
fieldset{min-width:0;max-height:220px;overflow:auto;border:1px solid #dad9e9;margin:12px 0}
label{display:flex;flex-wrap:wrap;gap:6px;align-items:center;min-height:40px}
input:not([type=checkbox]){min-width:0;max-width:100%;min-height:40px}
</style>
