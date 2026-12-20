const test = require('node:test')
const assert = require('node:assert/strict')
const { once } = require('node:events')
const app = require('./server')

test('ReferenceError route reaches the SDK and Express error handler', { timeout: 5000 }, async t => {
  const request = global.fetch
  const telemetry = new Promise(resolve => {
    t.mock.method(global, 'fetch', async (url, options) => {
      resolve(JSON.parse(options.body))
      return new Response(null, { status: 202 })
    })
  })
  const server = app.listen(0, '127.0.0.1')
  t.after(() => server.close())
  await once(server, 'listening')
  const response = await request(`http://127.0.0.1:${server.address().port}/crash-reference-error`)
  assert.equal(response.status, 500)
  assert.match((await response.json()).message, /nonExistentService is not defined/)
  const payload = await telemetry
  assert.equal(payload.name, 'ReferenceError')
  assert.equal(payload.route, '/crash-reference-error')
  assert.equal(payload.release, 'v1.0.0')
})

test('both CDN scripts request anonymous CORS for browser error details', () => {
  const html = require('node:fs').readFileSync(require('node:path').join(__dirname, 'public/index.html'), 'utf8')
  const scripts = html.match(/<script [^>]*src="https:[^>]+>/g) || []
  assert.equal(scripts.length, 2)
  for (const tag of scripts) assert.match(tag, /crossorigin="anonymous"/)
})
