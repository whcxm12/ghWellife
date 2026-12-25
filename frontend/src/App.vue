<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { IconMenuFold, IconMenuUnfold, IconApps, IconCheckSquare, IconBarChart, IconSettings, IconBook, IconRight, IconDown, IconDashboard } from '@arco-design/web-vue/es/icon'
import { request, ACCESS_DENIED_EVENT, SESSION_EXPIRED_EVENT, type Session } from './api'
import { basePath, router } from './main'
import DashboardQueues from "./DashboardQueues.vue"
import DashboardWorkspace from './DashboardWorkspace.vue'
import FrontendResult from './FrontendResult.vue'
import GoalsWorkspace from './GoalsWorkspace.vue'
import ModelsWorkspace from './ModelsWorkspace.vue'
import ModuleWorkspace from './ModuleWorkspace.vue'
import {createWorkbookDraft,createQuoteSession} from './stock-workbook-draft'
import StockWorkspace from './StockWorkspace.vue'
import SummariesWorkspace from './SummariesWorkspace.vue'
import TasksWorkspace from './TasksWorkspace.vue'
import TaskHelp from './help/TaskHelp.vue'
import { chapterFor, chapters } from './help/chapters'
import { stockChapters } from './help/stock-chapters'
import TodayWorkspace from './TodayWorkspace.vue'
import { pageRoute } from './module-pages'

const props = defineProps<{ initialSession: Session | null }>()
const route = useRoute()
const session = ref(props.initialSession)
const stockWorkspace=ref<InstanceType<typeof StockWorkspace>>()
const workbookDraft=ref(createWorkbookDraft())
const quoteSession=ref(createQuoteSession())
watch(()=>session.value?.authenticated && session.value.csrf_token,()=>{workbookDraft.value=createWorkbookDraft();quoteSession.value=createQuoteSession()},{flush:'sync'})
const connectionError = ref(!props.initialSession)
const error = ref('')
const busy = ref(false)
const recovering = ref(false)
const loginPending = computed(() => busy.value || recovering.value)
const forbidden = ref(false)
function concealWorkspace() {
  if (!session.value?.authenticated) return
  forbidden.value = true
  if (current.value !== 'stock') return
  workbookDraft.value = createWorkbookDraft()
  quoteSession.value = createQuoteSession()
}
watch([() => route.path, () => session.value?.authenticated], () => { forbidden.value=false })
const menuOpen = ref(false)
const menuTrigger = ref<{ $el: HTMLButtonElement }>()
const menuLinks = new Map<string, HTMLAnchorElement>()
function bindMenuLink(key: string, link: unknown) {
  if (link instanceof HTMLAnchorElement) menuLinks.set(key, link)
  else menuLinks.delete(key)
}
const collapsed = ref(false)
const navIcons:Record<string,typeof IconApps> = {
  dashboard: IconDashboard, task_management: IconCheckSquare, stock: IconBarChart,
  settings: IconSettings, reading: IconBook,
}
const hiddenGroups=ref<string[]>([])
function toggleGroup(key:string){
  collapsed.value=false
  if(key==='stock')stockExpanded.value=!stockExpanded.value
  else hiddenGroups.value=hiddenGroups.value.includes(key)
    ?hiddenGroups.value.filter(k=>k!==key):[...hiddenGroups.value,key]
}
function expanded(key:string){
  return key==='stock'?stockExpanded.value:!hiddenGroups.value.includes(key)
}
function closeMenu(){
  if(!menuOpen.value)return
  menuOpen.value=false
  nextTick(() => menuTrigger.value?.$el.focus())
}
const narrow=window.matchMedia('(max-width:768px)')
function resizeMenu(){menuOpen.value=false;if(narrow.matches)collapsed.value=false}
onMounted(()=>narrow.addEventListener('change',resizeMenu))
onUnmounted(()=>narrow.removeEventListener('change',resizeMenu))
function toggleMenu(){
  if(menuOpen.value)return closeMenu()
  menuOpen.value=true
  nextTick(() => {
    const target = menuLinks.get(activeItem.value?.key ?? '')
      ?? menuLinks.get(parentItem.value?.key ?? '')
      ?? menuLinks.get(session.value?.navigation[0]?.key ?? '')
    target?.focus()
  })
}
const username = ref('')
const password = ref('')

