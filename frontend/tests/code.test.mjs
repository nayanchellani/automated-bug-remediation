import test from 'node:test'
import assert from 'node:assert/strict'
import { languageOf, parseCodeSlice } from '../src/lib/code.ts'
import { buildSnapshotTree } from '../src/lib/snapshot-tree.ts'

test('code slices lose the markers but keep line numbers', () => {
  assert.deepEqual(parseCodeSlice('   9 | a | b\n> 10 | \n  11 |   c'), { code: 'a | b\n\n  c', startLine: 9, errorLine: 10 })
  assert.deepEqual(parseCodeSlice('plain\ntext'), { code: 'plain\ntext', startLine: 1 })
  assert.equal(languageOf('src/App.TSX'), 'tsx')
  assert.equal(languageOf(null), 'log')
})

test('snapshot paths become a tree with folders first', () => {
  const { nodes, folders } = buildSnapshotTree([
    { path: 'z.js', size: 1 }, { path: 'src/b.js', size: 2 }, { path: 'src/lib/a.js', size: 3 }, { path: '__proto__/x', size: 4 },
  ])
  assert.deepEqual(folders.sort(), ['__proto__', 'src', 'src/lib'])
  assert.deepEqual(nodes.map((node) => node.name), ['__proto__', 'src', 'z.js'])
  assert.deepEqual(nodes[1].children.map((node) => node.id), ['src/lib', 'src/b.js'])
  assert.equal(nodes[2].size, 1)
})
