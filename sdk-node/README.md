# Triage Engine for Node.js and browsers

Capture JavaScript exceptions and upload source snapshots to your [Triage Engine server](https://github.com/nayanchellani/automated-bug-remediation#local-setup). The package includes TypeScript declarations, Express middleware, a browser bundle and the `triage` CLI.

```sh
npm install triage-engine-sdk
```

Use Node.js 18 or newer. Create a project in **API Keys & Telemetry**. Use a telemetry key for reporting and a separate private upload key for snapshots. Use HTTPS outside local development.

## Node.js and Express

Set `TRIAGE_API_KEY`, `TRIAGE_URL` (the API base URL) and `TRIAGE_RELEASE` in the process environment. Initialize once at startup.

```js
const { init, triageMiddleware, captureException } = require('triage-engine-sdk')

init({
  apiKey: process.env.TRIAGE_API_KEY,
  endpoint: process.env.TRIAGE_URL || 'http://localhost:8000',
  release: process.env.TRIAGE_RELEASE,
  environment: process.env.NODE_ENV || 'development',
})
```

For Express, add `app.use(triageMiddleware())` after routes and before your final error handler. Call `captureException(error)` for exceptions your application handles itself. Avoid sending secrets in error messages.

By default, the SDK reports uncaught exceptions and unhandled rejections and then exits the Node process with status 1. Set `autoCapture: false` if your application manages its own fatal error handlers.

## Browser

Import the browser entry with your bundler. Configure `INGEST_ORIGINS` on your server to allow the page origin.

```js
import { init } from 'triage-engine-sdk/browser'

init({
  apiKey: 'YOUR_PUBLIC_TELEMETRY_KEY',
  endpoint: 'https://api.example.com',
  release: 'build-123',
})
```

For a script tag, serve the file resolved by `require.resolve('triage-engine-sdk/browser.global.js')` and call `window.Triage.init(options)`. Browser keys are public. Never ship upload keys or AI credentials to a browser.

## Source snapshots

From the application root, set `TRIAGE_URL` and `TRIAGE_UPLOAD_KEY` in a trusted shell or CI job. Inspect the directory for embedded secrets before uploading. Use the same release ID as the running app.

```sh
npx triage push --release build-123
```

See the [Express and React demo](https://github.com/nayanchellani/automated-bug-remediation/tree/main/demo-app) for a complete example.
