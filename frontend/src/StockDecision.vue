<script setup lang="ts">
import type {Decision} from './review'
const form=defineModel<Decision>({required:true})
defineProps<{followup?:boolean}>()
</script>
<template>
<div class="decision-fields">
 <label>决策类型<select v-model="form.intent"><option v-for="t in ['计划内分批','固定计划','依据更新','减仓或退出','待核实','其他']" :key="t">{{t}}</option></select></label>
 <label>新增依据<textarea v-model="form.basis" maxlength="500" rows="2" placeholder="即使没有原仓位，哪些事实仍支持这次决定？"/></label>
 <label>失效条件<textarea v-model="form.invalid" maxlength="500" rows="2" placeholder="什么变化会让我重新评估？"/></label>
 <label>周期累计投入上限（元）<input v-model="form.budget" inputmode="decimal" maxlength="17" placeholder="未设上限"/></label>
 <label>下次复核日期<input v-model="form.due" type="date"/></label>
 <label v-if="followup" class="done"><input type="checkbox" v-model="form.reviewed"/> 本次复核已完成</label>
</div>
</template>
<style scoped>
.decision-fields{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(min(225px,100%),1fr));margin:12px 0}
.decision-fields label{display:grid;align-content:start;gap:5px;min-width:0}
.decision-fields label.done{display:flex;align-items:center}
input:not([type=checkbox]),textarea,select{width:100%;min-width:0;box-sizing:border-box;padding:8px;font:inherit;color:var(--ink);background:var(--color-fill-2);border:1px solid var(--color-border-2);border-radius:6px}
</style>
