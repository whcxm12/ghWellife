import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
export default defineConfig({
  plugins:[vue()],
  resolve:{alias:{'resize-observer-polyfill':new URL('./src/native-resize-observer.ts',import.meta.url).pathname.replace(/^\/(?=[a-z]:)/i,'')}},
  base:'./',
  build:{rollupOptions:{output:{manualChunks(id){
    if(id.includes('/node_modules/'))return 'framework'
  }}},cssCodeSplit:false,outDir:'../mywellife/static/frontend',emptyOutDir:true},
  server:{proxy:{'/mywellife/api':'http://127.0.0.1:8000'}}
})
