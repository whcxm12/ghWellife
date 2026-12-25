<script setup lang="ts">
import {ref,computed,watch} from 'vue'
import type {Rule} from './tasks-workspace'
const props=defineProps<{rules:Rule[];state:(r:Rule)=>string;schedule:(r:Rule)=>string}>()
const emit=defineEmits<{open:[id:number]}>()
const labels={daily:'每天',weekly:'每周',monthly:'每月',yearly:'每年',interval:'固定间隔',completion_based:'完成后计周期'}
const blank=()=>({title:'',state:'',kind:'',sort:''})
const f=ref(blank()),page=ref(1)
watch(f,()=>{page.value=1},{deep:true})
const rows=computed(()=>props.rules.filter(r=>r.title.toLowerCase().includes(f.value.title.trim().toLowerCase())&&
 (!f.value.kind||r.frequency===f.value.kind)&&(!f.value.state||props.state(r)===f.value.state))
 .sort((a,b)=>f.value.sort==='name'?a.title.localeCompare(b.title,'zh'):f.value.sort==='new'?b.id-a.id:a.id-b.id))
const pages=computed(()=>Math.max(1,Math.ceil(rows.value.length/20)))
watch(pages,n=>{page.value=Math.min(page.value,n)})
</script>
<template>
 <div class="filters">
  <label>查询规则名称<input v-model="f.title"></label>
  <label>频率筛选<select v-model="f.kind"><option value="">全部</option><option v-for="(v,k) in labels" :key="k" :value="k">{{v}}</option></select></label>
  <label>运行状态<select v-model="f.state"><option value="">全部</option><option v-for="s in [...new Set(rules.map(state))]" :key="s">{{s}}</option></select></label>
  <label>规则排序<select v-model="f.sort"><option value="">创建顺序</option><option value="new">最新优先</option><option value="name">名称</option></select></label>
  <a-button @click="f=blank()">重置查询</a-button>
 </div>
 <article v-for="r in rows.slice((page-1)*20,page*20)" :key="r.id" class="workspace-item">
  <a-button type="text" @click="emit('open',r.id)">{{r.title}}</a-button>
  <p>{{schedule(r)}} · 提前 {{r.lead_days}} 天生成</p><p>{{state(r)}} · 积压 {{r.backlog}} 期 · {{r.due_time}}</p>
 </article>
 <p v-if="!rows.length">{{rules.length?'没有匹配规则':'暂无维护规则'}}</p>
 <div v-if="pages>1" class="drawer-actions"><a-button :disabled="page<=1" @click="page--">上一页</a-button>{{page}} / {{pages}}<a-button :disabled="page>=pages" @click="page++">下一页</a-button></div>
</template>
<style scoped>
.filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(150px,100%),1fr));gap:12px;align-items:end;margin-top:16px}
label{display:grid;gap:4px;min-width:0}input,select{min-width:0;max-width:100%;min-height:40px;font:inherit}
article{overflow-wrap:anywhere;border-top:1px solid #dedbe8;margin-top:14px}
article button{height:auto;min-height:40px;max-width:100%;white-space:normal;overflow-wrap:anywhere}
</style>
