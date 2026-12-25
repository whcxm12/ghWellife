<script setup lang="ts">
import {type Section,pageRoute} from './module-pages'
defineProps<{sections:Section[]}>()
</script>
<template>
 <div class="module-grid">
  <a-card v-for="(section,index) in sections" :key="index" :title="section.title">
   <p v-if="section.summary" class="muted">{{section.summary}}</p>
   <a-progress v-if="section.progress!=null" :percent="section.progress" aria-label="任务完成进度">
    <template #text>{{Math.round(section.progress*100)}}%</template>
   </a-progress>
   <a-empty v-if="!section.items.length" description="暂无记录"/>
   <ul class="module-items">
    <li v-for="(item,i) in section.items" :key="i">
     <div>
      <strong>{{item.title}}</strong>
      <p v-if="item.status">{{item.status}}</p>
      <a-tag v-if="item.emphasis" color="purple">{{item.emphasis}}</a-tag>
     </div>
     <router-link v-if="item.link_label" :to="pageRoute(item.detail_path)">{{item.link_label}}</router-link>
    </li>
   </ul>
  </a-card>
 </div>
</template>
