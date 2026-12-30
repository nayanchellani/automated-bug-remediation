import test from 'node:test'
import assert from 'node:assert/strict'
import { copyText } from '../src/lib/clipboard.ts'

function setup({ writeText, execCommand, focusable = true }) {
  const calls = []
  const field = { style: {}, focus() { if (focusable) document.activeElement = field }, select() {}, remove() { calls.push('removed') } }
  const document = {
    activeElement: null,
    createElement: () => field,
    execCommand(command) { calls.push([command, field.value]); return execCommand() },
  }
  Object.defineProperty(globalThis, 'document', { value: document, configurable: true })
  Object.defineProperty(globalThis, 'navigator', { value: { clipboard: writeText && { writeText } }, configurable: true })
  return { calls, button: { after: () => calls.push('added'), focus: () => calls.push('refocused') } }
}
const denied = async () => { throw new Error('denied') }

test('reports success only after the clipboard accepts the text', async () => {
  const { calls, button } = setup({ writeText: async () => {}, execCommand: () => false })
  assert.equal(await copyText('key', button), true)
  assert.deepEqual(calls, [])
})

test('falls back when the clipboard is denied or missing', async () => {
  for (const writeText of [denied, undefined]) {
    const { calls, button } = setup({ writeText, execCommand: () => true })
    assert.equal(await copyText('key', button), true)
    assert.deepEqual(calls, ['added', ['copy', 'key'], 'removed', 'refocused'])
  }
})

test('reports failure and cleans up when every method fails', async () => {
  for (const options of [
    { execCommand: () => false },
    { execCommand: () => { throw new Error('blocked') } },
    { execCommand: () => true, focusable: false },
  ]) {
    const { calls, button } = setup({ writeText: denied, ...options })
    assert.equal(await copyText('key', button), false)
    assert.deepEqual(calls.slice(-2), ['removed', 'refocused'])
  }
})
