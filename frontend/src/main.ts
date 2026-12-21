import { createApp } from 'vue'
import ArcoVue from '@arco-design/web-vue'
import '@arco-design/web-vue/dist/arco.css'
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
  const app = createApp(App, { initialSession }).use(ArcoVue).use(router)
  await router.isReady()
  app.mount('#app')
}
void mountApplication()
