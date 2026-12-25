<script setup lang="ts">
import {ref,watch} from 'vue'
import type {Workspace} from './tasks-workspace'
import type {Task} from './tasks'
import DayActions from './DayActions.vue'
const props=defineProps<{data:Workspace;rows:Task[];busy:boolean}>()
const emit=defineEmits<{open:[task:Task];toggle:[task:Task];save:[action:string,fields:Record<string,unknown>,after:()=>void]}>()
const drag=ref<Task>()
const moves=ref<HTMLSelectElement[]>([])
let focusId=0
watch(()=>props.busy,busy=>{
 if(!busy&&focusId){
  moves.value.find(el=>el.id==='move-'+focusId)?.focus()
  focusId=0
 }
},{flush:'post'})
function change(t:Task|undefined,key:string){
 if(!t)return
 emit('save','priority-override',{id:t.id,version:t.version,priority_override:key},()=>{
  focusId=t.id
 })
}
const group=(k:string)=>props.rows.filter(t=>t.priority.quadrant===k)
</script>
<template>
 <p>拖动任务或选择象限可手动调整。恢复自动时重新计算重要性和紧急性。</p>
 <div class="grid">
  <section v-for="(title,k) in data.quadrants" :key="k" :aria-label="title" @dragover.prevent @drop.prevent="change(drag,k)">
   <h3>{{title}} · {{group(k).length}}</h3>
   <article v-for="t in group(k)" :key="t.id" draggable="true" @dragstart="drag=t" @dragend="drag=undefined">
    <h4>{{t.title}}</h4>
    <p>{{data.projects.find(p=>p.id===t.project_id)?.title||'无项目'}} · {{data.tags.filter(g=>t.tag_ids.includes(g.id)).map(g=>g.name).join('、')||'无标签'}}</p>
    <p>到期 {{t.due_at?.replace('T',' ')||'未设置'}} · {{t.priority_override?'手动':'自动'}}</p>
    <details><summary>判定依据</summary><p v-for="reason in (t.priority.reasons as string[])" :key="reason">{{reason}}</p></details>
    <label>调整象限<select ref="moves" :id="'move-'+t.id" :value="t.priority_override||''" @change="change(t,($event.target as HTMLSelectElement).value);($event.target as HTMLSelectElement).value=t.priority_override||''">
     <option value="">自动判断</option><option v-for="(v,key) in data.quadrants" :key="key" :value="key">{{v}}</option>
    </select></label>
    <a-button v-if="t.priority_override" @click="change(t,'')">恢复自动</a-button>
    <a-button @click="emit('open',t)">详情与编辑</a-button>
    <a-button v-if="!['done','cancelled'].includes(t.status)" @click="emit('toggle',t)">完成</a-button>
    <DayActions :task="t" @save="(a,f,done)=>emit('save',a,f,done)"/>
   </article>
   <p v-if="!group(k).length">暂无任务</p>
  </section>
 </div>
</template>
<style scoped>
.grid{display:grid;gap:12px;grid-template-columns:repeat(2,minmax(0,1fr))}
section{background:#f7f6fc;padding:12px;border-top:4px solid #7049cd;border-radius:10px;overflow-wrap:anywhere}
section:first-child{border-color:#c04848}section:nth-child(3){border-color:#c57c1f}section:last-child{border-color:#78849e}
article{background:var(--paper);padding:12px;margin:10px 0;border-radius:8px;cursor:grab}
summary,label{display:block;cursor:pointer;margin:10px 0}
select{display:block;width:100%;min-height:40px;margin-top:6px;padding:6px;border:var(--line);border-radius:6px}
.arco-btn{min-height:40px;max-width:100%;margin:3px 6px 3px 0}
@media(max-width:700px){.grid{grid-template-columns:minmax(0,1fr)}}
</style>
