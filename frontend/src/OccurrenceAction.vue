<script setup lang="ts">
import {ref} from 'vue'
import type {Task} from './tasks'
import type {Rule} from './tasks-workspace'
const props=defineProps<{task:Task;rule?:Rule}>()
const emit=defineEmits<{save:[action:string,fields:Record<string,unknown>,after:()=>void]}>()
const choice=ref(''),due=ref('')
function detach(){
 if(!window.confirm('保留任务与原期次记录，转为普通任务？'))return
 emit('save','occurrence-detach',{id:props.task.id,version:props.task.version,choice:choice.value,due:due.value},()=>{})
}
</script>
<template>
 <p v-if="task.original_rule_id">原维护规则 · {{task.original_rule_title}} · {{task.maintenance_due_date}} · 已解除执行关联</p>
 <details v-else-if="rule&&!rule.terminated">
  <summary>解除本次执行关联</summary>
  <p>原期次 {{task.maintenance_due_date}} 将保留，其他期次不变。</p>
  <template v-if="rule.frequency==='completion_based'&&task.status!=='done'">
   <label>后续安排<select v-model="choice"><option value="">请选择</option><option value="pause">暂停规则</option><option value="next">指定下次</option></select></label>
   <label v-if="choice==='next'">下次到期时间<input type="datetime-local" v-model="due"></label>
  </template>
  <a-button :disabled="rule.frequency==='completion_based'&&task.status!=='done'&&(!choice||choice==='next'&&!due)" @click="detach">确认解除关联</a-button>
 </details>
</template>
<style scoped>
details{overflow-wrap:anywhere;margin:16px 0}label,summary{display:block;margin:12px 0;cursor:pointer}
select,input,.arco-btn{max-width:100%;min-height:40px}
</style>
