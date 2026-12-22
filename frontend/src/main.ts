import { createApp } from 'vue'
import {
  Alert, Button, Card, Checkbox, Drawer, Empty, Input, Modal,
  Popconfirm, Progress, Select, Space, Steps, Tag, Textarea,
} from '@arco-design/web-vue'
import '@arco-design/web-vue/es/alert/style/css.js'
import '@arco-design/web-vue/es/button/style/css.js'
import '@arco-design/web-vue/es/card/style/css.js'
import '@arco-design/web-vue/es/checkbox/style/css.js'
import '@arco-design/web-vue/es/drawer/style/css.js'
import '@arco-design/web-vue/es/empty/style/css.js'
import '@arco-design/web-vue/es/input/style/css.js'
import '@arco-design/web-vue/es/modal/style/css.js'
import '@arco-design/web-vue/es/popconfirm/style/css.js'
import '@arco-design/web-vue/es/progress/style/css.js'
import '@arco-design/web-vue/es/select/style/css.js'
import '@arco-design/web-vue/es/space/style/css.js'
import '@arco-design/web-vue/es/steps/style/css.js'
import '@arco-design/web-vue/es/tag/style/css.js'
import '@arco-design/web-vue/es/textarea/style/css.js'
import './theme.css'
import './workbench.css'
import App from './App.vue'
import { request, type Session } from './api'
import { createRouter, createWebHistory } from 'vue-router'
export const appBase = document.querySelector<HTMLMetaElement>('meta[name="app-base"]')?.content.replace('__APP_BASE__','/mywellife/app/') || '/mywellife/app/'
export const basePath = appBase.replace(/app\/$/,'')
// Stock lists and reports may still be loading when the browser restores a history entry.
let stopRestoring: (()=>void) | undefined
export const router = createRouter({
  history:createWebHistory(appBase),
  routes:[{path:'/:pathMatch(.*)*',component:{render:()=>null}}],
  scrollBehavior(to, from, saved) {
    stopRestoring?.()
    const task=from.path.match(/^\/tasks\/(\d+)\/$/)
    if(task&&to.path==='/tasks/'&&from.query.from==='tasks'){
      const trigger=from.query.via==='row'?'.task-action':'.task-name'
      document.querySelector<HTMLElement>(`[data-task-id="${task[1]}"] ${trigger}`)?.focus({preventScroll:true})
    }
    if (!saved) return to.path !== from.path ? {top:0} : undefined
    if (!to.path.startsWith('/stock/') || document.documentElement.scrollHeight >= saved.top + innerHeight) return saved
    return new Promise(resolve => {
      const listener = new AbortController()
      const observer = new ResizeObserver(() => {
        if (document.documentElement.scrollHeight >= saved.top + innerHeight) finish(true)
      })
      const timeout = window.setTimeout(()=>finish(true), 5000)
      function finish(restore:boolean){
        observer.disconnect()
        clearTimeout(timeout)
        listener.abort()
        stopRestoring=undefined
        resolve(restore && saved ? saved : false)
      }
      stopRestoring=()=>finish(false)
      for(const event of ['wheel','touchstart','keydown','pointerdown']){
        window.addEventListener(event,stopRestoring,{once:true,passive:true,signal:listener.signal})
      }
      observer.observe(document.body)
    })
  }
})
async function mountApplication() {
  const initialSession = await request<Session>(basePath, 'session').catch(() => null)
  const app = createApp(App, { initialSession })
  // Input, Select and Steps register their password, option and step children.
  for (const component of [
    Alert, Button, Card, Checkbox, Drawer, Empty, Input, Modal,
    Popconfirm, Progress, Select, Space, Steps, Tag, Textarea,
  ]) app.use(component)
  app.use(router)
  await router.isReady()
  app.mount('#app')
}
void mountApplication()
