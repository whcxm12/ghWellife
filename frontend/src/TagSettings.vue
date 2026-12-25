<script setup lang="ts">
import {ref,computed} from 'vue'
import type {Tag} from './tasks'
const props=defineProps<{tags:Tag[]}>()
const emit=defineEmits<{save:[action:string,fields:Record<string,unknown>,done:()=>void]}>()
const active=computed(()=>props.tags.filter(t=>t.active))
const version=ref(""),id=ref(0),name=ref(''),color=ref('#6742d3'),order=ref(1),target=ref<number|null>(null),message=ref('')
function edit(t?:Tag){
 version.value=String(t?.revision||0)
 id.value=t?.id||0;name.value=t?.name||'';color.value=t?.color||'#6742d3'
 order.value=t?.order??(active.value.length+1);target.value=null;message.value=''
}
function save(){
 if(!name.value.trim()){message.value='请填写标签名称';return}
 if(active.value.some(t=>t.id!==id.value&&t.name.toLowerCase()===name.value.trim().toLowerCase())){message.value='标签名称重复';return}
 emit('save','tag-save',{...(id.value?{id:id.value,tag_version:version.value}:{}),name:name.value,color:color.value,order:String(order.value)},()=>edit())
}
function retire(){
 const hint=target.value?'合并到「'+active.value.find(t=>t.id===target.value)?.name+'」并停用原标签？':'停用后保留已有记录，确定停用？'
 if(window.confirm(hint))emit('save','tag-retire',{id:id.value,tag_version:version.value,target:target.value,target_version:String(active.value.find(t=>t.id===target.value)?.revision??0)},()=>edit())
}
</script>
<template>
 <fieldset class="tags" aria-label="任务标签">
  <p class="muted">选择已有标签可调整名称、颜色和顺序。停用后保留原记录。</p>
  <div v-if="tags.length" class="options">
   <button v-for="t in tags" :key="t.id" :style="{borderColor:t.color}" :disabled="!t.active" @click="edit(t)">
    {{t.name}}{{t.active?'':' · 已停用'}}
   </button>
  </div>
  <form @submit.prevent="save">
   <div class="tag-fields">
    <label>标签名称<input v-model="name" maxlength="60" required></label>
    <label>标签颜色<input type="color" v-model="color"></label>
    <label>显示顺序<input type="number" v-model.number="order" required></label>
   </div>
   <p v-if="message" role="alert">{{message}}</p>
   <div class="options"><a-button html-type="submit" type="primary">{{id?'更新标签':'新增标签'}}</a-button>
    <a-button v-if="id" @click="edit()">取消编辑</a-button></div>
   <template v-if="id">
    <label>合并到<select v-model="target"><option :value="null">仅停用</option><option v-for="t in active.filter(t=>t.id!==id)" :value="t.id" :key="t.id">{{t.name}}</option></select></label>
    <a-button status="danger" @click="retire">{{target?'合并标签':'停用标签'}}</a-button>
   </template>
  </form>
 </fieldset>
</template>
<style scoped>
.tags{min-width:0;margin:0;padding:0;border:0}.options{display:flex;flex-wrap:wrap;gap:8px}
button{min-height:38px;overflow-wrap:anywhere;cursor:pointer}.options button:not(.arco-btn){border:0;border-left:5px solid;padding:8px}
form{display:grid;gap:16px;margin-top:16px;justify-items:start;grid-template-columns:minmax(0,1fr)}
.tag-fields{display:grid;width:100%;grid-template-columns:repeat(auto-fit,minmax(min(200px,100%),1fr));gap:12px}
label{display:grid;gap:4px;min-width:0;width:100%}
input,select{min-height:40px;width:100%;min-width:0;border:var(--line);border-radius:6px;padding:6px;box-sizing:border-box}
input[type=color]{cursor:pointer;padding:3px}
</style>
