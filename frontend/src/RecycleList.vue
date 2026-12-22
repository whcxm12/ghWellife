<script setup lang="ts">
import {computed,ref} from 'vue'
import type {Workspace} from './tasks-workspace'
import WorkChange from './WorkChange.vue'
const props=defineProps<{data:Workspace;csrf:string}>()
const emit=defineEmits<{save:[action:string,fields:Record<string,unknown>,after:()=>void]}>()
const kind=ref(''),q=ref(''),day=ref('')
const rows=computed(()=>{
 const d=props.data
 return [
  ...d.removed_rules.map(r=>({kind:'rule' as const,owner:null,...r})),
  ...d.removed_goals.map(g=>({kind:'goal' as const,owner:null,...g})),
  ...d.deleted.map(t=>({kind:'task' as const,owner:t.project_id,...t})),
  ...d.removed_projects.map(p=>({kind:'project' as const,owner:p.parent_project_id,...p})),
  ...d.idea_records.filter(i=>i.deleted_at).map(i=>({kind:'idea' as const,owner:null,title:i.text,...i}))
 ].filter(t=>(!kind.value||kind.value===t.kind)&&t.title.toLowerCase().includes(q.value.trim().toLowerCase())
   &&(!day.value||t.deleted_at.slice(0,10)===day.value)).sort((a,b)=>b.deleted_at.localeCompare(a.deleted_at))
})
function owner(id:number|null){
 return [...props.data.projects,...props.data.removed_projects].find(p=>p.id===id)?.title||'无'
}
</script>
<template>
 <section class="surface">
  <div class="filters">
   <label>回收类型<select v-model="kind"><option value="">全部</option><option value="task">任务</option><option value="project">项目</option><option value="idea">想法</option><option value="rule">维护规则</option><option value="goal">目标</option></select></label>
   <label>回收关键词<input v-model="q"></label><label>删除日期<input v-model="day" type="date"></label>
   <a-button @click="q='';kind='';day=''">重置查询</a-button>
  </div>
  <p v-if="!rows.length">暂无匹配记录</p>
  <article v-for="row in rows" :key="row.kind+row.id">
   <h3>{{ {goal:'目标',rule:'维护规则',idea:'想法',task:'任务',project:'项目'}[row.kind]}} · {{row.title}}</h3>
   <p>删除时间 {{row.deleted_at.slice(0,16).replace('T',' ')}} · 原归属 {{owner(row.owner)}}</p>
   <a-button v-if="row.kind==='goal'" @click="emit('save','goal-action',{id:row.id,operation:'restore',work_version:data.work_version},()=>{})">恢复目标</a-button>
   <a-button v-else-if="row.kind==='rule'" @click="emit('save','rule-action',{id:row.id,operation:'restore',rule_version:row.rule_version,day:'',clock:'',effect:'none',option:false},()=>{})">恢复规则并保持暂停</a-button>
   <a-button v-else-if="row.kind==='idea'" @click="emit('save','idea-change',{id:row.id,operation:'restore',text:'',target:null,revision:row.revision},()=>{})">恢复想法</a-button>
   <WorkChange v-else removed :id="row.id" :kind="row.kind" :grouped="row.grouped" :csrf="csrf" @save="(a,f,done)=>emit('save',a,f,done)"/>
  </article>
 </section>
</template>
<style scoped>
article{overflow-wrap:anywhere;border-top:1px solid #dedbe8;margin-top:14px}
.filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(160px,100%),1fr));gap:12px;align-items:end}
label{display:grid;gap:6px;min-width:0}select,input{min-width:0;max-width:100%;font:inherit;min-height:40px}
</style>
