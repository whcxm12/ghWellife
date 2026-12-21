<script setup lang="ts">
import {computed} from 'vue'
import type {Goal} from './goals'
const props=defineProps<{goal:Goal;goals:Goal[];tree:boolean;path:number[]}>()
const children=computed(()=>props.tree?props.goals.filter(g=>g.parent_goal_id===props.goal.id&&!props.path.includes(g.id)):[])
</script>
<template>
 <li><router-link :to="'/goals/'+goal.id+'/'">{{goal.title}}</router-link>
  <div class="muted">{{goal.period}} · {{goal.progress}}</div>
  <details v-if="children.length"><summary>下级目标（{{children.length}}）</summary>
   <ul><GoalBranch v-for="g in children" :key="g.id" :goal="g" :goals="goals" tree :path="[...path,g.id]"/></ul>
  </details>
 </li>
</template>
<style scoped>
li{padding:10px 0;border-top:1px solid var(--color-border-2)}ul{padding-left:12px;list-style:none}summary,a{cursor:pointer;line-height:2.5}
</style>
