<script setup lang="ts">
import {ref} from 'vue'
import type {Task} from './tasks'
defineProps<{task:Task}>()
const emit=defineEmits<{save:[action:string,fields:Record<string,unknown>,after:()=>void]}>()
const operation=ref(''),keep=ref(false)
function act(t:Task,choice:string){
 emit('save','day-action',{operation:operation.value,choice,id:t.id,version:t.version},()=>{operation.value=''})
}
</script>
<template>
 <div v-if="!operation" class="day-actions">
  <a-button v-if="task.status!=='done'||task.day_target" @click="operation=task.day_target?'remove':'target'">{{task.day_target?'移除日目标':'设为日目标'}}</a-button>
  <a-button v-if="!task.in_plan&&task.status!=='done'" @click="operation='join'">加入今日计划</a-button>
  <span v-if="task.removed_today">今日已移出</span><span v-else-if="task.in_plan">在今日计划中</span>
 </div>
 <div v-else class="day-actions">
  <template v-if="operation==='remove'">
   <p>从今天关联的日目标中移除此任务，保留原任务。</p>
   <a-button @click="act(task,'keep')">移除目标，保留计划</a-button>
   <a-button @click="act(task,'remove')">同时移出今日计划</a-button>
  </template>
  <template v-else>
   <p v-if="task.removed_today">今天已手动移出，请重新选择。</p>
   <p v-if="['paused','waiting','cancelled'].includes(task.status)">加入计划将先恢复为待办。</p>
   <label v-if="task.planned_date>(task.today||'')">未来计划日<select v-model="keep"><option :value="false">改为今天</option><option :value="true">提前执行，保留原日期</option></select></label>
   <a-button type="primary" @click="act(task,keep?'keep':'join')">{{operation==='target'?'加入并设为日目标':'确认加入'}}</a-button>
   <a-button v-if="operation==='target'&&task.removed_today" @click="act(task,'only')">仅设目标</a-button>
  </template>
  <a-button @click="operation=''">取消</a-button>
 </div>
</template>
<style scoped>
.day-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:10px 0;min-width:0}
select,.arco-btn{max-width:100%;min-height:40px}label{min-width:0}
</style>
