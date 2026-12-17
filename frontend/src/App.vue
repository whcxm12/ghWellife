<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { IconMenuFold, IconMenuUnfold } from '@arco-design/web-vue/es/icon'
import { request, SESSION_EXPIRED_EVENT, type Session } from './api'
import { basePath, router } from './main'
import DashboardWorkspace from './DashboardWorkspace.vue'
import FrontendResult from './FrontendResult.vue'
import GoalsWorkspace from './GoalsWorkspace.vue'
import ModelsWorkspace from './ModelsWorkspace.vue'
import ModuleWorkspace from './ModuleWorkspace.vue'
import {createWorkbookDraft,createQuoteSession} from './stock-workbook-draft'
import StockWorkspace from './StockWorkspace.vue'
import SummariesWorkspace from './SummariesWorkspace.vue'
import TasksWorkspace from './TasksWorkspace.vue'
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
const menuOpen = ref(false)
const collapsed = ref(false)
const username = ref('')
const password = ref('')

const isTasks = computed(() => /^\/(?:tasks(?:\/\d+)?|projects\/\d+|maintenance-rules\/\d+|ideas\/\d+\/new-project)\/$/.test(route.path))
const current = computed(() => {
  if (isTasks.value) return 'tasks'
  if (/^\/goals(?:\/(?:\d+|draft|week|month))?\/$/.test(route.path)) return 'goals'
  if (/^\/summaries(?:\/\d{4}-\d{2}-\d{2})?\/$/.test(route.path)) return 'summaries'
  if (/^\/daily-plan\/(?:settings\/)?$/.test(route.path)) return 'daily_plan'
  if (route.path === '/settings/ai/') return 'settings'
  if (route.path === '/') return 'dashboard'
  if (/^\/stock\/(?:$|(?:positions(?:\/(?:SH|SZ|BJ)\d{6})?|trades|funds|profit|data)\/$)/.test(route.path)) return 'stock'
  return 'module'
})
const stockExpanded=ref(false)
watch([current,()=>session.value?.authenticated],([section,signedIn])=>{
  if(!signedIn)stockExpanded.value=false
  else if(section==='stock')stockExpanded.value=true
},{immediate:true})
const sectionLabel: Record<string, string> = {
  tasks: '任务与项目', goals: '目标管理', summaries: '每日总结',
  daily_plan: '今日计划', settings: '模型设置', dashboard: '总驾驶舱', stock: '个人炒股系统', module: '业务模块',
}
const activeItem = computed(() => {
  const currentPath = isTasks.value ? '/tasks/' : route.path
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
watch(() => route.fullPath, () => { menuOpen.value = false })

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
  window.addEventListener(SESSION_EXPIRED_EVENT, recoverSession)
  if (session.value) void alignSessionRoute()
})
onUnmounted(() => window.removeEventListener(SESSION_EXPIRED_EVENT, recoverSession))
</script>

<template>
  <a class="skip-link" href="#content">跳到主要内容</a>
  <main v-if="connectionError" id="content" tabindex="-1">
    <FrontendResult :status="503" retry @retry="startSession"/>
  </main>
  <main v-else-if="!session" id="content" class="loading" role="status" aria-label="加载页面"><span class="startup-line startup-heading"></span></main>
  <main v-else-if="!session.authenticated" id="content" class="login-page" tabindex="-1">
    <section class="login-card">
      <div class="brand-mark">W</div>
      <h1>MyWellife</h1>
      <h2>登录工作台</h2>
      <a-alert v-if="error" type="error" role="alert">{{ error }}</a-alert>
      <form @submit.prevent="login">
        <label for="username">账户名</label>
        <a-input v-model="username" :input-attrs="{ id:'username', autocomplete:'username', required:true }" :disabled="loginPending"/>
        <label for="password">密码</label>
        <a-input-password v-model="password" :input-attrs="{ id:'password', autocomplete:'current-password', required:true }" :disabled="loginPending"/>
        <a-button html-type="submit" type="primary" long :loading="loginPending" :disabled="loginPending">登录</a-button>
      </form>
    </section>
  </main>
  <div v-else class="shell" :class="{ 'menu-open': menuOpen, 'is-collapsed': collapsed }" @keydown.esc="menuOpen = false">
    <header class="topbar">
      <a-button class="mobile-toggle" aria-controls="main-navigation" :aria-expanded="menuOpen" @click="menuOpen = !menuOpen">菜单</a-button>
      <router-link class="brand" to="/" @click="menuOpen = false"><span class="brand-mark">W</span>MyWellife</router-link>
      <a-button class="collapse-toggle" type="text" aria-controls="main-navigation" :aria-expanded="!collapsed"
                :aria-label="collapsed ? '展开导航' : '收起导航'" @click="collapsed = !collapsed">
        <template #icon><IconMenuUnfold v-if="collapsed"/><IconMenuFold v-else/></template>
      </a-button>
      <span class="topbar-caption">个人事务工作台</span>
      <a-button :loading="busy" @click="logout">退出</a-button>
    </header>
    <button v-if="menuOpen" class="menu-backdrop" aria-label="关闭菜单" @click="menuOpen = false"></button>
    <aside id="main-navigation" class="sidebar">
      <nav aria-label="主导航">
        <ul>
          <li v-for="item in session.navigation" :key="item.key">
            <router-link :to="pageRoute(item.path)" custom v-slot="{ href, navigate }">
              <a :href="href" :class="{ 'is-current': activeItem === item }" :aria-current="activeItem === item ? 'page' : undefined"
                 @click="menuOpen = false; navigate($event)">{{ item.label }}</a>
            </router-link>
            <ul v-if="item.children?.length && (item.key !== 'stock' || stockExpanded)">
              <li v-for="child in item.children" :key="child.key">
                <router-link :to="pageRoute(child.path)" custom v-slot="{ href, navigate }">
                  <a :href="href" :class="{ 'is-current': activeItem === child }" :aria-current="activeItem === child ? 'page' : undefined"
                     @click="menuOpen = false; navigate($event)">{{ child.label }}</a>
                </router-link>
              </li>
            </ul>
          </li>
        </ul>
      </nav>
    </aside>
    <main id="content" class="content" tabindex="-1">
      <a-alert v-if="error" type="error" role="alert">{{ error }}</a-alert>
      <div class="breadcrumb">MyWellife / {{ sectionLabel[current] }}</div>
      <TasksWorkspace v-if="isTasks" :csrf="session.csrf_token"/>
      <GoalsWorkspace v-else-if="current === 'goals'" :csrf="session.csrf_token"/>
      <SummariesWorkspace v-else-if="current === 'summaries'" :csrf="session.csrf_token"/>
      <TodayWorkspace v-else-if="current === 'daily_plan'" :csrf="session.csrf_token"/>
      <DashboardWorkspace v-else-if="current === 'dashboard'"/>
      <ModelsWorkspace v-else-if="current === 'settings'" :csrf="session.csrf_token"/>
      <StockWorkspace ref="stockWorkspace" :key="session.csrf_token" :workbook-draft="workbookDraft" :quote-session="quoteSession" v-else-if="current === 'stock'" :csrf="session.csrf_token"/>
      <ModuleWorkspace v-else-if="route.path !== '/login/'" :key="route.path" :csrf="session.csrf_token"/>
    </main>
  </div>
</template>
