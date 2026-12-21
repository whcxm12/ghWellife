<!-- 工作簿预览和入账回执共用同一组步骤。 -->
<script setup lang="ts">
defineProps<{current:1|2|3|4}>()
</script>

<template>
  <a-steps class="import-steps" size="small" :current="current" :status="current===4?'finish':'process'">
    <a-step title="选择文件"/>
    <a-step title="预览补齐"/>
    <a-step title="确认入账"/>
    <a-step title="回执"/>
  </a-steps>
</template>

<style scoped>
@media(max-width:768px){
  .import-steps{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
  .import-steps :deep(.arco-steps-item){padding:0;flex:auto}
  .import-steps :deep(.arco-steps-item-title){font-size:12px}
}
</style>
