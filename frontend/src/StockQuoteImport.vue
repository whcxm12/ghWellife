<script setup lang="ts">
import {computed} from 'vue'
import {basePath} from './main'
import {request,uploadWorkbook,downloadWorkbook} from './api'
import {createQuoteDraft,type QuoteDraft,type QuoteSession} from './stock-workbook-draft'

const props=defineProps<{csrf:string;expanded?:boolean;draft:QuoteDraft;session:QuoteSession;confirmDiscard:(title:string,keep:string,discard:string)=>Promise<boolean>}>()
const emit=defineEmits<{saved:[]}>()
const modified=computed(()=>props.draft.selected.length!==props.draft.rows.filter(row=>!row.error).length)
async function clear(){
 if(!modified.value || await props.confirmDiscard('清除已修改的行情预览？','保留预览','清除预览')){
   Object.assign(props.draft,createQuoteDraft())
 }
}
async function downloadTemplate(){
 try{await downloadWorkbook(basePath,'stock/template')}
 catch(e){props.draft.error=(e as Error).message}
}
async function upload(event:Event){
 const input=event.target as HTMLInputElement
 const file=input.files?.[0],draft=props.draft
 input.value=''
 if(!file || draft.busy)return
 if(modified.value && !await props.confirmDiscard('用新文件替换已修改的行情预览？','保留预览','替换文件'))return
 draft.busy=true;draft.error='';draft.message=''
 try{
   const result=await uploadWorkbook<Pick<QuoteDraft,'token'|'rows'>>(basePath,'stock/preview',file,props.csrf)
   Object.assign(draft,result,{filename:file.name,selected:result.rows.filter(row=>!row.error).map(row=>row.row)})
 }catch(e){draft.error=(e as Error).message}finally{draft.busy=false}
}
async function confirm(){
 const draft=props.draft
 if(draft.busy || !draft.selected.length)return
 draft.busy=true;draft.error=''
 try{
   await request(basePath,'stock/confirm',{token:draft.token,rows:draft.selected,csrf_token:props.csrf})
   Object.assign(draft,createQuoteDraft(),{message:'日K已导入'})
   props.session.revision++
   emit('saved')
 }catch(e){draft.error=(e as Error).message}finally{draft.busy=false}
}
</script>
<template><a-card title="行情导入" class="quote-import">
 <a-alert v-if="draft.error" type="error" role="alert">{{draft.error}}</a-alert><p v-if="draft.message" role="status">{{draft.message}}</p>
 <details :open="expanded || !!draft.token"><summary>导入不复权日K</summary><p>使用同一工作簿的「日K」表；股票代码和交易日设为文本，日期填 YYYY-MM-DD。最多10000行、4MB。已有股票交易日不能覆盖。</p><a href="#" @click.prevent="downloadTemplate">下载统一股票模板</a><label for="daily-file">上传工作簿<input id="daily-file" type="file" accept=".xlsx" :disabled="draft.busy" @change="upload"/></label>
 <template v-if="draft.token"><h3>导入预览（尚未入账）</h3><p>{{draft.filename}}</p><a-button :disabled="draft.busy" @click="clear">清除行情预览</a-button><p>勾选本次确认的有效记录；任一选中行失败时整批保留。</p><label v-for="r in draft.rows" :key="r.row" class="preview"><input type="checkbox" v-model="draft.selected" :value="r.row" :disabled="!!r.error||draft.busy"/>第{{r.row}}行：{{r.values.join(' · ')}}<strong v-if="r.error"> · {{r.error}}</strong></label><a-button type="primary" :loading="draft.busy" :disabled="!draft.selected.length" @click="confirm">确认所选 {{draft.selected.length}} 行</a-button></template></details>
</a-card></template>
<style scoped>
.quote-import{min-width:0}.quote-import label{display:block;margin:10px 0;overflow-wrap:anywhere}input[type=file]{display:block;max-width:100%;margin-top:8px}
.preview input{margin:0 6px 0 0;vertical-align:middle}
summary{cursor:pointer;padding:8px 0}
</style>
