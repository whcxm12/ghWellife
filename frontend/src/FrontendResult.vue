<script setup lang="ts">
withDefaults(defineProps<{ status: number, retry?: boolean, offline?:boolean }>(), { retry: false })
defineEmits<{ retry: [] }>()
</script>

<template>
  <section class="surface frontend-result" aria-labelledby="result-title">
    <strong class="result-status">{{status}}</strong>
    <h1 id="result-title">{{ status === 404 ? '页面未找到' : status === 403 ? '无权访问' : '工作台暂不可用' }}</h1>
    <p>{{ status === 404 ? '这个页面或记录可能已移动或删除。' : status === 403 ? '当前会话无法访问这个页面。' : '请稍后重试。' }}</p>
    <a-space wrap>
      <a-button v-if="retry" type="primary" @click="$emit('retry')">重新加载</a-button>
      <router-link v-if="!offline" to="/">返回总驾驶舱</router-link>
      <router-link v-if="!offline" to="/daily-plan/">返回今日计划</router-link>
    </a-space>
  </section>
</template>

<style scoped>
.result-status{color:rgb(var(--primary-6));font-size:42px;display:block;margin-bottom:12px}
.frontend-result {
  max-width: 32rem;
  margin: clamp(1rem, 10vh, 5rem) auto;
}
.frontend-result a {
  color: #6439cb;
  text-decoration: underline;
}
</style>
