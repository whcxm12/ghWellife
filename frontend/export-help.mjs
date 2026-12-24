// Run from frontend with an external output filename. No runtime network dependencies.
import { build } from 'vite'
import vue from '@vitejs/plugin-vue'
import { readFile, writeFile } from 'node:fs/promises'

const destination = process.argv[2]
if (!destination?.endsWith('.html')) throw new Error('Provide an HTML output filename')
const stock = process.argv[3] === 'stock'
const title = (stock ? '个人炒股系统' : '任务管理') + '操作手册'
const entry = 'virtual:offline-help'
const bundles = await build({
  configFile: false, publicDir: false,
  plugins: [vue(), {
    name: 'offline-help',
    resolveId(id) { if (id === entry) return '\0' + id },
    load(id) {
      if (id === '\0' + entry) return `
        import { createApp, h, ref } from 'vue'
        import TaskHelp from '/src/help/TaskHelp.vue'
        import { ${stock ? 'stockChapters as chapters' : 'chapters'} } from '/src/help/${stock ? 'stock-' : ''}chapters.ts'
        const section = ref(location.hash.slice(1))
        window.addEventListener('hashchange', () => { section.value = location.hash.slice(1) })
        createApp({render: () => h(TaskHelp, { offline:true, stock:${stock}, chapters, title:${JSON.stringify(title)}, section:section.value,
          onSelect: id => { section.value = id; location.hash = id }
        })}).mount('#manual')
      `
    }
  }],
  define: { 'process.env.NODE_ENV': '"production"' },
  build: { write:false, rollupOptions:{input:entry}, lib:{entry, name:'Manual', formats:['iife']} }
})
const files = [bundles].flat()[0].output
const script = files.find(f => f.type === 'chunk').code
const styles = files.find(f => f.fileName.endsWith('.css')).source
const license = await readFile('node_modules/vue/LICENSE','utf8')
await writeFile(destination, `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>MyWellife · ${title}</title>
<style>body{margin:0;background:#f5f6fa;font-family:system-ui,"Microsoft YaHei",sans-serif}${styles}</style></head>
<body><main id="manual"></main>
<!-- Vue · ${license} -->
<script>${script.replace(/<\/script/gi, '<\\/script')}</script></body></html>\n`)
