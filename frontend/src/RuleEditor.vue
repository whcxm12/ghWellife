<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {request} from './api'
import {basePath} from './main'
import DurationFields from './DurationFields.vue'
import type {Rule,Workspace,ScheduleTemplate} from './tasks-workspace'
const props=defineProps<{rule?:Rule|null;data:Workspace;today:string;csrf:string;busy:boolean;error:string;checking:boolean}>()
const emit=defineEmits<{close:[];save:[fields:Record<string,unknown>];verify:[]}>()
const r=props.rule
const template=ref<ScheduleTemplate>(r?.template?{...r.template,tag_ids:[...r.template.tag_ids]}:
 {title:'',description:'',tag_ids:[],project_id:null,weight:1,estimate_minutes:null,value_basis:'',priority_override:'',plan_lead:0})
const sync=ref(false),ack=ref(false)
const labels:Record<string,string>={title:'名称',description:'说明',project_id:'归属',tag_ids:'标签',weight:'权重',estimate_minutes:'预计用时',due_at:'到期时间',planned_date:'计划日',value_basis:'价值依据',priority_override:'象限'}
const form=ref({limit_backlog:!!r?.limit_backlog,title:r?.title||'',frequency:r?.frequency||'weekly',weekdays:r?.weekdays.slice()||[],
 origin:r?.origin||props.today,annual:r?.annual||'01-01',month_days:r?.month_days.length?r.month_days.slice():[Number(r?.day_of_month||10)],
 start_date:r?r.start_date:props.today,end_date:r?.end_date||'',
 due_time:r?.due_time||props.data.settings.areas.rule.time,lead_days:String(r?.lead_days??props.data.settings.areas.rule.lead),day_of_month:String(r?.day_of_month||10),
 first_due_date:r?.first_due_date||props.today,interval_days:String(r?.interval_days||14)})
const payload=computed(()=>({...form.value,template:template.value,sync:sync.value,...(r?{id:r.id,rule_version:r.rule_version}:{}),lead_days:String(form.value.lead_days),
 day_of_month:String(form.value.day_of_month),interval_days:String(form.value.interval_days)}))
