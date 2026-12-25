<script setup lang="ts">
import {ref,computed,watch} from 'vue'
import {sourceLabel,statusLabel,type Task} from './tasks'
import type {Workspace} from './tasks-workspace'
const props=defineProps<{data:Workspace;rows:Task[]}>()
defineEmits<{open:[task:Task];toggle:[task:Task];detail:[task:Task]}>()
const picked=defineModel<number[]>('picked',{required:true})
import {columnNames as labels} from './preferences'
const keys=Object.keys(labels),defaults=()=>keys.slice(0,8)
const storage='task-table-v1'+(props.data.settings.edits.list?'-'+props.data.settings.edits.list:'')
function read(){
 try{
  const saved=JSON.parse(localStorage.getItem(storage)||'null')
  if(Array.isArray(saved)&&saved.every(k=>keys.includes(k)))return [...new Set<string>(saved)]
 }catch{ /* storage unavailable */ }
 return props.data.settings.areas.list.columns.slice()
}
const visible=ref(read()),error=ref('')
watch(visible,value=>{
 try{localStorage.setItem(storage,JSON.stringify(value))}
 catch{error.value='无法保存列偏好，当前页面仍可使用。'}
},{deep:true})
function up(i:number){
 const [item]=visible.value.splice(i,1)
 visible.value.splice(i-1,0,item)
}
const project=computed(()=>new Map(props.data.projects.map(p=>[p.id,p.title])))
function cells(t:Task):Record<string,unknown>{
 const late=t.overdue?Math.ceil((Date.parse(props.data.date)-Date.parse(t.due_at.slice(0,10)))/86400000):0
 return {owner:project.value.get(t.project_id||0),goal:t.goal_ids.map(i=>props.data.goal_names[i]).join('、'),
  status:statusLabel[t.status],priority:t.priority.label||props.data.quadrants[String(t.priority.quadrant)],
  plan:t.planned_date,due:t.due_at.replace('T',' '),late,description:t.description,weight:t.weight,
  linked:t.linked_projects.map(id=>project.value.get(id)).join('、'),
  entry:sourceLabel(t,props.data.projects),
  created:t.created_at?.slice(0,16).replace('T',' '),completed:t.completed_at?.slice(0,16).replace('T',' '),next:t.next_action}
}
const records=computed(()=>props.rows.map(t=>({t,values:cells(t),tags:props.data.tags.filter(tag=>t.tag_ids.includes(tag.id))})))
</script>
<template>
 <details><summary>显示列与顺序</summary>
  <div class="fields">
   <span v-for="(k,i) in [...visible,...keys.filter(key=>!visible.includes(key))]" :key="k">
    <label><input type="checkbox" :value="k" v-model="visible">{{labels[k]}}</label>
    <button v-if="i>0&&i<visible.length" :aria-label="'上移'+labels[k]" @click="up(i)">↑</button>
   </span>
   <a-button @click="visible=defaults()">恢复默认列</a-button>
  </div><p v-if="error" role="alert">{{error}}</p>
 </details>
 <div v-if="rows.length" class="scroll" tabindex="0" aria-label="任务明细">
  <table><thead><tr><th>完成</th><th>名称</th><th v-for="k in visible" :key="k">{{labels[k]}}</th><th>操作</th></tr></thead>
   <tbody><tr v-for="{t,values,tags} in records" :key="t.id" :data-task-id="t.id" class="workspace-item">
    <td><label class="completion"><input type="checkbox" :disabled="t.status==='cancelled'||(t.status==='done'&&t.maintenance?.frequency==='completion_based')" :checked="t.status==='done'" :aria-label="'完成：'+t.title" @click.prevent="$emit('toggle',t)"><span>完成</span></label></td>
    <td><label class="pick"><input type="checkbox" :aria-label="'批选：'+t.title" v-model="picked" :value="t.id">批选</label><button class="task-name" @click="$emit('open',t)">{{t.title}}</button>
     <small v-if="t.schedule_conflict" class="danger-text">排期冲突</small></td>
    <td v-for="k in visible" :key="k" :class="[k,{ 'danger-text':t.overdue&&k==='due'}]" :data-label="labels[k]">
     <template v-if="k==='tags'">
      <span v-for="tag in tags" :key="tag.id" class="tag" :style="{borderColor:tag.color}">{{tag.name}}{{tag.active?'':'（已停用）'}}</span>
      <span v-if="!tags.length">—</span>
     </template>
     <template v-else>{{values[k]===''||values[k]==null?'—':values[k]}}</template>
    </td>
    <td><a-button class="task-action" @click="$emit('detail',t)">任务操作</a-button></td>
   </tr></tbody>
  </table>
 </div>
</template>
<style scoped>
.pick{display:flex;align-items:center;gap:6px;min-height:36px;font-size:13px;color:#60677d}
.completion span{display:none}
summary{cursor:pointer;line-height:42px;color:var(--accent)}.fields,.fields span,.fields label{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.fields{gap:10px 18px;padding:12px}.fields button{min-width:32px;min-height:34px;cursor:pointer}
.scroll{overflow:auto;max-width:100%}table{border-spacing:0;width:100%;font-size:14px;text-align:left}
td,th{background:var(--paper);border-bottom:1px solid var(--color-border-2);padding:12px 8px;overflow-wrap:anywhere;min-width:110px;max-width:245px}
th{background:#f5f6fa;color:#444965}tr.workspace-item{display:table-row}
td:first-child,th:first-child{min-width:56px;width:56px;position:sticky;left:0;z-index:1;text-align:center}
td:nth-child(2),th:nth-child(2){position:sticky;left:56px;min-width:165px;z-index:1;box-shadow:3px 0 5px #2030570a}
td:last-child,th:last-child{position:sticky;right:0;box-shadow:-3px 0 6px #2030570c}
.task-name{font:inherit;color:#5734ba;font-weight:600;cursor:pointer;background:none;border:0;text-align:left;max-width:100%;overflow-wrap:anywhere}
.tag{display:inline-block;padding:3px 6px;border-left:4px solid;background:#f4f5f9;margin:2px;max-width:100%}
@media(max-width:768px){
 .completion{display:grid;justify-items:center;align-content:start;gap:3px;color:var(--quiet);font-size:12px;padding-top:8px}
 .completion span{display:block}
 .completion input,.pick input{margin:0}
 table,tbody{display:block}thead{display:none}tr.workspace-item{display:grid;grid-template-columns:36px minmax(0,1fr);padding:10px 0}
 tr.workspace-item td{position:static;min-width:0;max-width:none;grid-column:2;border:0;padding:4px;box-shadow:none;width:auto}
 tr.workspace-item td:first-child{grid-column:1;grid-row:1}td:nth-child(2){grid-row:1}td.tags{grid-row:2}
 td[data-label]::before{content:attr(data-label)' · ';color:#60677d}
 button,.fields label{min-height:40px}input{width:20px;height:20px}
}
</style>
