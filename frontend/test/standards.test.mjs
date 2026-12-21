import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ESLint } from 'eslint'

const eslint = new ESLint()
async function violations(source, filePath = 'src/Example.vue') {
  const [result] = await eslint.lintText(source, { filePath })
  assert.equal(result.fatalErrorCount, 0)
  return result.messages.map(message => message.ruleId)
}

const vue = code => '<script setup lang="ts">\n' + code + '\n</script>'

test('Vue code and template handlers cannot bypass the request wrapper', async () => {
  for (const code of ['fetch(url)', 'window.fetch(url)', 'new XMLHttpRequest()', "console['log'](1)",
                      'document.querySelector<HTMLElement>(key)', 'el.innerHTML = value']) {
    assert.ok((await violations(vue(code))).includes('quality/boundaries'), code)
  }
  assert.ok((await violations('<template><button @click="fetch(url)"/></template>'))
    .includes('quality/boundaries'))
  assert.deepEqual(await violations(vue("// fetch(url)\nconst s = 'console.log()'\nrefEl.value?.focus()")), [])
})

test('file and function limits and the exact API transport boundary', async () => {
  const longBody = 'void 0;\n'.repeat(79)
  assert.ok((await violations(vue('function f(){\n' + longBody + '}'))).includes('max-lines-per-function'))
  assert.ok((await violations('// comment\n'.repeat(501), 'src/sample.ts')).includes('max-lines'))
  assert.deepEqual(await violations('function transport() { fetch(url) }', 'src/api.ts'), [])
  for (const path of ['public/src/api.ts', 'src/vendor/src/api.ts']) {
    assert.ok((await violations('function transport() { fetch(url) }', path)).includes('quality/boundaries'), path)
  }
  for (const code of [
    'function other() { fetch(url) }',
    'function other() { fetch!(url) }',
    'function other() { fetch.call(window, url) }',
    'function other() { window.fetch.apply(window, [url]) }',
    'function other() { (0, window.fetch)(url) }',
    'function other() { console!.log(1) }',
    'function other() { window["fetch" as const](url) }',
    'function other() { window[`fetch`](url) }',
    'function other() { new window["XMLHttpRequest" as const]() }',
    'function other() { window["fe" + "tch"](url) }',
    'function other() { (fetch as typeof fetch)(url) }',
    'function other() { (window.fetch satisfies typeof fetch)(url) }',
    'function other() { function transport() { fetch(url) } }',
    'function transport() { const other = () => fetch(url) }',
  ]) {
    assert.ok((await violations(code, 'src/api.ts')).includes('quality/boundaries'), code)
  }
})

test('comments and non-network constructors do not trip boundary checks', async () => {
  assert.deepEqual(await violations(vue("const x = new (getFactory())(); // document.querySelector('a')")), [])
})

test('public sources and imperative DOM writes are checked too', async () => {
  assert.ok((await violations('fetch(url)', 'public/tool.ts')).includes('quality/boundaries'))
  assert.ok((await violations(vue('document.body.appendChild(el)'), 'public/View.vue'))
    .includes('quality/boundaries'))
  assert.ok((await violations(vue('document.body.appendChild(el)'))).includes('quality/boundaries'))
})
