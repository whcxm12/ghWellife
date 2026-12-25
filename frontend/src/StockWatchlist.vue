<script setup lang="ts">
import {ref} from 'vue'
import {request} from './api'
import {basePath} from './main'
const props=defineProps<{csrf:string}>()
const emit=defineEmits<{saved:[]}>()
const error=ref(''),message=ref(''),busy=ref(false)
const exchange=ref('SH'),code=ref(''),name=ref('')
async function watch(){error.value='';busy.value=true;try{await request(basePath,'stock/watch',{exchange:exchange.value,code:code.value,name:name.value,csrf_token:props.csrf});message.value='已加入自选；持仓大于零时显示在持有股';emit('saved')}catch(e){error.value=(e as Error).message}finally{busy.value=false}}
</script>
<template><a-card title="自选管理" class="market">
 <a-alert v-if="error" type="error" role="alert">{{error}}</a-alert><p v-if="message" role="status">{{message}}</p>
 <details><summary>主动加入自选</summary><form @submit.prevent="watch" class="watch-form"><label>交易所<select v-model="exchange" aria-label="自选交易所"><option>SH</option><option>SZ</option><option>BJ</option></select></label><label>股票代码<a-input v-model="code" aria-label="自选股票代码" :max-length="6"/></label><label>股票名称（可选）<a-input v-model="name" aria-label="自选股票名称"/></label><a-button html-type="submit" :loading="busy">加入自选</a-button></form></details>
</a-card></template>
<style scoped>
.market{min-width:0}.market p{overflow-wrap:anywhere}
.market details{margin:12px 0}.market summary{cursor:pointer;padding:8px 0}
.market label{display:grid;gap:6px;margin:10px 0;min-width:0}.watch-form{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(180px,100%),1fr));gap:12px;align-items:end;margin-top:8px}
.watch-form label{margin:0}
.watch-form select{width:100%;min-width:0;height:34px;border:var(--line);border-radius:6px;background:var(--color-fill-2);padding:0 8px;color:var(--ink)}
</style>