const isTasks = computed(() => /^\/(?:tasks(?:\/(?:\d+|recycle|settings))?|projects(?:\/\d+)?|maintenance-rules(?:\/\d+)?|ideas(?:\/\d+\/new-project)?)\/$/.test(route.path))
const current = computed(() => {
  if (route.path === '/help/tasks/' || route.path === '/help/stock/') return 'help'
  if (isTasks.value) return 'tasks'
  if (/^\/goals(?:\/(?:\d+|draft|day|week|month))?\/$/.test(route.path)) return 'goals'
  if (/^\/summaries(?:\/\d{4}-\d{2}-\d{2})?\/$/.test(route.path)) return 'summaries'
  if (/^\/daily-plan\/(?:settings\/)?$/.test(route.path)) return 'daily_plan'
  if (route.path === '/settings/ai/') return 'settings'
  if (route.path === '/') return 'dashboard'
  if (/^\/stock\/(?:$|(?:positions(?:\/(?:SH|SZ|BJ)\d{6})?|trades|funds|profit|data)\/$)/.test(route.path)) return 'stock'
  return 'module'
})
const stockHelp = computed(() => current.value === 'stock' || route.path === '/help/stock/')
const helpTitle = computed(() => stockHelp.value ? '个人炒股系统操作手册' : '任务管理操作手册')
const helpChapters = computed(() => stockHelp.value ? stockChapters : chapters)
const helpLocation = computed(() => ({
  path: stockHelp.value ? '/help/stock/' : '/help/tasks/',
  query: { section: current.value === 'help'
    ? helpChapters.value.find(c => c.id === route.query.section)?.id
    : chapterFor(route.path, helpChapters.value).id },
}))
const stockExpanded=ref(false)
watch([current,()=>session.value?.authenticated],([section,signedIn])=>{
  if(!signedIn)stockExpanded.value=false
  else if(section==='stock')stockExpanded.value=true
},{immediate:true})
const sectionLabel: Record<string, string> = {
  tasks: '任务列表', goals: '目标管理', summaries: '每日总结',
  daily_plan: '今日计划', settings: '模型设置', dashboard: '总驾驶舱', stock: '个人炒股系统', module: '业务模块',
}
const activeItem = computed(() => {
  const currentPath = route.path
  const entries = session.value?.navigation.flatMap(item => [...(item.children ?? []), item]) ?? []
  let bestLength = 0
  let selected
  for (const item of entries) {
    const path = pageRoute(item.path).split(/[?#]/, 1)[0]
    const prefix = path.endsWith('/') ? path : path + '/'
    if (path.length > bestLength && (currentPath === path || (path !== '/' && currentPath.startsWith(prefix)))) {
      selected = item
      bestLength = path.length
    }
  }
  return selected
})
const parentItem = computed(()=>session.value?.navigation.find(item=>item.children?.includes(activeItem.value!)))
watch(() => route.fullPath, () => {
  menuOpen.value=false
  if(parentItem.value)hiddenGroups.value=hiddenGroups.value.filter(key=>key!==parentItem.value?.key)
})

function returnDestination(value: unknown): string {
  if (typeof value !== 'string') return '/'
  const path = value.split(/[?#]/, 1)[0]
  if (!/^\/(?:[A-Za-z0-9_-]+(?:\/[A-Za-z0-9_-]+)*\/?)?$/.test(path)
      || /^\/(?:login|api|static|app)(?:\/|$)/.test(path)) return '/'
  return value
}

async function refresh() {
  session.value = await request<Session>(basePath, 'session')
}

async function alignSessionRoute() {
  if (!session.value?.authenticated && route.path !== '/login/') {
    const next = route.fullPath === '/' ? null : returnDestination(route.fullPath)
    await router.replace({ path: '/login/', query: next ? { next } : {} })
  } else if (session.value?.authenticated && route.path === '/login/') {
    await router.replace(returnDestination(route.query.next))
  }
}

async function startSession() {
  connectionError.value = false
  try {
    await refresh()
    await alignSessionRoute()
  } catch {
    connectionError.value = true
  }
}

async function recoverSession() {
  if (!session.value?.authenticated) return
  const next = returnDestination(route.fullPath)
  recovering.value = true
  session.value = { ...session.value, authenticated: false, navigation: [] }
  try {
    await router.replace({ path: '/login/', query: { next } })
    await startSession()
  } finally {
    recovering.value = false
  }
}

async function login() {
  if (loginPending.value) return
  busy.value = true
  error.value = ''
  const destination = returnDestination(route.query.next)
  try {
    await request(basePath, 'login', {
      username: username.value, password: password.value, csrf_token: session.value?.csrf_token,
    })
    password.value = ''
    const signedIn = await request<Session>(basePath, 'session')
    await router.replace(destination)
    session.value = signedIn
  } catch (failure) {
    error.value = (failure as Error).message
  } finally {
    busy.value = false
  }
}

async function logout() {
  if(stockWorkspace.value && !await stockWorkspace.value.canLeave())return
  busy.value = true
  error.value = ''
  try {
    await request(basePath, 'logout', { csrf_token: session.value?.csrf_token })
    menuOpen.value = false
    await refresh()
    await router.replace('/login/')
  } catch (failure) {
    error.value = (failure as Error).message
  } finally {
    busy.value = false
  }
}
onMounted(() => {
  window.addEventListener(ACCESS_DENIED_EVENT, concealWorkspace)
  window.addEventListener(SESSION_EXPIRED_EVENT, recoverSession)
  if (session.value) void alignSessionRoute()
})
onUnmounted(() => {
  window.removeEventListener(ACCESS_DENIED_EVENT, concealWorkspace)
  window.removeEventListener(SESSION_EXPIRED_EVENT, recoverSession)
})
</script>

<template>
  <a class="skip-link" href="#content">跳到主要内容</a>
  <main v-if="connectionError" id="content" tabindex="-1">
    <FrontendResult :status="503" offline retry @retry="startSession"/>
  </main>
  <main v-else-if="!session" id="content" class="loading" role="status" aria-label="加载页面"><span class="startup-line startup-heading"></span></main>
  <main v-else-if="!session.authenticated" id="content" class="login-page" tabindex="-1">
    <section class="login-card">
      <div class="brand-mark">W</div>
      <h1>MyWellife</h1>
      <h2>登录工作台</h2>
      <a-alert class="workspace-alert" v-if="error" type="error" role="alert">{{ error }}</a-alert>
      <form @submit.prevent="login">
        <label for="username">账户名</label>
        <a-input v-model="username" :input-attrs="{ id:'username', autocomplete:'username', required:true }" :disabled="loginPending"/>
        <label for="password">密码</label>
        <a-input-password v-model="password" :input-attrs="{ id:'password', autocomplete:'current-password', required:true }" :disabled="loginPending"/>
        <a-button html-type="submit" type="primary" long :loading="loginPending" :disabled="loginPending">登录</a-button>
      </form>
    </section>
  </main>
  <div v-else class="shell" :class="{ 'menu-open': menuOpen, 'is-collapsed': collapsed }" @keydown.esc="closeMenu">
    <header class="topbar">
      <a-button ref="menuTrigger" class="mobile-toggle" aria-controls="main-navigation" :aria-expanded="menuOpen" @click="toggleMenu">菜单</a-button>
      <router-link class="brand" to="/" @click="menuOpen = false"><span class="brand-mark">W</span>MyWellife</router-link>
      <a-button class="collapse-toggle" type="text" aria-controls="main-navigation" :aria-expanded="!collapsed"
                :aria-label="collapsed ? '展开导航' : '收起导航'" @click="collapsed = !collapsed">
        <template #icon><IconMenuUnfold v-if="collapsed"/><IconMenuFold v-else/></template>
      </a-button>
      <span class="topbar-caption">个人事务工作台</span>
      <router-link class="help-link" :to="helpLocation" target="_blank" rel="noopener" :title="'在新标签页打开'+helpTitle" :aria-label="'帮助（新标签页打开'+helpTitle+'）'">帮助</router-link>
      <a-button :loading="busy" @click="logout">退出</a-button>
    </header>
    <button v-if="menuOpen" class="menu-backdrop" aria-label="关闭菜单" @click="closeMenu"></button>
    <aside id="main-navigation" class="sidebar">
      <nav aria-label="主导航">
        <ul>
          <li v-for="item in session.navigation" :key="item.key" :class="{'nav-settings':item.key==='settings'}">
            <div class="nav-group">
            <router-link :to="pageRoute(item.path)" custom v-slot="{ href, navigate }">
              <a :ref="el => bindMenuLink(item.key, el)" :href="href" :title="item.label" :aria-label="item.label" :class="{ 'is-current': activeItem === item || (parentItem===item && (collapsed||!expanded(item.key))) }" :aria-current="activeItem === item ? 'page' : undefined"
                 @click="menuOpen = false; navigate($event)"><component :is="navIcons[item.key]||IconApps" aria-hidden="true"/><span>{{ item.label }}</span></a>
            </router-link>
            <button v-if="item.children?.length" type="button" :aria-expanded="expanded(item.key)"
                :aria-label="(expanded(item.key)?'收起':'展开')+item.label" @click="toggleGroup(item.key)">
                <IconDown v-if="expanded(item.key)"/><IconRight v-else/>
              </button>
            </div>
            <ul v-if="item.children?.length && expanded(item.key)">
              <li v-for="child in item.children" :key="child.key">
                <router-link :to="pageRoute(child.path)" custom v-slot="{ href, navigate }">
                  <a :ref="el => bindMenuLink(child.key, el)" :href="href" :class="{ 'is-current': activeItem === child }" :aria-current="activeItem === child ? 'page' : undefined"
                     @click="menuOpen = false; navigate($event)">{{ child.label }}</a>
                </router-link>
              </li>
            </ul>
          </li>
        </ul>
      </nav>
    </aside>
    <main id="content" class="content" :inert="menuOpen" tabindex="-1">
      <a-alert class="workspace-alert" v-if="error" type="error" role="alert">{{ error }}</a-alert>
      <nav class="breadcrumb" aria-label="面包屑">
        <router-link to="/">MyWellife</router-link>
        <template v-if="parentItem"><IconRight/><router-link :to="pageRoute(parentItem.path)">{{parentItem.label}}</router-link></template>
        <IconRight/><router-link v-if="route.path.startsWith('/stock/positions/') && route.path!=='/stock/positions/'" :to="{path:'/stock/positions/',query:{cutoff:route.query.cutoff,tab:route.query.tab}}">持仓与自选</router-link><span v-else>{{current === 'help' ? helpTitle : activeItem?.label||sectionLabel[current]}}</span>
        <template v-if="route.path.startsWith('/stock/positions/') && route.path!=='/stock/positions/'"><IconRight/>个股详情</template>
      </nav>
      <FrontendResult v-if="forbidden" :status="403" retry @retry="forbidden=false"/>
      <TaskHelp v-else-if="current === 'help'" :key="route.path" :section="String(route.query.section ?? '')"
                :stock="stockHelp" :chapters="helpChapters" :title="helpTitle"
                @select="section => router.replace({path:route.path,query:{section}})">
        <nav class="tm-books" aria-label="选择手册">
          <router-link to="/help/tasks/">任务管理</router-link>
          <router-link to="/help/stock/">个人炒股系统</router-link>
        </nav>
      </TaskHelp>
      <DashboardQueues v-else-if="(isTasks||current==='goals')&&['focus','late','soon','pending','ideas','carry'].includes(String(route.query.queue))" :key="route.fullPath"/>
      <TasksWorkspace v-else-if="isTasks" :csrf="session.csrf_token"/>
      <GoalsWorkspace v-else-if="current === 'goals'" :csrf="session.csrf_token"/>
      <SummariesWorkspace v-else-if="current === 'summaries'" :csrf="session.csrf_token"/>
      <TodayWorkspace v-else-if="current === 'daily_plan'" :csrf="session.csrf_token"/>
      <DashboardWorkspace v-else-if="current === 'dashboard'" :csrf="session.csrf_token"/>
      <ModelsWorkspace v-else-if="current === 'settings'" :csrf="session.csrf_token"/>
      <StockWorkspace ref="stockWorkspace" :key="session.csrf_token" :workbook-draft="workbookDraft" :quote-session="quoteSession" v-else-if="current === 'stock'" :csrf="session.csrf_token"/>
      <ModuleWorkspace v-else-if="route.path !== '/login/'" :key="route.path" :csrf="session.csrf_token"/>
    </main>
  </div>
</template>

<style scoped>
.help-link{display:inline-flex;align-items:center;justify-content:center;min-height:40px;min-width:40px;color:#6041cd;font-weight:500}
.help-link:hover{text-decoration:underline}
@media(max-width:768px){
  .help-link{margin-left:auto}
  .topbar .help-link + .arco-btn{margin-left:0}
}
@media(max-width:370px){
  .topbar{padding:0 8px;gap:6px}
  .topbar .brand{gap:5px;font-size:14px}
  .topbar .arco-btn{padding:0 9px}
}
</style>
