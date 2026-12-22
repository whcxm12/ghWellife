<script setup lang="ts">
import {duration,type Workload} from './tasks'
defineProps<{value:Workload}>()
</script>
<template>
 <section v-if="value" class="surface workload" aria-label="当日工作量">
  <p v-if="value.incomplete">历史数据不完整。无快照的投入仅按当前分日明细显示，不推算旧标签或预计用时。</p>
  <h3>当日工作量 · {{value.count}} 项</h3>
  <p>预计 {{duration(value.estimate,'未估算')}} · 实际 {{duration(value.actual,'未登记')}} · 待执行预计 {{duration(value.remaining,'暂无估时')}}</p>
  <p v-if="value.unknown">{{value.unknown}} 项未估算，预计量只含已登记任务。</p>
  <p v-if="value.over" role="status" class="danger-text">已超出每日可用时间 {{duration(value.capacity)}}</p>
  <details><summary>按标签查看</summary>
   <p>同一任务可属于多个标签，各标签统计结果不可直接相加。</p>
   <p v-if="!value.tags.length">暂无标签统计</p>
   <div v-for="tag in value.tags" :key="tag.name"><strong>{{tag.name}}</strong> · {{tag.count}} 项 · 预计 {{duration(tag.estimate,'未估算')}} · 实际 {{duration(tag.actual,'未登记')}}</div>
  </details>
 </section>
</template>
<style scoped>
.workload{min-width:0;overflow-wrap:anywhere;margin:12px 0}
summary{cursor:pointer;color:#5431ad;padding:10px 0}details div{border-top:1px solid #dedbe8;padding:10px 0}
</style>
