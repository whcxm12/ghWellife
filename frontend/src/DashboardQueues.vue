<script setup lang="ts">
import {computed,onMounted,ref,nextTick} from 'vue'
import {useRoute} from 'vue-router'
import {request} from './api'
import {basePath} from './main'
type Groups=Record<string,{id:number;title:string;detail:string}[]>
const props=defineProps<{groups?:Groups}>()
const route=useRoute()
const filters:Record<string,string[]>={
 focus:['重点项目','projects','进行中或本期目标关联的未关闭项目'],
 soon:['近期到期','tasks','含今天在内七天，排除逾期、完成和取消'],
 late:['逾期任务','tasks','超过到期时间，排除完成和取消'],
 pending:['待确认项目','projects','等待确认成果'],
 ideas:['待整理想法','ideas','未转化且待整理'],
 carry:['待结转目标','goals','已结算，含剩余工作且尚未结转或停止']
}
const key=computed(()=>String(route.query.queue||''))
const filter=computed(()=>filters[key.value])
const rows=ref<Groups[string]>()
const error=ref('')
const links=ref<HTMLAnchorElement[]>([]),heading=ref<HTMLElement>()
function focus(id:string){(links.value.find(link=>link.id===id)||heading.value)?.focus()}
async function load(){
 error.value=''
 try{
  rows.value=(await request<{queues:Groups}>(basePath,'dashboard')).queues[key.value]
  await nextTick()
  focus(route.hash.slice(1)||'queue-heading')
 }catch(e){error.value=(e as Error).message}
}
onMounted(()=>{
 if(!props.groups)void load()
 else if(route.hash.startsWith('#queue-'))focus(route.hash.slice(1))
})
</script>
<template>
 <section v-if="groups" class="surface queues">
  <h2>项目与待办</h2>
  <router-link v-for="(f,k) in filters" :key="k" custom :to="'/'+f[1]+'/?queue='+k" v-slot="{href,navigate}">
   <a :href="href" ref="links" :id="'queue-'+k" :title="f[2]" @click="navigate">
   {{f[0]}} <b>{{groups[k]?.length??0}} 项 ›</b></a>
  </router-link>
 </section>
 <section v-else-if="filter" class="surface queues">
  <router-link :to="'/#queue-'+key">返回驾驶舱</router-link>
  <h1 tabindex="-1" id="queue-heading" ref="heading">{{filter[0]}}</h1><p>{{filter[2]}}</p>
  <p v-if="error" role="alert">{{error}} <a-button @click="load">重新读取</a-button></p>
  <p v-else-if="!rows" role="status">正在读取明细…</p>
  <p v-else-if="!rows.length">暂无符合条件的记录</p>
  <router-link v-for="item in rows" :key="item.id" :to="key==='ideas'?'/ideas/?idea='+item.id:'/'+filter[1]+'/'+item.id+'/'">
    {{item.title}} <span>{{item.detail}} ›</span>
  </router-link>
 </section>
</template>
<style scoped>
.queues{overflow-wrap:anywhere}.queues a{display:flex;justify-content:space-between;align-items:center;gap:10px;min-height:44px;border-bottom:var(--line)}.queues b{flex:none}
</style>
