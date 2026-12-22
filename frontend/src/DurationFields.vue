<script setup lang="ts">
import {ref,watch} from 'vue'
const props=defineProps<{label:string}>()
const value=defineModel<number|null>({required:true})
const hours=ref(''),minutes=ref('')
function update(){
 const h=Number(hours.value),m=Number(minutes.value)
 value.value=hours.value===''&&minutes.value===''?null:
  !Number.isInteger(h)||!Number.isInteger(m)||h<0||m<0?-1:h*60+m
}
watch(value,(n,old)=>{
 if(n==null){hours.value='';minutes.value=''}
 else if(old===undefined||Number(hours.value)*60+Number(minutes.value)!==n){
  hours.value=String(Math.floor(n/60));minutes.value=String(n%60)
 }
},{immediate:true})
</script>
<template>
 <fieldset class="duration">
  <legend>{{props.label}}</legend>
  <label>小时<input :aria-label="label+'小时'" type="text" inputmode="numeric" pattern="[0-9]*" v-model="hours" @input="hours=($event.target as HTMLInputElement).value;update()"></label>
  <label>分钟<input :aria-label="label+'分钟'" type="text" inputmode="numeric" pattern="[0-9]*" v-model="minutes" @input="minutes=($event.target as HTMLInputElement).value;update()"></label>
  <small v-if="value!==null&&!(value>0)" role="alert">请填写正整数分钟或小时</small>
 </fieldset>
</template>
<style scoped>
.duration{border:0;display:flex;gap:12px;min-width:0;padding:8px 0;flex-wrap:wrap}
.duration label{display:grid;gap:4px;min-width:0;flex:1}
.duration input{min-width:0;width:100%;padding:8px;min-height:40px;border:1px solid #dedbe8;border-radius:6px}
</style>
