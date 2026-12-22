<script setup lang="ts">
import {ref} from 'vue'
import type {Advisor} from './preferences'
import {goalAction} from './goals'
const props=defineProps<{models:Advisor[];csrf:string;project?:number}>()
const model=ref(''),busy=ref(false),error=ref('')
const result=ref<{content:string;basis:string[]}>()
async function generate(){
 if(busy.value||!model.value)return
 busy.value=true;error.value='';result.value=undefined
 try{
  result.value=await goalAction<{content:string;basis:string[]}>('work/advice',
    {scope:props.project?'project':'plan',id:props.project??null,model_id:model.value},props.csrf)
 }catch(e){error.value=(e as Error).message}
 finally{busy.value=false}
}
</script>
<template>
 <details class="surface advice">
  <summary>{{project?'AI 项目分析':'AI 计划建议'}}</summary>
  <p>仅供参考。向所选模型发送{{project?'项目和任务名称、计划结束日、状态、到期和延期记录':'计划和移出项名称、关联目标、象限、估时和可用时间'}}。不发送备注及附件。</p>
  <p v-if="!models.length">暂无可选模型，仍可手动安排。</p>
  <template v-else>
   <label>建议模型<select v-model="model" :disabled="busy"><option value="">请选择模型</option>
    <option v-for="m in models" :key="m.id" :value="String(m.id)">{{m.name}}</option>
   </select></label>
   <a-button :disabled="!model" :loading="busy" @click="generate">获取建议</a-button>
  </template>
  <p v-if="error" role="alert">{{error}}</p>
  <section v-if="result" aria-label="建议与依据">
   <p class="answer">{{result.content}}</p><h3>本次依据</h3>
   <ul><li v-for="(line,i) in result.basis" :key="i">{{line}}</li></ul>
   <a-button @click="result=undefined">放弃建议</a-button>
  </section>
 </details>
</template>
<style scoped>
.advice{margin:12px 0;overflow-wrap:anywhere;min-width:0}.advice summary{cursor:pointer;font-weight:600;min-height:32px}
.advice select{max-width:100%;min-height:36px;margin:4px}.answer{white-space:pre-wrap}
</style>
