<script setup lang="ts">
import type {Decision} from './review'
const form=defineModel<Decision>({required:true})
defineProps<{followup?:boolean;purchase?:boolean;addition?:boolean}>()
</script>
<template>
<div class="decision-fields">
 <label>决策类型<select v-model="form.intent"><option v-for="t in ['计划内分批','固定计划','依据更新','减仓或退出','待核实','其他']" :key="t">{{t}}</option></select></label>
 <label>新增依据<textarea v-model="form.basis" maxlength="500" rows="2" placeholder="除价格变化外，哪些事实或预设条件支持这次决定？"/></label>
 <label v-if="purchase">预期变化<textarea v-model="form.expectation" maxlength="500" rows="2" placeholder="希望看到什么变化，何时能验证？"/></label>
 <template v-if="purchase&&addition">
  <label>空仓时仍愿意买入吗？<select v-model="form.fresh"><option value="">未回答</option><option>是</option><option>否</option><option>待核实</option></select></label>
  <label>若判断错误，账户能承受多少损失？<textarea v-model="form.impact" maxlength="500" rows="2" placeholder="写下可能损失和可承受范围"/></label>
  <label>符合原资金计划吗？<select v-model="form.aligned"><option value="">未回答</option><option>是</option><option>否</option><option>待核实</option></select></label>
 </template>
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
