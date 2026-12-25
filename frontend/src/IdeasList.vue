<script setup lang="ts">
import {useRoute} from 'vue-router'
import {computed,ref,watch} from 'vue'
import type {IdeaRecord,Workspace} from './tasks-workspace'
const props=defineProps<{data:Workspace;busy:boolean;recycle?:boolean}>()
const emit=defineEmits<{save:[action:string,fields:Record<string,unknown>,after:()=>void];task:[idea:IdeaRecord]}>()
const blank=()=>({q:'',date:'',state:'common',converted:'',sort:'new'})
const f=ref(blank()),page=ref(1),current=ref(0),text=ref(''),target=ref<number|null>(null),kind=ref('task')
const states:Record<string,string>={pending:'待整理',converted:'已转化',saved:'暂存',archive:'已归档'}
const filtered=computed(()=>{
 const {q,date,state,converted,sort}=f.value
 return props.data.idea_records.filter(i=>{
  if(!!i.deleted_at!==!!props.recycle)return false
  if(props.recycle)return true
  if(state==='common'?!['pending','converted'].includes(i.state):state&&i.state!==state)return false
  if(converted&&(converted==='yes')!==!!(i.tasks.length+i.projects.length))return false
  return (!date||date===i.created_at.slice(0,10))&&i.text.toLowerCase().includes(q.trim().toLowerCase())
 }).sort((a,b)=>sort==='new'?b.id-a.id:a.id-b.id)
})
const pages=computed(()=>Math.max(1,Math.ceil(filtered.value.length/20)))
const rows=computed(()=>filtered.value.slice((page.value-1)*20,page.value*20))
watch(f,()=>{page.value=1},{deep:true})
watch(pages,n=>{page.value=Math.min(page.value,n)})
function open(i:IdeaRecord){
 current.value=current.value===i.id?0:i.id;text.value=i.text;target.value=null
}
const route=useRoute()
watch(()=>route.query.idea,id=>{
 const i=props.data.idea_records.find(v=>!v.deleted_at&&v.id===Number(id))
 if(i&&!props.recycle){f.value.state='';f.value.q=i.text;current.value=i.id;text.value=i.text}
},{immediate:true})
function change(item:IdeaRecord,operation:string){
 if(operation==='delete'&&!window.confirm('确认将想法移入回收站？已转化的任务与项目都会保留。'))return
 const fields={id:item.id,revision:item.revision,operation,target:target.value,text:text.value}
 emit('save','idea-change',fields,()=>{target.value=null;if(!operation.startsWith('link'))current.value=0})
}
</script>
<template>
 <section class="ideas">
  <div class="filters" v-if="!recycle">
   <label>想法关键词<input v-model="f.q"></label>
   <label>创建日<input type="date" v-model="f.date"></label>
   <label>处理状态<select v-model="f.state"><option value="common">待整理和已转化</option><option value="">全部</option>
    <option v-for="(label,k) in states" :key="k" :value="k">{{label}}</option></select></label>
   <label>是否转化<select v-model="f.converted"><option value="">不限</option><option value="yes">已转化</option><option value="no">未转化</option></select></label>
   <label>排列顺序<select v-model="f.sort"><option value="new">最新优先</option><option value="old">最早优先</option></select></label>
   <a-button @click="f=blank()">重置查询</a-button>
  </div>
  <article v-for="i in rows" :key="i.id">
   <p class="plain-text">{{i.text}}</p>
   <p class="muted">{{states[i.state]}} · {{i.created_at?.slice(0,10)||'创建日未记录'}} · 任务 {{i.tasks.length}} · 项目 {{i.projects.length}}</p>
   <a-button v-if="recycle" @click="change(i,'restore')">恢复想法</a-button>
   <template v-else>
    <div class="drawer-actions"><a-button :aria-expanded="current===i.id" @click="open(i)">{{current===i.id?'收起详情':'想法详情'}}</a-button>
     <a-button @click="emit('task',i)">建立任务</a-button><router-link :to="'/ideas/'+i.id+'/new-project/'">建立项目</router-link></div>
    <section v-if="current===i.id">
     <label>修改原文<textarea v-model="text" maxlength="10000"/></label>
     <div class="drawer-actions">
      <a-button :disabled="!text.trim()||busy" @click="change(i,'edit')">保存原文</a-button>
      <a-button @click="change(i,'saved')">暂存</a-button><a-button @click="change(i,'archive')">归档</a-button>
      <a-button @click="change(i,'pending')">移回常用</a-button>
      <a-button status="danger" @click="change(i,'delete')">删除想法</a-button>
     </div>
     <h3>转化及关联结果</h3>
     <p v-for="id in i.tasks" :key="'t'+id">任务 · <router-link :to="'/tasks/'+id+'/'">{{data.tasks.find(t=>t.id===id)?.title||'已移入回收站 #'+id}}</router-link></p>
     <p v-for="id in i.projects" :key="'p'+id">项目 · <router-link :to="'/projects/'+id+'/'">{{data.projects.find(p=>p.id===id)?.title||'#'+id}}</router-link></p>
     <div class="filters">
      <label>关联类型<select v-model="kind" @change="target=null"><option value="task">任务</option><option value="project">项目</option></select></label>
      <label>已有事项<select v-model="target"><option :value="null">请选择</option>
       <option v-for="v in kind==='task'?data.tasks:data.projects" :key="v.id" :value="v.id">{{v.title}}</option></select></label>
      <a-button :disabled="!target" @click="change(i,'link-'+kind)">添加关联</a-button>
     </div>
    </section>
   </template>
  </article>
  <p v-if="!rows.length">{{recycle?'暂无已删除想法':data.ideas.length?'没有匹配的想法':'暂无记录'}}</p>
  <div v-if="pages>1" class="drawer-actions"><a-button :disabled="page===1" @click="page--">上一页</a-button>
   {{page}} / {{pages}}<a-button :disabled="page>=pages" @click="page++">下一页</a-button></div>
 </section>
</template>
<style scoped>
.ideas{overflow-wrap:anywhere;min-width:0}.filters{margin-bottom:16px;display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(min(160px,100%),1fr));align-items:end}
article{padding:16px 0;border-top:1px solid var(--color-border-2)}label{display:grid;gap:6px;min-width:0}
input,textarea,select{font:inherit;padding:8px;min-height:40px;min-width:0;max-width:100%;border-radius:6px;border:1px solid #dedbe8}
button,a{min-height:40px}a{display:inline-flex;align-items:center}
</style>
