import test from 'node:test'
import assert from 'node:assert/strict'
import { authError } from '../src/lib/authError.ts'

test('auth forms receive only displayable text for FastAPI validation errors', () => {
  const error = { loc: ['body', 'password'], type: 'string_too_long', input: 'private' }
  assert.equal(authError([error], 'Failed'), 'Use a password with at most 1,024 characters.')
  assert.equal(authError([{ ...error, type: 'unknown' }], 'Failed'), 'Failed')
  assert.equal(authError('Invalid credentials', 'Failed'), 'Invalid credentials')
  assert.equal(authError(null, 'Failed'), 'Failed')
})
