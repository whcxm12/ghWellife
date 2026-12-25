<script setup lang="ts">
import {ref,computed} from 'vue'
import type {GoalsData,Goal} from './goals'
import {parents,kinds,period} from './period'
import {statusLabel} from './tasks'
const props=defineProps<{goal:Goal;data:GoalsData;busy:boolean;checking:boolean}>()
const emit=defineEmits<{save:[action:string,payload:Record<string,unknown>,message:string]}>()
const g=props.goal
const editing=ref(false),live=ref(false)
const title=ref(g.title),criterion=ref(g.completion_criterion),parent=ref(g.parent_goal_id)
const kind=ref(g.period_type),day=ref(g.snapshot?period(g.period_type,g.start,1).start:g.start)
const span=computed(()=>day.value?period(kind.value,day.value):null)
const tasks=ref([...g.task_ids]),projects=ref([...g.project_ids])
const remaining=g.snapshot?.tasks.filter(t=>(g.included||g.task_ids).includes(t.id)&&!['done','cancelled'].includes(t.status))||[]
const ids=ref(remaining.map(t=>t.id))
const pending=ref<{name:string;payload:Record<string,unknown>;message:string}>()
function save(name:string,fields:Record<string,unknown>,message:string){
 pending.value={name,payload:{id:g.id,work_version:props.data.work_version,...fields},message}
 verify()
}
function verify(){
 const p=pending.value
 if(p)emit('save',p.name,p.payload,p.message)
}
function change(operation:string){
 const what=operation==='delete'?'删除本期目标，保留原事项':operation==='stop'?'不再结转本期余项':'取消本期目标，保留记录'
 if(window.confirm(what+'？'))save('goal-action',{operation},'已'+what)
}
function submit(){
 if(!span.value)return
 const fields={title:title.value,period_type:kind.value,period:span.value.period}
 if(g.snapshot)save('goal-carry',{...fields,ids:ids.value},'已结转并复用原任务')
 else save('goal-edit',{...fields,parent_goal_id:parent.value,completion_criterion:criterion.value,ids:tasks.value,projects:projects.value},'目标已更新')
}
</script>
<template>
 <section class="cycle">
  <template v-if="goal.snapshot">
   <h3>期末结果 · {{goal.progress}}</h3>
   <label><input v-model="live" type="checkbox">查看当前进展</label>
   <p v-if="live">当前进展 · {{goal.latest?.progress}}</p>
   <ul v-else><li v-for="t in goal.snapshot.tasks" :key="t.id">
    {{t.title}} · {{statusLabel[t.status]}} · 权重 {{t.weight||1}} · {{goal.snapshot.projects.find(p=>p.id===t.project_id)?.title||'无项目'}}
    {{goal.snapshot.tags.filter(tag=>t.tag_ids?.includes(tag.id)).map(tag=>tag.name).join('、')}}
   </li></ul>
   <router-link v-if="goal.carried_to" :to="'/goals/'+goal.carried_to+'/'">查看结转目标</router-link>
   <p v-else-if="goal.stopped">已选择不继续</p>
   <template v-else-if="remaining.length">
    <a-button @click="editing=true">结转未完成任务</a-button><a-button @click="change('stop')">不继续</a-button>
   </template>
  </template>
  <template v-else-if="!goal.cancelled_at">
   <a-button @click="editing=true">编辑目标</a-button>
   <a-button @click="change('cancel')">取消目标</a-button>
  </template>
  <a-button status="danger" @click="change('delete')">删除本期目标</a-button>
  <form v-if="editing" @submit.prevent="submit">
   <fieldset :disabled="busy||checking">
    <legend>{{goal.snapshot?'复用原任务':'只修改目标，原事项名称不变'}}</legend>
    <label>目标显示名<input required v-model="title"></label>
    <label>目标周期<select v-model="kind" @change="parent=null"><option v-for="(label,k) in kinds" :value="k" :key="k">{{label}}</option></select></label>
    <label>所属日期<input type="date" required v-model="day" @change="parent=null"></label>
    <p>{{span?.period}}</p>
    <template v-if="goal.snapshot">
     <label v-for="t in remaining" :key="t.id"><input type="checkbox" :value="t.id" v-model="ids">{{t.title}}</label>
    </template>
    <template v-else>
     <label>完成标准<textarea v-model="criterion" required/></label>
     <label>上级目标<select v-model="parent"><option :value="null">独立目标</option>
      <option v-for="p in span?parents(data.goals,span).filter(i=>i.id!==goal.id&&!i.snapshot&&!i.cancelled_at):[]" :value="p.id" :key="p.id">{{p.title}}</option>
     </select></label>
     <p>关联项目</p>
     <label v-for="p in data.projects" :key="p.id"><input type="checkbox" :value="p.id" v-model="projects">{{p.title}}</label>
     <p>关联任务</p>
     <label v-for="t in data.tasks" :key="t.id"><input type="checkbox" :value="t.id" v-model="tasks">{{t.title}}</label>
    </template>
    <a-button type="primary" html-type="submit" :disabled="!!goal.snapshot&&!ids.length">{{goal.snapshot?'确认结转':'保存目标修改'}}</a-button>
    <a-button @click="editing=false">取消</a-button>
   </fieldset>
  </form>
  <a-button v-if="checking&&pending" @click="verify">核实目标操作</a-button>
 </section>
</template>
<style scoped>
.cycle{overflow-wrap:anywhere;min-width:0}fieldset{min-width:0;border:1px solid #ddd;border-radius:8px;margin:8px 0}
label{display:block;margin:8px 0;min-height:40px}
label>input:not([type=checkbox]),label>select,label>textarea{display:block;width:100%;max-width:640px;margin-top:6px}
input,select,textarea{min-height:40px;max-width:100%;vertical-align:middle}
.arco-btn{margin:4px 6px 4px 0;min-height:40px}
</style>
