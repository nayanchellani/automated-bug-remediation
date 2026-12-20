import test from 'node:test'
import assert from 'node:assert/strict'
import { replacement } from '../src/lib/replacement.ts'

test('line replacement preserves indentation and blank context', () => {
  assert.deepEqual(replacement('--- a\n+++ b\n@@ -5,2 +5,2 @@ fn\n-x\n+  y\n \n'), {
    startLine: 5, endLine: 6, cleanCode: '  y\n',
  })
})

test('multi-hunk changes, insertions, deletions and incomplete patches need a full diff', () => {
  for (const diff of [
    '@@ -1 +1 @@\n-x\n+y\n@@ -8 +8 @@\n-a\n+b',
    '@@ -1,0 +2 @@\n+y',
    '@@ -1 +1,0 @@\n-x',
    '@@ -1,2 +1,2 @@\n-x\n+y',
    'no patch',
  ]) assert.equal(replacement(diff), null)
})
