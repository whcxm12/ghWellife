<script setup lang="ts">
import {computed,toRefs} from 'vue'
import StockImportSteps from './StockImportSteps.vue'
import {request,uploadWorkbook,downloadWorkbook} from './api'
import {basePath} from './main'
import {createWorkbookDraft,type WorkbookDraft,type PreviewRow} from './stock-workbook-draft'
const props=defineProps<{csrf:string;draft:WorkbookDraft;confirmDiscard:(title:string,keep:string,discard:string)=>Promise<boolean>}>()
const emit=defineEmits<{saved:[receiptId:string]}>()
const {rows,token,headers,columns,active,busy,error}=toRefs(props.draft)
const sheets=['股票成交','资金','股息','红股','逆回购','日K']
const visible=computed(()=>rows.value.filter(r=>r.sheet===active.value)),selected=computed(()=>rows.value.filter(r=>r.selected))
function hasChanges(){
 return rows.value.some((r,i)=>r.selected || r.historical_reason_confirmed || r.order_confirmed ||
   Object.keys(r.fields).some(k=>r.fields[k]!==props.draft.originalFields[i]?.[k]))
}
async function clearPreview(){
 if(!hasChanges() || await props.confirmDiscard('清除当前导入预览？','保留预览','清除预览'))
   Object.assign(props.draft,createWorkbookDraft(),{lastReceipt:props.draft.lastReceipt})
}
async function downloadTemplate(){error.value='';try{await downloadWorkbook(basePath,'stock/template')}catch(e){error.value=(e as Error).message}}
async function upload(event:Event){const input=event.target as HTMLInputElement
 const file=input.files?.[0];input.value=''
 if(!file || busy.value)return
 if(hasChanges() && !await props.confirmDiscard('用新文件替换已修改的预览？','保留预览','替换文件'))return
 busy.value=true;error.value='';try{
 const result=await uploadWorkbook<any>(basePath,'stock/workbook-preview',file,props.csrf)
 token.value=result.token;headers.value=result.headers;columns.value=result.columns
 props.draft.filename=file.name
 props.draft.originalFields=result.rows.map((r:PreviewRow)=>({...r.fields}))
 rows.value=result.rows.map((r:PreviewRow)=>({...r,selected:false,historical_reason_confirmed:false,order_confirmed:false}));active.value=rows.value[0]?.sheet||'股票成交'
 }catch(e){error.value=(e as Error).message}finally{busy.value=false}}
async function confirm(){busy.value=true;error.value='';try{
 const result=await request<{receipt_id:string}>(basePath,'stock/workbook-confirm',{token:token.value,rows:selected.value.map(r=>({sheet:r.sheet,row:r.row,updates:r.fields,historical_reason_confirmed:r.historical_reason_confirmed,order_confirmed:r.order_confirmed})),csrf_token:props.csrf})
 Object.assign(props.draft,createWorkbookDraft(),{lastReceipt:result.receipt_id});emit('saved',result.receipt_id)
 }catch(e){error.value=(e as Error).message}finally{busy.value=false}}
