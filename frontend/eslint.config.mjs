import { fileURLToPath } from 'node:url'
import ts from '@typescript-eslint/parser'
import vue from 'vue-eslint-parser'

const transportPath = fileURLToPath(new URL('./src/api.ts', import.meta.url))

function unwrap(node) {
  const wrappers = ['TSNonNullExpression', 'TSAsExpression', 'TSTypeAssertion', 'TSSatisfiesExpression',
    'TSInstantiationExpression', 'ChainExpression']
  while (wrappers.includes(node.type) || node.type === 'SequenceExpression') {
    node = node.type === 'SequenceExpression' ? node.expressions.at(-1) : node.expression
  }
  return node
}

function staticString(expression) {
  const node = unwrap(expression)
  if (node.type === 'Literal' && typeof node.value === 'string') return node.value
  if (node.type === 'BinaryExpression' && node.operator === '+') {
    const left = staticString(node.left)
    const right = staticString(node.right)
    if (left !== undefined && right !== undefined) return left + right
  }
  if (node.type === 'TemplateLiteral') {
    let name = node.quasis[0].value.cooked
    for (const [index, value] of node.expressions.entries()) {
      const part = staticString(value)
      if (part === undefined) return undefined
      name += part + node.quasis[index + 1].value.cooked
    }
    return name
  }
}

function property(node) {
  return node.computed ? staticString(node.property) : node.property.name
}

function calledMethod(expression) {
  const callee = unwrap(expression)
  if (callee.type !== 'MemberExpression') return callee.name
  const method = property(callee)
  return ['call', 'apply', 'bind'].includes(method) ? calledMethod(callee.object) : method
}

function insideTransport(context, node) {
  const owner = context.sourceCode.getAncestors(node).findLast(parent =>
    ['FunctionDeclaration', 'FunctionExpression', 'ArrowFunctionExpression'].includes(parent.type))
  return owner?.type === 'FunctionDeclaration' && owner.id?.name === 'transport' && owner.parent.type === 'Program'
}

function boundaries(context) {
  const isVue = context.filename.endsWith('.vue')
  const isTransport = context.filename === transportPath
  const report = (node, message) => context.report({ node, message })
  const listeners = {
    CallExpression(node) {
      const method = calledMethod(node.callee)
      if (method === 'fetch' && !(isTransport && insideTransport(context, node))) {
        report(node, '请使用 api.ts 的请求封装')
      }
      if (method === 'XMLHttpRequest') report(node, '禁止直接发送 XMLHttpRequest')
      if (isVue && ['querySelector', 'querySelectorAll', 'getElementById', 'getElementsByClassName',
        'createElement', 'insertAdjacentHTML', 'getElementsByTagName', 'appendChild', 'removeChild',
        'replaceChildren', 'replaceChild', 'insertBefore', 'getElementsByName'].includes(method)) {
        report(node, '组件内使用 Vue 引用和响应式渲染')
      }
    },
    NewExpression(node) {
      if (calledMethod(node.callee) === 'XMLHttpRequest') {
        report(node, '禁止直接创建 XMLHttpRequest')
      }
    },
    MemberExpression(node) {
      const owner = unwrap(node.object)
      if (property(node) === 'log' && (owner.name === 'console' ||
        (owner.type === 'MemberExpression' && property(owner) === 'console'))) {
        report(node, '请移除调试日志')
      }
    },
    AssignmentExpression(node) {
      if (isVue && node.left.type === 'MemberExpression' &&
        ['innerHTML', 'outerHTML', 'textContent', 'innerText'].includes(property(node.left))) {
        report(node, '组件内使用 Vue 响应式渲染')
      }
    },
  }
  const services = context.sourceCode.parserServices
  return isVue ? services.defineTemplateBodyVisitor(listeners, listeners) : listeners
}

export default [{
  files: ['{src,public}/**/*.{js,ts,vue}'],
  languageOptions: { parser: ts },
  plugins: { quality: { rules: { boundaries: { create: boundaries } } } },
  rules: {
    'quality/boundaries': 'error',
    'max-lines': ['error', 500],
    'max-lines-per-function': ['error', 80],
  },
}, {
  files: ['{src,public}/**/*.vue'],
  languageOptions: { parser: vue, parserOptions: { parser: ts, sourceType: 'module' } },
}]
