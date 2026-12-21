<script setup lang="ts">
import type {GoalAuditEvent} from './goals'
defineProps<{events:GoalAuditEvent[];busy:boolean}>()
defineEmits<{undo:[id:string]}>()
import {time,label} from './audit-display'
import UndoButton from './UndoButton.vue'
</script>
<template>
<section class="goal-audit">
  <h2>改动日志</h2><p v-if="!events.length">暂无改动日志</p>
  <ol><li v-for="event in [...events].reverse()" :key="event.id">
    <p>{{time(event.at)}} · {{label(event.platform)}} · {{label(event.operation)}}{{label(event.object_type,'记录')}}
     <span v-if="String(event.object_id)!==event.object_type"> #{{event.object_id}}</span></p>
    <details><summary>查看变更字段</summary><p>{{event.changed_fields.map(k=>label(k,'其他字段')).join('、')}}</p></details>
    <UndoButton v-if="event.operation==='edit'" :busy="busy" :undone="events.some(e=>e.undo_of===event.id)"
      :impact="'将恢复'+time(event.at)+'编辑前的'+event.changed_fields.map(k=>label(k,'相关内容')).join('、')+'。'" @confirm="$emit('undo',event.id)"/>
  </li></ol>
</section>
</template>
<style scoped>
.goal-audit{min-width:0;background:white;border:1px solid var(--color-border-2);border-radius:6px;padding:20px;overflow-wrap:anywhere}.goal-audit ol{padding-left:20px}.goal-audit li{border-bottom:1px solid var(--color-border-2);padding-bottom:12px}
</style>