</script>
<template><a-card title="六类工作簿导入" class="stock-import">
<StockImportSteps :current="!token?1:selected.length?3:2" class="import-progress"/>
<p role="status" class="muted">{{token?'已选择 '+selected.length+' 条，确认后入账':'先下载模板或上传工作簿'}}</p>
<details :open="!!token"><summary>上传、逐表预览与补齐</summary>
<p>统一文本模板：方向填写「买入／卖出」「转入／转出」「股息入账／实际后扣税」「逆回购成交／逆回购回款」。股票代码保留六位；普通股票成交必须填写实际时分秒。非成交流水可仅填日期，同日业务次序需本人逐条确认，同日相关成交也须填写次序。</p>
<p>券商流水标识仅填写可确定唯一的一条流水。逆回购回款可填写已有原成交记录ID，或在「原成交关联」填写「本表行:2」关联本表第2行已选成交、「券商流水:唯一流水标识」关联确定的原成交。券商分批填写「来源买入编号:到账股数」，例如 2:3,3:7。</p>
<a href="#" @click.prevent="downloadTemplate">下载统一六表模板</a><label for="stock-workbook-file">上传六类工作簿<input id="stock-workbook-file" type="file" accept=".xlsx" :disabled="busy" @change="upload"/></label>
<a-alert v-if="error" type="error" role="alert">{{error}} · 本批未入账，预览与补齐内容已保留。</a-alert>
<template v-if="token"><h3>导入预览（尚未入账）</h3><p>{{draft.filename}}</p><a-button :disabled="busy" @click="clearPreview">清除预览</a-button><p>逐条勾选。上次预览错误会保留供参考，确认时按补齐后的字段重新校验。跨表共选 {{selected.length}} 行；任何选中行失败，整批保留。</p>
<div class="sheet-tabs" role="tablist" aria-label="工作表"><button v-for="s in sheets" :key="s" role="tab" :aria-selected="active===s" @click="active=s">{{s}} ({{rows.filter(r=>r.sheet===s).length}})</button></div>
<div role="tabpanel" :aria-label="active"><p v-if="!visible.length">此工作表没有数据行。</p><article v-for="r in visible" :key="r.sheet+r.row" class="import-row"><label class="row-select"><input type="checkbox" v-model="r.selected" :disabled="busy"/>选择 {{r.sheet}} 第{{r.row}}行</label>
<a-alert v-if="r.error" type="warning">原预览：{{r.error}}</a-alert><p v-for="warning in r.warnings" :key="warning">{{warning}}</p>
<details><summary>查看与补齐本行字段</summary><div class="repair-grid"><label v-for="(key,index) in columns[r.sheet]" :key="key">{{headers[r.sheet]?.[index]}}<a-input v-model="r.fields[key]" :input-attrs="{'aria-label':`${r.sheet}第${r.row}行${headers[r.sheet]?.[index]}`}" :disabled="busy"/></label></div></details>
<label v-if="r.sheet==='股票成交'"><input type="checkbox" v-model="r.historical_reason_confirmed" :disabled="busy"/>本人逐笔确认：这条历史成交理由确实无法回忆，标为「历史理由不详」（新成交仍须填写实际理由）</label>
<label v-if="r.sheet!=='日K'"><input type="checkbox" v-model="r.order_confirmed" :disabled="busy"/>本人已核对本行的同日业务次序／同秒顺序</label></article></div>
<a-button type="primary" :disabled="!selected.length" :loading="busy" @click="confirm">确认导入所选 {{selected.length}} 行</a-button></template>
</details></a-card></template>
<style scoped>.stock-import{min-width:0}.stock-import p,.stock-import label{overflow-wrap:anywhere}.stock-import label{display:grid;gap:6px;margin:10px 0;min-width:0}.stock-import input[type=file]{max-width:100%;width:100%}.stock-import details{margin:10px 0}.stock-import summary{cursor:pointer;padding:8px 0}.sheet-tabs{display:flex;flex-wrap:wrap;gap:6px}.sheet-tabs button{padding:8px;background:var(--color-fill-2);border:1px solid var(--color-border-2);color:var(--color-text-1);border-radius:4px;cursor:pointer}.sheet-tabs button[aria-selected=true]{border-color:rgb(var(--primary-6));color:rgb(var(--primary-6))}.import-row{border:1px solid var(--color-border-2);border-radius:4px;padding:10px;margin:12px 0;min-width:0}.repair-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(220px,100%),1fr));gap:10px}.import-row>label{grid-template-columns:auto minmax(0,1fr);align-items:start;line-height:1.5}
.import-row>label input[type=checkbox]{margin:3px 0 0;width:16px;height:16px}
.row-select{font-weight:600}.import-progress{margin-block:10px 16px}
</style>
