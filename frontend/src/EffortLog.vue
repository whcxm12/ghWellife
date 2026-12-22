<script setup lang="ts">
import {ref} from 'vue'
import DurationFields from './DurationFields.vue'
import {duration,type Task} from './tasks'
const props=defineProps<{task:Task;today:string;busy:boolean}>()
const emit=defineEmits<{act:[action:string,fields:Record<string,unknown>,after:()=>void]}>()
const day=ref(props.today),minutes=ref<number|null>(null),note=ref('')
function submit(){
 if(!minutes.value||minutes.value<0)return
 emit('act','effort',{id:props.task.id,version:props.task.version,day:day.value,minutes:minutes.value,note:note.value},
 ()=>{minutes.value=null;note.value=''})
}
</script>
<template>
 <section>
  <h3>实际投入</h3>
  <p>预计 {{duration(task.estimate_minutes,'未估算')}} · 累计 {{duration(task.total_minutes)}} · 今日 {{duration(task.today_minutes)}}</p>
  <details v-if="task.effort.length"><summary>投入明细 · {{task.effort.length}} 笔</summary>
   <p v-for="(r,i) in task.effort" :key="i">{{r.day}} · {{duration(r.minutes)}} · {{r.note||'无说明'}}</p>
  </details>
  <p v-else>暂无投入明细，历史记录缺失时不计作零。</p>
  <form @submit.prevent="submit">
   <label>投入日期<input v-model="day" type="date" :max="today" required></label>
   <DurationFields label="本次投入" v-model="minutes"/>
   <label>投入说明<textarea v-model="note" maxlength="10000"/></label>
   <a-button html-type="submit" :loading="busy" :disabled="!minutes||minutes<0">登记投入</a-button>
  </form>
 </section>
</template>
<style scoped>
section{overflow-wrap:anywhere}form,label{display:grid;gap:8px;min-width:0;max-width:520px}
input,textarea{min-width:0;min-height:40px;max-width:100%}summary{padding:12px 0;cursor:pointer}
</style>
