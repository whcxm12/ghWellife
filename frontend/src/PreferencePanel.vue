<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {kinds} from './period'
import {columnNames,type Areas} from './preferences'
import type {Workspace} from './tasks-workspace'
import TagSettings from './TagSettings.vue'

const props=defineProps<{data:Workspace;busy:boolean}>()
const emit=defineEmits<{save:[action:string,fields:Record<string,unknown>,after:()=>void]}>()
type Area=keyof Areas
const labels:Record<Area,string>={plan:'今日计划',priority:'优先级',task:'任务管理',tags:'标签管理',rule:'维护规则',goal:'目标管理',summary:'每日总结',list:'列表偏好'}
const names:Record<string,string>={limit:'计划件数',rocks:'大石头',time:'时间',capacity:'可用分钟',hours:'紧急小时数',due:'默认到期',
 estimate:'预计分钟',weight:'权重',lead:'提前天数',kind:'周期',remind:'期末提醒',size:'每页数量',view:'视图',preset:'默认筛选',columns:'显示列',order:'标签顺序'}
const selected=ref<Area>('plan')
const original=computed(()=>props.data.settings)
function fresh():Areas{return JSON.parse(JSON.stringify(original.value.areas))}
const form=ref(fresh()),reset=ref<boolean>()
const conflict=ref(false)
watch(original,()=>{
 const retained=reset.value===false?form.value[selected.value]:undefined
 conflict.value=!!retained
 form.value=fresh()
 if(retained)Object.assign(form.value[selected.value],retained)
 reset.value=undefined
})
const values=computed(()=>reset.value?original.value.defaults[selected.value]:form.value[selected.value])
const differences=computed(()=>{
 const previous=Object.entries(original.value.areas[selected.value])
 return Object.entries(values.value).map(([k,v])=>({name:names[k],before:describe(k,previous.find(p=>p[0]===k)?.[1]),after:describe(k,v)}))
})
function describe(k:string,v:unknown){
 if(Array.isArray(v))return v.map(i=>k==='columns'?columnNames[i]:props.data.tags.find(t=>t.id===i)?.name).join('、')||'无'
 if(typeof v==='boolean')return v?'开启':'关闭'
 if(k==='preset')return props.data.task_filters.find(t=>t.id===v)?.name||'未完成'
 const options:Record<string,string>={...kinds,list:'列表',quadrants:'四象限'}
 return options[String(v)]||String(v??'')||'未设置'
}
function preview(){
 if((form.value.plan.capacity as unknown)==='')form.value.plan.capacity=null
 if((form.value.task.estimate as unknown)==='')form.value.task.estimate=null
 reset.value=false
}
function confirm(){
 if(reset.value===undefined)return
 emit('save','preferences',{area:selected.value,values:values.value,settings_version:original.value.version,option:reset.value},()=>{reset.value=undefined})
}
</script>
<template>
 <section class="surface preferences">
  <nav aria-label="设置分区"><a-button v-for="(title,k) in labels" :key="k" :aria-pressed="selected===k"
   :type="selected===k?'primary':'outline'" @click="selected=k;reset=undefined;conflict=false">{{title}}</a-button></nav>
  <h2>{{selected==='tags'?'任务标签':labels[selected]+'设置'}}</h2>
  <p v-if="conflict" role="alert">其他窗口已更新。当前输入已保留，请重新预览并核对最新值。</p>
  <TagSettings v-show="selected==='tags'" :tags="data.tags" :disabled="reset!==undefined"
   @save="(action,fields,after)=>emit('save',action,fields,after)"/>
  <form @submit.prevent="preview">
   <fieldset :disabled="reset!==undefined" class="fields">
    <template v-if="selected==='plan'">
     <label>计划件数<input type="number" required min="1" v-model.number="form.plan.limit"></label>
     <label>大石头上限<input type="number" required min="0" :max="form.plan.limit" v-model.number="form.plan.rocks"></label>
     <label>每日可用时间（分钟）<input type="number" min="1" max="1440" v-model.number="form.plan.capacity"></label>
     <label>计划生成时间<input type="time" required v-model="form.plan.time"></label>
    </template>
    <label v-else-if="selected==='priority'">到期前多少小时视为紧急<input type="number" min="0" required v-model.number="form.priority.hours"></label>
    <template v-else-if="selected==='task'">
     <label>默认到期时间（创建当天）<input type="time" v-model="form.task.due"></label>
     <label>默认预计分钟<input type="number" min="1" v-model.number="form.task.estimate"></label>
     <label>默认权重<input type="number" step="any" required v-model.number="form.task.weight"></label>
    </template>
    <p v-else-if="selected==='tags'" class="tag-reset muted">恢复默认仅按创建顺序排列启用的标签，保留名称、颜色、停用状态及任务关联。</p>
    <template v-else-if="selected==='rule'">
     <label>默认提前天数<input type="number" required min="0" v-model.number="form.rule.lead"></label>
     <label>规则默认到期时间<input type="time" required v-model="form.rule.time"></label>
    </template>
    <template v-else-if="selected==='goal'">
     <label>目标默认周期<select v-model="form.goal.kind"><option v-for="(name,key) in kinds" :key="key" :value="key">{{name}}</option></select></label>
     <label><input type="checkbox" v-model="form.goal.remind">期末当天在目标页提醒</label>
    </template>
    <label v-else-if="selected==='summary'">总结生成时间<input type="time" required v-model="form.summary.time"></label>
    <template v-else>
     <label>默认筛选<select v-model="form.list.preset"><option :value="null">未完成</option><option v-for="item in data.task_filters" :key="item.id" :value="item.id">{{item.name}}</option></select></label>
     <label>默认视图<select v-model="form.list.view"><option value="list">列表</option><option value="quadrants">四象限</option></select></label>
     <label>每页数量<select v-model="form.list.size"><option v-for="n in [10,20,50,100]" :key="n" :value="n">{{n}}</option></select></label>
     <details><summary>显示列</summary><label v-for="(name,k) in columnNames" :key="k"><input type="checkbox" v-model="form.list.columns" :value="k">{{name}}</label></details>
    </template>
   </fieldset>
   <a-space v-if="reset===undefined" wrap>
    <a-button v-if="selected!=='tags'" html-type="submit" type="primary">预览修改</a-button>
    <a-button @click="reset=true">恢复本区默认</a-button>
   </a-space>
   <div v-else role="region" aria-label="本区变化">
    <h3>{{reset?'恢复默认':'保存修改'}} · 仅影响{{labels[selected]}}</h3>
    <p v-for="d in differences" :key="d.name">{{d.name}} · {{d.before}} → {{d.after}}</p>
    <a-space wrap><a-button type="primary" :loading="busy" @click="confirm">确认本区变化</a-button><a-button @click="reset=undefined">取消变更</a-button></a-space>
   </div>
  </form>
 </section>
</template>
<style scoped>
.preferences nav{margin-bottom:20px}
.tag-reset{margin:0;border-top:var(--line);padding-top:16px}
.preferences{overflow-wrap:anywhere;margin-bottom:16px}.preferences nav{display:flex;flex-wrap:wrap;gap:8px}.fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(200px,100%),1fr));gap:12px;border:0;padding:0;min-width:0;margin:16px 0}
.fields label,.fields summary{display:block;min-height:36px}.fields select,.fields input:not([type=checkbox]){display:block;width:100%;min-height:40px;box-sizing:border-box;border:var(--line);border-radius:6px;padding:6px}.fields>*{min-width:0}
</style>
