<script setup lang="ts">
import {ref,onMounted} from 'vue'
import {request} from './api'
import {basePath} from './main'
import ModuleSections from './ModuleSections.vue'
import {type Section} from './module-pages'
const sections=ref<Section[]>([]),error=ref(''),loading=ref(true)
async function load() {
 loading.value=true;error.value=''
 try { sections.value=(await request<{sections:Section[]}>(basePath,'dashboard')).sections }
 catch(e) { error.value=(e as Error).message }
 finally { loading.value=false }
}
onMounted(load)
</script>
<template><section><div class="page-heading"><div><h1>总驾驶舱</h1><p class="muted">聚焦今日主要任务与各模块进展</p></div></div><a-alert v-if="error" type="error" role="alert">{{error}} <a-button size="small" @click="load">重试</a-button></a-alert><p v-if="loading" role="status">正在读取统计…</p><ModuleSections v-else :sections="sections"/></section></template>
