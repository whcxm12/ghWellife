<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {kinds,period,remember} from './period'
import type {Goal} from './goals'
import GoalBranch from './GoalBranch.vue'
const props=defineProps<{goals:Goal[];today:string}>()
const kind=defineModel<string>('kind',{required:true}),day=defineModel<string>('day',{required:true})
const query=ref(''),status=ref(''),page=ref(1),sort=ref('new'),tree=ref(false)
const range=computed(()=>period(kind.value,day.value||props.today))
const group=computed(()=>props.goals.filter(g=>g.period_type===kind.value&&g.start===range.value.start))
const matches=computed(()=>group.value.filter(g=>g.title.includes(query.value.trim())&&
 (!status.value||g.done===(status.value==='done'))).sort((a,b)=>sort.value==='name'?a.title.localeCompare(b.title,'zh'):b.id-a.id))
watch([matches,tree],()=>page.value=1)
watch(kind,remember)
function move(n:number){day.value=period(kind.value,day.value||props.today,n).start}
function clear(){query.value='';status.value='';sort.value='new';page.value=1}
</script>
<template>
 <section class="panel periods"><h2>周期目标</h2>
  <div class="filters">
   <label>目标名称查询<input v-model="query" type="search"></label>
   <label>查询周期<select v-model="kind"><option v-for="(v,k) in kinds" :key="k" :value="k">{{v}}目标</option></select></label>
   <label>指定日期<input type="date" v-model="day" min="0001-01-01" max="9999-12-31"></label>
   <label>完成状态<select v-model="status"><option value="">全部</option><option value="done">已达成</option><option value="open">未达成</option></select></label>
   <label>排序<select v-model="sort"><option value="new">最新登记</option><option value="name">名称升序</option></select></label>
  </div>
  <div class="actions"><a-button @click="move(-1)">上一{{kinds[kind]}}</a-button><a-button @click="day=today">回到当前</a-button><a-button @click="move(1)">下一{{kinds[kind]}}</a-button>
   <a-button @click="clear();day=today">重置</a-button>
   <a-button :aria-pressed="tree" @click="tree=!tree">{{tree?'列表视图':'层级视图'}}</a-button></div>
  <p role="status">{{range.start}} 至 {{range.end}}（北京时间） · 共 {{group.length}} 项，已达成 {{group.filter(g=>g.done).length}} 项，匹配 {{matches.length}} 项</p>
  <ul v-if="matches.length"><GoalBranch v-for="goal in matches.slice((page-1)*10,page*10)" :key="goal.id" :goal="goal" :path="[goal.id]" :tree="tree" :goals="goals"/></ul>
  <div v-else>暂无目标 <a-button @click="clear">清除条件</a-button></div>
  <div v-if="matches.length>10" class="actions"><a-button :disabled="page===1" @click="page--">上一页</a-button>{{page}} / {{Math.ceil(matches.length/10)}}<a-button :disabled="page*10>=matches.length" @click="page++">下一页</a-button></div>
 </section>
</template>
<style scoped>
.periods{grid-column:1/-1}.filters{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(min(150px,100%),1fr))}
label{display:grid;gap:4px}input,select{width:100%;min-width:0;height:40px}.actions{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0;align-items:center}ul{list-style:none;padding:0}
</style>
