import { useState } from 'react'
import { CodeBlock } from './ui/code-block'

const pip = 'python -m pip install triage-engine-sdk'
const examples = [
  {
    name: 'Node.js',
    install: 'npm install triage-engine-sdk',
    language: 'typescript',
    hint: 'Initialize once in your server entry file, before registering routes.',
    code: `import { init } from 'triage-engine-sdk'

init({
  apiKey: process.env.TRIAGE_API_KEY,
  endpoint: process.env.TRIAGE_URL || 'http://localhost:8000',
})`,
  },
  {
    name: 'FastAPI',
    install: pip,
    language: 'python',
    hint: 'In main.py, initialize during startup. If you already have a lifespan, add triage.init() before its yield and register the middleware on your existing app.',
    code: `from contextlib import asynccontextmanager
from fastapi import FastAPI
import triage
from triage.integrations.asgi import TriageMiddleware

@asynccontextmanager
async def lifespan(app: FastAPI):
    triage.init()
    yield

app = FastAPI(lifespan=lifespan)
app.add_middleware(TriageMiddleware)`,
  },
  {
    name: 'Flask',
    install: pip,
    language: 'python',
    hint: 'In app.py or your application factory, run this after creating the Flask app.',
    code: `import triage
from triage.integrations.flask import install

triage.init()
install(app)`,
  },
  {
    name: 'Django',
    install: pip,
    language: 'python',
    hint: 'In apps.py, add this method to an installed app’s AppConfig class. If ready() already exists, merge the method body into it.',
    code: `def ready(self):
    import triage
    from django.conf import settings
    from triage.integrations.django import install

    triage.init(project_root=settings.BASE_DIR)
    install()`,
  },
] as const

export function SdkSetup() {
  const [example, select] = useState<(typeof examples)[number]>(examples[0])
  return (
    <div className="mx-auto max-w-xl space-y-3 text-left">
      <div role="group" aria-label="Server framework" className="grid grid-cols-2 gap-1 rounded-lg border border-border p-1 sm:grid-cols-4">
        {examples.map(item => (
          <button
            key={item.name}
            type="button"
            aria-pressed={item === example}
            onClick={() => select(item)}
            className="rounded-md py-2 text-xs font-medium text-neutral-400 transition-colors hover:text-white aria-pressed:bg-neutral-800 aria-pressed:text-white"
          >
            {item.name}
          </button>
        ))}
      </div>
      <p className="text-xs leading-relaxed text-neutral-400">
        Set <code>TRIAGE_API_KEY</code> to your telemetry key in the server environment.
        If the API runs outside <code>http://localhost:8000</code>, set <code>TRIAGE_URL</code> too.
      </p>
      <CodeBlock files={[
        { filename: '1. Install SDK', contentKey: example.install, code: example.install, language: 'bash' },
        { filename: '2. Server setup', contentKey: example.name, code: example.code, language: example.language },
      ]} />
      <p className="text-xs leading-relaxed text-neutral-400">{example.hint}</p>
    </div>
  )
}