const title=ref<HTMLInputElement>(),reading=ref(false),warning=ref('')
const forecast=ref<{sync_version?:string;changes?:{id:number;title:string;protected:string[];updated:string[]}[];backlog:number;immediate:number;rows:{planned_date:string;generation:string;due_at:string}[]}>()
const locked=computed(()=>reading.value||props.busy||props.checking)
watch(payload,()=>{ack.value=false;forecast.value=undefined;warning.value=''},{deep:true})
async function preview(){
 if(locked.value)return
 const f=form.value
 if(!f.title.trim()){warning.value='请填写规则名称';title.value?.focus();return}
 if(!f.frequency){warning.value='请选择重复频率';return}
 if(!f.due_time){warning.value='请填写到期时间（北京时间）';return}
 if(!f.start_date&&(!r||r.start_date)){warning.value='请填写规则生效日';return}
 if(f.frequency==='completion_based'&&!f.first_due_date){warning.value='请指定首次到期日';return}
 if(f.frequency==='interval'&&!f.origin){warning.value='请设置固定间隔的原始起点';return}
 if(['completion_based','interval'].includes(f.frequency)&&(!Number.isInteger(Number(f.interval_days))||Number(f.interval_days)<1)){warning.value='间隔天数须为正整数';return}
 if(String(f.lead_days)===''||Number(f.lead_days)<0||!Number.isInteger(Number(f.lead_days))){warning.value='提前生成天数须为非负整数';return}
 if(template.value.plan_lead>Number(f.lead_days)){warning.value='请先提前生成任务，或调晚计划执行日';return}
 if(!Number.isInteger(template.value.plan_lead)||template.value.plan_lead<0||!(template.value.weight>0)){warning.value='计划提前天数须为非负整数，权重须大于零';return}
 if(f.end_date&&f.end_date<f.start_date){warning.value='结束日不能早于生效日';return}
 if(f.frequency==='monthly'&&!f.month_days.length){warning.value='请至少选择一个日期';return}
 if(f.frequency==='weekly'&&!f.weekdays.length){warning.value='请至少选择一个星期';return}
 reading.value=true;warning.value=''
 try{
  forecast.value=await request(basePath,'workspace/action',{action:'schedule-preview',...payload.value,csrf_token:props.csrf})
 }catch(e){warning.value=(e as Error).message}
 finally{reading.value=false}
}
</script>
<template>
 <a-modal visible :title="r?'修改维护规则':'新增维护规则'" :footer="false" :closable="!locked" :esc-to-close="!locked" :mask-closable="false" @cancel="emit('close')" @open="title?.focus()">
  <form class="workspace-form" novalidate @submit.prevent="preview">
   <fieldset class="workspace-form" :disabled="locked">
    <label for="rule-title">规则名称</label><input id="rule-title" ref="title" v-model="form.title">
    <label for="rule-frequency">重复频率</label>
    <select id="rule-frequency" v-model="form.frequency" :disabled="!!r">
     <option value="">请选择</option><option value="daily">每天</option><option value="interval">固定间隔</option><option value="yearly">每年</option><option value="weekly">每周</option><option value="monthly">每月多日</option><option value="completion_based">完成后计周期</option>
    </select>
    <div v-if="form.frequency==='weekly'" class="week">
     <label v-for="(day,i) in '一二三四五六日'" :key="day"><input type="checkbox" v-model="form.weekdays" :value="i+1">星期{{day}}</label>
    </div>
    <template v-if="form.frequency==='monthly'">
     <strong>到期日可多选，缺少日期取月末，同日只生成一次</strong>
     <div class="week"><label v-for="d in 31" :key="d"><input type="checkbox" v-model="form.month_days" :value="d">{{d}}日</label></div>
    </template>
    <label v-if="form.frequency==='yearly'">每年月日<input v-model="form.annual" placeholder="02-29" pattern="[0-9]{2}-[0-9]{2}" required></label>
    <template v-if="form.frequency==='interval'">
     <label>原始起点<input type="date" v-model="form.origin" required></label>
     <label>固定间隔天数<input v-model="form.interval_days" type="number" min="1" required></label>
    </template>
    <label>生效日<input v-model="form.start_date" type="date" :required="!r"></label>
    <label>结束日（含当天，留空长期有效）<input v-model="form.end_date" type="date"></label>
    <template v-if="form.frequency==='completion_based'"><label for="rule-first">首次到期日</label><input id="rule-first" type="date" v-model="form.first_due_date" required>
     <label for="rule-interval">完成后间隔天数</label><input id="rule-interval" type="number" min="1" v-model="form.interval_days" required></template>
    <label v-if="form.frequency!=='completion_based'"><input type="checkbox" v-model="form.limit_backlog">上一期未完成时，暂停生成下一期</label>
    <p v-else>只预览已确定的期次。完成后按实际完成日计算下一期。</p>
    <label for="rule-clock">到期时间（北京时间）</label><input type="time" id="rule-clock" v-model="form.due_time" required>
    <label for="rule-lead">提前生成天数</label><input id="rule-lead" type="number" min="0" v-model="form.lead_days" required>
    <details class="template"><summary>任务模板与计划日</summary>
     <label>任务名称<input v-model="template.title" placeholder="沿用规则名称" maxlength="500"></label>
     <label>任务说明<textarea v-model="template.description" maxlength="10000"/></label>
     <label>任务所属项目<select v-model="template.project_id"><option :value="null">无归属</option><option v-for="p in data.projects" :value="p.id" :key="p.id">{{p.title}}</option></select></label>
     <div class="week"><label v-for="tag in data.tags.filter(t=>t.active)" :key="tag.id"><input type="checkbox" :value="tag.id" v-model="template.tag_ids">{{tag.name}}</label></div>
     <DurationFields v-model="template.estimate_minutes" label="模板预计用时"/>
     <label>任务权重<input type="number" step="any" v-model.number="template.weight"></label>
     <label>价值依据<input v-model="template.value_basis"></label>
     <label>重要性与紧急性<select v-model="template.priority_override"><option value="">按规则计算</option><option v-for="(v,k) in data.quadrants" :key="k" :value="k">{{v}}</option></select></label>
     <label>计划提前天数<input type="number" v-model.number="template.plan_lead"></label>
    </details>
    <label v-if="r"><input type="checkbox" v-model="sync">同步未完成任务（默认只修改未来期次）</label>
   </fieldset>
   <a-button html-type="submit" :disabled="locked" :loading="reading">预览期次</a-button>
   <div v-if="forecast" role="status">
    <strong>立即生成 {{forecast.immediate}} 项 · 保存时重新核对</strong>
    <p v-if="forecast.backlog">当前积压 {{forecast.backlog}} 期{{form.limit_backlog||form.frequency==='completion_based'?'，完成后再检查窗口内未到期的下一期。':'，仍按排期生成。'}}</p>
    <p v-else-if="!forecast.rows.length">暂无可生成的期次，请检查到期时间或运行状态。</p>
    <p v-for="row in forecast.rows" :key="row.due_at">生成 {{row.generation}} · 计划 {{row.planned_date}} · 到期 {{row.due_at.replace('T',' ')}}</p>
   </div>
   <section v-if="sync&&forecast">
    <p v-for="row in forecast.changes" :key="row.id">{{row.title}} · 更新 {{row.updated.map(k=>labels[k]).join('、')||'无'}} · 保留个人修改 {{row.protected.map(k=>labels[k]).join('、')||'无'}}</p>
    <label><input type="checkbox" v-model="ack">已核对同步范围及个人修改</label>
   </section>
   <a-alert v-if="warning||error" type="error" role="alert">{{warning||error}}</a-alert>
   <a-button v-if="checking" :loading="busy" @click="emit('verify')">重新核实结果</a-button>
   <a-button v-else type="primary" :loading="busy" :disabled="!forecast||locked||sync&&!ack" @click="emit('save',{...payload,...(sync?{sync_version:forecast?.sync_version}:{})})">保存维护规则</a-button>
   <a-button :disabled="locked" @click="emit('close')">取消</a-button>
  </form>
 </a-modal>
</template>
<style scoped>
.template{min-width:0;overflow-wrap:anywhere}.template summary{cursor:pointer;padding:12px 0;color:#5734ba}
.template label{display:grid;gap:6px;margin:8px 0;min-width:0}.template textarea{width:100%;max-width:100%;min-width:0}
form{overflow-wrap:anywhere}
.workspace-form label>input:not([type=checkbox]),.workspace-form label>select{margin-top:6px}
.workspace-form{display:grid;gap:8px;min-width:0}.workspace-form input:not([type=checkbox]),select{width:100%;min-height:38px;max-width:100%;min-width:0}fieldset{border:0;padding:0;margin:0;min-width:0}.week{display:flex;flex-wrap:wrap;gap:6px}.week label{display:flex;align-items:center;min-height:40px;gap:4px}.week input{width:18px;min-height:18px}
</style>
