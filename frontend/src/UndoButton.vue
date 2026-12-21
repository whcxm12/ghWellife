<script setup lang="ts">
import {ref} from 'vue'
defineProps<{busy:boolean;impact:string;undone?:boolean}>()
const emit=defineEmits<{confirm:[]}>()
const open=ref(false)
function confirm(){
  open.value=false
  emit('confirm')
}
</script>
<template>
  <a-button size="small" :disabled="busy||undone" @click="open=true">{{undone?'已退回':'退回此次编辑'}}</a-button>
  <a-modal v-model:visible="open" title="退回此次编辑？" :mask-closable="false" :footer="false" :width="'min(440px,94vw)'">
    <p>{{impact}}</p>
    <p>若有冲突的后续改动，本次退回将被阻止。成功后会新增一条日志。</p>
    <div class="drawer-actions">
      <a-button @click="open=false">取消退回</a-button>
      <a-button status="danger" :disabled="busy||undone" @click="confirm">确认退回</a-button>
    </div>
  </a-modal>
</template>
