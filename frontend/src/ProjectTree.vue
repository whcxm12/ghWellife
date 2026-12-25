<script setup lang="ts">
import {computed,ref,nextTick,watch} from 'vue'
import type {Workspace} from './tasks-workspace'
type Project=Workspace['projects'][number]
const props=defineProps<{data:Workspace;project?:Project|null;busy:boolean;error:string}>()
const emit=defineEmits<{save:[action:string,payload:Record<string,unknown>,after:()=>void];refresh:[]}>()
const blank=()=>({goal_ids:[] as number[],title:'',description:'',purpose:'',expected_outcome:'',planned_start:'',planned_end:'',parent_project_id:null as number|null})
const form=ref(blank()),editing=ref(false),preview=ref(false),version=ref(''),message=ref('')
const titleInput=ref<HTMLInputElement>(),trigger=ref<{$el:HTMLButtonElement}>()
const map=computed(()=>new Map(props.data.projects.map(p=>[p.id,p])))
function ancestors(id:number|null){
 const items:Project[]=[]
 while(id!==null){
  const p=map.value.get(id)
  if(!p||items.includes(p))break
  items.unshift(p)
  id=p.parent_project_id
 }
 return items
}
const empty=()=>({title:'',purpose:'',outcome:'',parent:'',status:''})
const search=ref(empty()),flat=ref(false),sort=ref(''),page=ref(1),collapsed=ref(new Set<number>())
const locate=ref(0)
const targets=ref<HTMLAnchorElement[]>([])
const sorted=computed(()=>{
 const all=[...props.data.projects]
 if(sort.value==='name')all.sort((a,b)=>a.title.localeCompare(b.title,'zh'))
 if(sort.value==='latest')all.sort((a,b)=>b.id-a.id)
 return all
})
function toggle(id:number){
 if(collapsed.value.has(id))collapsed.value.delete(id)
 else collapsed.value.add(id)
}
function reset(){
 search.value=empty();sort.value='';collapsed.value.clear();page.value=1;locate.value=0
}
watch([search,sort,flat],()=>{page.value=1},{deep:true})
const filtering=computed(()=>Object.values(search.value).some(Boolean))
const rows=computed(()=>{
 const ordered:{item:Project;level:number}[]=[]
 const pending=sorted.value.filter(p=>!p.parent_project_id).reverse().map(item=>({item,level:0}))
 while(pending.length){
  const row=pending.pop()!
  ordered.push(row)
  if(!filtering.value&&collapsed.value.has(row.item.id))continue
  for(const item of sorted.value.filter(p=>p.parent_project_id===row.item.id).reverse())
   pending.push({item,level:row.level+1})
 }
 const f=search.value
 const matches=(text:string,q:string)=>(text||'').toLowerCase().includes(q.trim().toLowerCase())
 const source=flat.value?sorted.value.map(item=>({item,level:0})):ordered
 return source.filter(({item:p})=>matches(p.title,f.title)&&matches(p.purpose,f.purpose)&&matches(p.expected_outcome,f.outcome)
  &&(!f.parent||String(p.parent_project_id||0)===f.parent)&&(!f.status||p.status===f.status))
})
const pages=computed(()=>Math.max(1,Math.ceil(rows.value.length/20)))
const current=computed(()=>Math.min(page.value,pages.value))
const slice=computed(()=>rows.value.slice((current.value-1)*20,current.value*20))
async function jump(){
 const id=locate.value
 if(!id)return
 reset()
 await nextTick()
 locate.value=id
 page.value=1+Math.floor(rows.value.findIndex(r=>r.item.id===id)/20)
 await nextTick()
 targets.value.find(el=>el.id==='project-'+id)?.focus()
}
const children=computed(()=>props.data.projects.filter(p=>p.parent_project_id===props.project?.id))
const descendants=computed(()=>props.data.projects.filter(p=>ancestors(p.parent_project_id).some(a=>a.id===props.project?.id)))
const name=(id:number|null)=>id?map.value.get(id)?.title:'顶层'
const status:Record<string,string>={active:'进行中',pending:'待确认',paused:'已暂停',cancelled:'已取消',not_started:'未开始',completed:'已完成'}
const initial=ref(blank()),returnFocus=ref(false)
const child=ref(false)
function edit(keep=false,createChild=false){
 if(!keep)child.value=createChild
 const p=child.value?null:props.project
 const updated=p?{goal_ids:[...p.goal_ids],title:p.title,purpose:p.purpose,expected_outcome:p.expected_outcome,description:p.description,
  planned_start:p.planned_start,planned_end:p.planned_end,parent_project_id:p.parent_project_id}:blank()
 if(child.value)updated.parent_project_id=props.project!.id
 const draft={...updated}
 if(keep)for(const key of Object.keys(updated) as (keyof typeof updated)[]){
  if(form.value[key]!==initial.value[key])Object.assign(draft,{[key]:form.value[key]})
 }
 form.value=draft;initial.value=updated
 editing.value=true;message.value='';preview.value=false;version.value=props.data.project_version
 nextTick(()=>titleInput.value?.focus())
}
function close(){
 editing.value=false;preview.value=false
 returnFocus.value=true
}
watch([returnFocus,()=>props.busy],()=>{
 if(returnFocus.value&&!props.busy){
  nextTick(()=>trigger.value?.$el.focus())
  returnFocus.value=false
 }
},{flush:'post'})
watch(()=>props.project?.id,close)
const stale=computed(()=>props.data.project_version!==version.value)
function submit(){
 const p=child.value?null:props.project,f=form.value
 if(!f.title.trim()){message.value='请填写项目名称';titleInput.value?.focus();return}
 if(f.planned_end&&f.planned_start>f.planned_end){message.value='结束日期不能早于开始日期';return}
 if(p&&ancestors(f.parent_project_id).some(a=>a.id===p.id)){message.value='此调整会形成循环，项目关系未改变';return}
 if(stale.value){message.value='项目层级已变化，请重新打开编辑并核对。';return}
 if(p&&p.parent_project_id!==f.parent_project_id&&!preview.value){preview.value=true;return}
 emit('save',p?'project-edit':'project-create',{...f,tree_version:version.value,...(p?{id:p.id}:{})},close)
}
const linkedTask=computed(()=>options.value.find(t=>t.id===linked.value))
const linked=ref(0),counted=ref(false),override=ref('')
const options=computed(()=>props.data.tasks.filter(t=>t.project_id!==props.project?.id))
function selectTask(id:number){
 linked.value=id
 const row=props.project?.task_links?.find(l=>l.task_id===id)
 counted.value=!!row?.counted;override.value=String(row?.weight??'')
}
watch(()=>props.project?.id,()=>selectTask(0))
function setState(status:string){
 if(status==='cancelled'&&!window.confirm('确认取消项目？保留原有记录。'))return
 emit('save','project-state',{id:props.project!.id,status},()=>{})
}
function saveLink(remove=false){
 if(!props.project||!linked.value)return
 emit('save','project-link',{id:props.project.id,task_id:linked.value,tree_version:props.data.project_version,
 counted:counted.value,link_weight:counted.value?String(override.value):'',remove},()=>selectTask(0))
}
</script>
<template>
 <section class="surface tree">
  <div class="panel-heading">
   <h2>{{project?.title||'项目树'}}</h2>
   <div class="project-actions">
    <a-button v-if="project" :disabled="editing" @click="edit(false,true)">新建子项目</a-button>
    <a-button ref="trigger" type="primary" :disabled="editing" @click="edit()">{{project?'编辑项目':'新建项目'}}</a-button>
   </div>
  </div>
  <form v-if="editing" class="task-edit" @submit.prevent="submit" @input="preview=false;message=''" @keydown.esc.prevent="close">
   <label>项目名称<input ref="titleInput" v-model="form.title" maxlength="500" aria-required="true"/></label>
   <label>母项目<select v-model="form.parent_project_id" @change="preview=false">
    <option :value="null">顶层</option><option v-for="p in data.projects" :key="p.id" :value="p.id">{{p.title}} · #{{p.id}}</option>
   </select></label>
   <label>项目目的<textarea v-model="form.purpose"/></label>
   <label>说明<textarea v-model="form.description"/></label>
   <label>预期成果<textarea v-model="form.expected_outcome"/></label>
   <fieldset v-if="Object.keys(data.goal_names).length"><legend>项目关联目标</legend>
    <label class="check" v-for="(title,id) in data.goal_names" :key="id"><input type="checkbox" v-model="form.goal_ids" :value="Number(id)">{{title}}</label>
   </fieldset>
   <label>计划开始<input v-model="form.planned_start" type="date"/></label>
   <label>计划结束<input v-model="form.planned_end" type="date"/></label>
   <a-alert v-if="message" type="warning" role="alert">{{message}}</a-alert>
   <a-alert v-if="preview&&project" role="status">
    {{project.title}} 从「{{name(project.parent_project_id)}}」移至「{{name(form.parent_project_id)}}」。
    随同移动 {{descendants.length}} 个下级项目，保留原有直属任务。
   </a-alert>
   <div class="drawer-actions">
    <a-button @click="close">取消编辑</a-button>
    <a-button v-if="stale" @click="edit(true)">保留输入并重新核对</a-button>
    <a-button v-else html-type="submit" type="primary" :loading="busy">{{preview?'确认移动':'保存项目'}}</a-button>
   </div>
   <p v-if="error" role="alert">{{error}} <a-button @click="emit('refresh')">重新核对</a-button></p>
  </form>
  <template v-if="project">
   <p>母项目 · {{name(project.parent_project_id)}}　{{status[project.status]}}</p>
   <p>实际起止 · {{project.started_at?.slice(0,10)||'尚未开始'}} 至 {{project.completed_at?.slice(0,10)||'尚未结束'}}</p>
   <p v-if="!project.progress?.count">{{project.status==='completed'?'无任务':'尚未拆分任务'}}</p>
   <div v-if="project.status!=='completed'" class="drawer-actions">
    <a-button v-if="['paused','cancelled'].includes(project.status)" @click="setState('active')">恢复项目</a-button>
    <a-button v-else @click="setState('paused')">暂停项目</a-button>
    <a-button v-if="project.status!=='cancelled'" @click="setState('cancelled')">取消项目</a-button>
   </div>
   <p v-if="project.blockers[0].length||project.blockers[1].length" role="status">
    结项前请完成、取消或移出未完成的任务，确认或调整未完成的子项目。
    <router-link v-for="id in project.blockers[0]" :key="'t'+id" :to="'/tasks/'+id+'/'">{{data.tasks.find(t=>t.id===id)?.title}}</router-link>
    <router-link v-for="id in project.blockers[1]" :key="'p'+id" :to="'/projects/'+id+'/'">{{name(id)}}</router-link>
   </p>
   <p>说明 · {{project.description||'未填写'}}</p>
   <p>计划 · {{project.planned_start||'未安排'}} 至 {{project.planned_end||'未安排'}}</p>
   <section v-if="project.progress" class="progress">
    <h3>项目及下级汇总 · {{project.progress.percent==null?'暂无有效任务':project.progress.percent+'%'}}</h3>
    <p>完成 {{project.progress.done}} / {{project.progress.count}} 项 · 权重 {{project.progress.done_weight}} / {{project.progress.weight}}</p>
    <h3>跨项目关联</h3>
    <template v-for="link in project.task_links" :key="link.task_id">
     <button v-if="options.some(t=>t.id===link.task_id)" class="link" @click="selectTask(link.task_id)">
      {{options.find(t=>t.id===link.task_id)?.title}} · {{link.counted?'计入 · '+(link.weight??'沿用原权重'):'仅跟踪'}}
     </button>
    </template>
    <form class="task-edit" @submit.prevent="saveLink()">
     <label>关联已有任务<select v-model="linked" @change="selectTask(linked)">
      <option :value="0">请选择任务</option>
      <option v-for="t in options" :key="t.id" :value="t.id">{{t.title}} · #{{t.id}}</option>
     </select></label>
     <label class="check"><input type="checkbox" v-model="counted">计入项目进度</label>
     <label v-if="counted">关联权重<input type="number" v-model="override" step="any" placeholder="沿用原权重"></label>
     <p v-if="linkedTask" role="status">关联预览 · {{linkedTask.title}}，保留原归属「{{linkedTask.project_id?name(linkedTask.project_id):'无'}}」，{{counted?'计入进度，权重 '+(override||linkedTask.weight):'仅跟踪'}}。任务总数不变。</p>
     <div class="drawer-actions"><a-button v-if="linked" @click="selectTask(0)">取消关联预览</a-button><a-button html-type="submit" type="primary" :disabled="!linked||busy">保存关联</a-button>
     <a-button v-if="project.task_links?.some(l=>l.task_id===linked)" @click="saveLink(true)">解除关联</a-button></div>
    </form>
   </section>
   <p v-if="project.references.length">引用项目（保留原树）</p>
   <router-link v-for="id in project.references" :key="id" :to="'/projects/'+id+'/'">{{name(id)}}</router-link>
   <p>直接下级 · {{children.length}} 项</p>
  </template>
  <template v-else>
   <div class="drawer-actions">
    <a-button :aria-pressed="!flat" @click="flat=false">树形视图</a-button>
    <a-button :aria-pressed="flat" @click="flat=true">列表视图</a-button>
    <a-button @click="reset">重置查询</a-button>
   </div>
   <div class="filters">
    <label>查询名称<input v-model="search.title"></label>
    <label>查询目的<input v-model="search.purpose"></label>
    <label>查询成果<input v-model="search.outcome"></label>
    <label>上级筛选<select v-model="search.parent"><option value="">全部</option><option value="0">顶层</option><option v-for="p in data.projects" :key="p.id" :value="String(p.id)">{{p.title}}</option></select></label>
    <label>项目状态<select v-model="search.status"><option value="">不限</option><option v-for="(v,k) in status" :key="k" :value="k">{{v}}</option></select></label>
    <label>项目排序<select v-model="sort"><option value="">创建顺序</option><option value="name">名称</option><option value="latest">最新创建</option></select></label>
    <label>定位项目<select v-model="locate" @change="jump"><option :value="0">选择目标项目</option><option v-for="p in data.projects" :key="p.id" :value="p.id">{{p.title}} · #{{p.id}}</option></select></label>
   </div>
   <article v-for="{item,level} in slice" :key="item.id" :style="{paddingLeft:Math.min(5,level)*14+'px'}">
    <a-button v-if="!flat&&!filtering&&data.projects.some(p=>p.parent_project_id===item.id)" :aria-expanded="!collapsed.has(item.id)" @click="toggle(item.id)">{{collapsed.has(item.id)?'展开':'收起'}}</a-button>
    <router-link custom :to="'/projects/'+item.id+'/'" v-slot="{href,navigate}"><a ref="targets" :id="'project-'+item.id" :href="href" @click="navigate">{{item.title}}</a></router-link>
    <span>{{flat?'母项目 · '+name(item.parent_project_id):'第 '+(level+1)+' 层'}} · {{status[item.status]}} · 直属完成 {{item.completed_count}} / {{item.task_count}} · 汇总 {{item.progress?.percent==null?'暂无有效任务':item.progress.percent+'%'}}</span>
   </article>
   <a-empty v-if="!rows.length" :description="data.projects.length?'没有匹配项目':'暂无项目'"/>
   <div v-if="pages>1" class="drawer-actions"><a-button :disabled="current<=1" @click="page=current-1">上一页</a-button>
    {{current}} / {{pages}}<a-button :disabled="current>=pages" @click="page=current+1">下一页</a-button></div>
  </template>
 </section>
</template>
<style scoped>
.tree .panel-heading,.project-actions{display:flex;flex-wrap:wrap;gap:8px}
.tree .panel-heading h2{white-space:normal;min-width:0;flex:1 1 10rem;line-height:1.5}
.filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(170px,100%),1fr));gap:12px;margin:14px 0}
.tree a:focus{outline:2px solid #5734ba;outline-offset:2px}
.tree button{min-height:40px}
.tree{overflow-wrap:anywhere;margin-bottom:16px}
article{padding:12px 0;border-bottom:1px solid var(--color-border-2)}
.tree a{display:block;line-height:1.8;font-weight:600;color:#5734ba;padding:6px 0}
.tree span{font-size:13px;color:#60677d}
form{max-width:700px;margin:8px 0 24px}
label{display:grid;gap:5px;min-width:0}
input,select{min-width:0;width:100%;font:inherit;padding:8px;border:1px solid #dedbe8;border-radius:6px}
.check{display:flex;align-items:center}.check input{width:18px;height:18px}
.link{border:none;padding:10px;cursor:pointer;background:#f3f1ff;color:#5036aa;margin:4px;max-width:96%;overflow-wrap:anywhere}
</style>
