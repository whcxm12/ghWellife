<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { Chapter, Article } from './chapters'
import './help.css'

const props = defineProps<{section?: string; offline?: boolean; stock: boolean; chapters: Chapter[]; title: string}>()
// The parent remounts the reader when switching manuals.
const chapters = props.chapters
const hot = props.stock ? ['补行情','逆回购','交易周期','历史更正'] : ['大石头','延期','结转','恢复规则']
const emit = defineEmits<{select: [id: string]}>()
const active = computed(() => chapters.find(c => c.id === props.section) ?? chapters[0])
const query = ref('')
const keywords = computed(() => query.value.trim().toLowerCase().split(/\s+/).filter(Boolean))
const searching = computed(() => keywords.value.length > 0)
const input = ref<HTMLInputElement>()
const reading = ref<HTMLElement>()
const opened = ref(new Set<string>())
const total = chapters.reduce((n, c) => n + c.articles.length, 0)
function matches(name: string, article: Article) {
  const text = [name, article.title, article.scene, ...article.steps, article.result, article.note].join(' ').toLowerCase()
  return keywords.value.every(word => text.includes(word))
}
const visible = computed(() => searching.value
  ? chapters.map(c => ({...c, articles: c.articles.filter(a => matches(c.name, a))})).filter(c => c.articles.length)
  : [active.value])
const titles = computed(() => visible.value.flatMap(c => c.articles.map(a => a.title)))
const allOpen = computed(() => titles.value.every(t => opened.value.has(t)))
function resetOpen() {
  opened.value = new Set(searching.value ? [] : [active.value.articles[0].title])
}
watch([active, keywords], resetOpen, { immediate: true })
function toggle(title: string) {
  if (opened.value.has(title)) opened.value.delete(title)
  else opened.value.add(title)
}
function clearSearch() {
  query.value = ''
  input.value?.focus()
}
async function select(id: string) {
  query.value = ''
  emit('select', id)
  await nextTick()
  reading.value?.focus({preventScroll: true})
  if (window.matchMedia('(max-width: 1000px)').matches || (reading.value?.getBoundingClientRect().top ?? 0) < 60)
    reading.value?.scrollIntoView({block: 'start'})
}
function printAll() { window.print() }
</script>

<template>
  <div class="tm-help" :class="{'tm-offline': offline}">
    <div class="tm-head">
      <div>
        <div class="tm-eyebrow">MyWellife　/　使用帮助</div>
        <h1>{{title}}</h1>
      </div>
      <button class="tm-btn" @click="printAll">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M6 9V3h12v6M6 17H3V9h18v8h-3M6 14h12v7H6zM17 11.5h2"/></svg>
        打印全册
      </button>
    </div>
    <slot/>
    <div class="tm-find">
      <div class="tm-search">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg>
        <input ref="input" v-model="query" type="search" aria-label="搜索全册" :placeholder="stock ? '搜索全册，如「红股」' : '搜索全册，如「批量修改」'" @keydown.esc="clearSearch">
        <button v-if="query" @click="clearSearch">清空</button>
      </div>
      <div class="tm-hot"><span>常用</span><button v-for="s in hot" :key="s" @click="query = s">{{s}}</button></div>
    </div>
    <div class="tm-layout">
      <nav aria-label="手册目录" class="tm-nav">
        <div class="tm-caption">章节目录 <span>共 {{total}} 个主题</span></div>
        <button v-for="(chapter, i) in chapters" :key="chapter.id" :aria-current="!searching && active.id === chapter.id ? 'true' : undefined" @click="select(chapter.id)">
          <span>0{{i+1}}</span>{{chapter.name}}
        </button>
      </nav>
      <div ref="reading" tabindex="-1" class="tm-reading" role="region" aria-label="阅读区">
        <div class="tm-bar">
          <div aria-live="polite">
            <h2>{{ searching ? '搜索结果' : active.name }}</h2>
            <p>{{searching ? '全册找到 ' + titles.length + ' 个主题' : active.intro}}</p>
          </div>
          <button v-if="titles.length" class="tm-text" @click="opened = new Set(allOpen ? [] : titles)">{{allOpen?'全部收起':'全部展开'}}</button>
        </div>
        <div v-if="!titles.length" class="tm-none">
          <strong>没有找到相关操作</strong>
          <p>请试试更短的词，如{{stock ? '“股息”或“日 K”' : '“工时”或“标签”'}}。</p>
          <button class="tm-btn" @click="clearSearch">清空搜索</button>
        </div>
        <section v-for="c in visible" :key="c.id">
          <h3 v-if="searching" class="tm-group">{{c.name}}</h3>
          <article v-for="a in c.articles" :key="a.title" :class="{'tm-open':opened.has(a.title)}">
            <component :is="searching?'h4':'h3'">
              <button class="tm-topic" :aria-expanded="opened.has(a.title)" :aria-controls="'topic-'+a.title" @click="toggle(a.title)">
                <span>{{a.title}}<small>{{a.scene}}</small></span>
                <svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="m4 7 5 5 5-5"/></svg>
              </button>
            </component>
            <div v-show="opened.has(a.title)" :id="'topic-'+a.title" class="tm-steps">
              <ol><li v-for="step in a.steps" :key="step">{{step}}</li></ol>
              <p><b>操作结果</b>{{a.result}}</p>
              <p class="tm-note"><b>注意</b>{{a.note}}</p>
            </div>
          </article>
        </section>
      </div>
    </div>
    <div class="tm-print">
      <section v-for="(c,i) in chapters" :key="c.id">
        <h2>0{{i+1}}　{{c.name}}</h2>
        <article v-for="a in c.articles" :key="a.title"><h3>{{a.title}}</h3>
          <p>{{a.scene}}</p><ol><li v-for="s in a.steps" :key="s">{{s}}</li></ol>
          <p><b>操作结果　</b>{{a.result}}</p><p><b>注意　</b>{{a.note}}</p>
        </article>
      </section>
    </div>
  </div>
</template>
