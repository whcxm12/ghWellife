<script setup lang="ts">
import type {GoalAuditEvent} from './goals'
defineProps<{events:GoalAuditEvent[];busy:boolean}>()
defineEmits<{undo:[id:string]}>()
const source=(platform:string)=>({web:'网页',feishu:'飞书',system:'系统'}[platform]||platform)
const operation=(value:string)=>({create:'新增',edit:'编辑',undo:'退回',draft:'生成草稿',replace_draft:'覆盖草稿',cancel:'取消草稿',cancel_draft:'取消草稿',confirm:'确认草稿',generate:'定时生成',pending:'生成待补'}[value]||value)
</script>
<template>
<section class="goal-audit"><h2>改动日志</h2><p class="muted">退回前会检查后续业务记录；存在后续改动时需先核对更正影响。</p><p v-if="!events.length">暂无改动日志</p><ol><li v-for="event in [...events].reverse()" :key="event.id"><p>{{event.at}} · {{source(event.platform)}} · {{operation(event.operation)}} · {{event.object_type}} #{{event.object_id}}</p><p>字段：{{event.changed_fields.join('、')}}</p><a-button v-if="event.operation==='edit'" :disabled="busy || events.some(e=>e.undo_of===event.id)" size="small" @click="$emit('undo',event.id)">退回此次编辑</a-button></li></ol></section>
</template>
<style scoped>
.goal-audit{min-width:0;background:white;border:1px solid var(--color-border-2);border-radius:6px;padding:20px;overflow-wrap:anywhere}.goal-audit ol{padding-left:20px}.goal-audit li{border-bottom:1px solid var(--color-border-2);padding-bottom:12px}
</style>
