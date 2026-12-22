<script setup lang="ts">
import DurationFields from './DurationFields.vue'
import {ref,computed} from 'vue'
import {statusLabel,type Task} from './tasks'
const props=defineProps<{task:Task;busy:boolean;today:string}>()
const emit=defineEmits<{act:[action:string,fields:Record<string,unknown>]}>()
const initial=props.task
const status=ref(initial.status),resume=ref(initial.resume_date||''),actual=ref(''),note=ref('')
const following=ref(initial.next_action||''),create=ref(false),move=ref(false),choice=ref('tomorrow'),custom=ref('')
const onHold=computed(()=>['paused','waiting'].includes(status.value))
const locked=computed(()=>props.task.status==='done'&&props.task.maintenance?.frequency==='completion_based')
const id=computed(()=>({id:props.task.id,version:props.task.version}))
const removeTarget=ref(false),rejoin=ref(false)
const extra=ref<number|null>(null)
const clock=ref('')
const target=computed(()=>{
 if(choice.value==='custom')return custom.value
 const d=new Date(props.today+'T00:00Z')
 const days=choice.value==='tomorrow'?1:choice.value==='week'?7:7-(d.getUTCDay()+6)%7
 d.setUTCDate(d.getUTCDate()+days)
 return d.toISOString().slice(0,10)
})
function submit(){
 if(status.value==='cancelled'&&!window.confirm('确认取消任务？将保留历史并退出项目进度。'))return
 const done=status.value==='done'
 emit('act','transition',{...id.value,rejoin:rejoin.value&&['todo','in_progress'].includes(status.value),remove_target:!!props.task.day_target&&['paused','cancelled'].includes(status.value)&&removeTarget.value,status:status.value,confirmed:false,resume_date:onHold.value?resume.value:'',
  actual:done?actual.value:'',note:done?note.value:'',following:done?following.value:'',create_next:done&&create.value,extra_minutes:done?extra.value:null})
}
function restore(){
 if(window.confirm('确认恢复为待办？'))emit('act','status',{...id.value,status:'todo',confirmed:true,rejoin:rejoin.value})
}
</script>
<template>
 <section class="actions">
  <p v-if="task.schedule_conflict">排期冲突 · 当前计划日晚于到期日</p>
  <label v-if="['waiting','paused','cancelled'].includes(task.status)"><input type="checkbox" v-model="rejoin">恢复时加入今日计划（未选则仅恢复，保留原计划日）</label>
  <h3>执行状态 · {{statusLabel[task.status]}}</h3>
  <p v-if="task.resume_date">自动恢复日 {{task.resume_date}}</p>
  <p v-if="task.completed_at">实际完成 {{task.completed_at.slice(0,16).replace('T',' ')}} · {{task.completion_note||'未填写说明'}}</p>
  <p v-if="locked">已确认下一期，不能直接撤销完成。</p>
  <a-button v-else-if="task.status==='cancelled'" @click="restore">恢复任务</a-button>
  <a-button v-else-if="task.status==='done'" @click="emit('act','status',{...id,status:'todo',confirmed:false})">撤销完成</a-button>
  <template v-else>
   <div class="drawer-actions">
    <a-button type="primary" @click="emit('act','status',{...id,status:'done',confirmed:false})">快速完成</a-button>
    <a-button @click="status='done'">完成并记录</a-button>
   </div>
   <form @submit.prevent="submit">
    <label>执行状态<select id="op-status" v-model="status"><option v-for="(label,k) in statusLabel" :key="k" :value="k">{{label}}</option></select></label>
    <label v-if="task.day_target&&['paused','cancelled'].includes(status)"><input type="checkbox" v-model="removeTarget">同步移除日目标（未选则保留）</label>
    <template v-if="onHold"><label>恢复日（可选）<input type="date" v-model="resume" :min="today"></label><small>到期提醒与项目进度保留。留空时手动恢复。</small></template>
    <template v-if="status==='done'">
     <label>实际完成时间（北京时间）<input type="datetime-local" v-model="actual"></label>
     <DurationFields v-model="extra" label="尚未登记的投入"/>
     <small>仅补本次未登记的部分，计入实际完成日。</small>
     <label>完成说明<textarea v-model="note"/></label>
     <label>下一步内容<input v-model="following" :required="create" maxlength="500"></label>
     <label class="check"><input type="checkbox" v-model="create">将下一步建为后续任务</label>
    </template>
    <a-button html-type="submit" :loading="busy">{{status==='done'?'提交完成记录':'保存执行状态'}}</a-button>
   </form>
   <form @submit.prevent="emit('act','postpone',{...id,choice,custom:custom+(move&&clock?'T'+clock:''),move_due:move})">
    <label>延期至<select v-model="choice"><option value="tomorrow">明天</option><option value="monday">下周一</option><option value="week">七天后</option><option value="custom">自定日期</option></select></label>
    <label v-if="choice==='custom'">自定计划日<input type="date" v-model="custom" required :min="today"></label>
    <label class="check"><input type="checkbox" v-model="move">同时改到期日（未设时间时为 18:00）</label>
    <label v-if="move&&choice==='custom'">到期时刻（可选）<input type="time" v-model="clock"></label>
    <p v-if="!move&&task.due_at&&target>task.due_at.slice(0,10)" role="alert">排期冲突，计划日晚于到期日。可同时改到期日。</p>
    <a-button html-type="submit">确认延期</a-button>
   </form>
  </template>
  <details v-if="task.postponements.length"><summary>延期历史 · {{task.postponements.length}} 次</summary>
   <p v-for="(p,i) in task.postponements" :key="i">计划 {{p.old_plan||'未安排'}} → {{p.planned_date}} · 到期 {{p.old_due||'未设置'}} → {{p.due_at||'未设置'}}</p>
  </details>
 </section>
</template>
<style scoped>
.actions{overflow-wrap:anywhere}form,label{display:grid;gap:8px;margin:10px 0;max-width:540px;min-width:0}
input,select,textarea{max-width:100%;min-width:0;min-height:40px}.check{display:flex;align-items:center}
</style>
