<script setup lang="ts">
import {onBeforeUnmount,ref} from 'vue'
const dialog=ref<HTMLDialogElement>()
const title=ref(''),keepLabel=ref(''),discardLabel=ref('')
let resolveChoice:((value:boolean)=>void)|undefined
function ask(message='要放弃未保存的修改吗？',keep='继续填写',discard='放弃修改'):Promise<boolean>{
  if(resolveChoice || !dialog.value)return Promise.resolve(false)
  title.value=message
  keepLabel.value=keep
  discardLabel.value=discard
  dialog.value.showModal()
  return new Promise(resolve=>{resolveChoice=resolve})
}
function finish(discard:boolean){
  dialog.value?.close()
  resolveChoice?.(discard)
  resolveChoice=undefined
}
onBeforeUnmount(()=>finish(false))
defineExpose({ask})
</script>
<template><dialog ref="dialog" aria-labelledby="discard-title" @keydown.esc.stop @cancel.prevent="finish(false)">
  <h2 id="discard-title">{{title}}</h2>
  <div><button autofocus class="keep" @click="finish(false)">{{keepLabel}}</button><button @click="finish(true)">{{discardLabel}}</button></div>
</dialog></template>
<style scoped>
dialog{max-width:calc(100% - 32px);padding:20px;border:1px solid var(--color-border-2);border-radius:8px;color:var(--color-text-1);background:var(--color-bg-2)}
dialog::backdrop{background:rgba(0,0,0,.4)}h2{font-size:17px;margin:0 0 18px}div{display:flex;gap:8px;flex-wrap:wrap}
button{padding:6px 14px;border:0;border-radius:4px;cursor:pointer}.keep{background:rgb(var(--primary-6));color:white}
</style>
