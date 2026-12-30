import { useEffect, useState } from 'react'
import { isAxiosError } from 'axios'
import { Checkbox } from '@/components/ui/motion-checkbox'
import { projectApi, type AiSettings, type ModelSelection, type Project } from '../lib/api'

const providerNames: Record<string, string> = { openai: 'OpenAI', gemini: 'Gemini' }

function ModelPicker({ title, choices, value, change }: {
  title: string
  choices: Record<string, string[]>
  value: string
  change: (model: string) => void
}) {
  return (
    <label className="grid gap-2 min-w-0">
      {title}
      <select className="input-field font-mono" value={value} onChange={e => change(e.target.value)}>
        {!Object.values(choices).flat().includes(value) && <option disabled value={value}>{value} (unavailable)</option>}
        {Object.entries(choices).map(([provider, models]) => (
          <optgroup key={provider} label={providerNames[provider] ?? provider}>
            {models.map(model => <option value={model} key={model}>{model}</option>)}
          </optgroup>
        ))}
      </select>
    </label>
  )
}

export function AiPanel({ project, saveModels }: {
  project: Project
  saveModels: (id: number, models: ModelSelection, reindex: boolean) => Promise<AiSettings>
}) {
  const [settings, setSettings] = useState<AiSettings>()
  const [draft, setDraft] = useState<ModelSelection>()
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const id = project.id

  useEffect(() => {
    const controller = new AbortController()
    projectApi.getAi(id, controller.signal).then(({ data }) => {
      if (controller.signal.aborted) return
      setSettings(data)
      setDraft({ auto_index: data.auto_index, chat_model: data.chat_model, embedding_model: data.embedding_model })
    }).catch(() => {
      if (!controller.signal.aborted) setError('Could not load AI settings.')
    })
    return () => controller.abort()
  }, [id, reload])

  async function run(operation: () => Promise<void>, success: string) {
    setBusy(true)
    setMessage('')
    setError('')
    try {
      await operation()
      setMessage(success)
    } catch (err) {
      const detail = isAxiosError(err) ? err.response?.data?.detail : null
      setError(typeof detail === 'string' ? detail : 'Request failed. Refresh to check the saved settings.')
    } finally {
      setBusy(false)
    }
  }

  if (!settings || !draft) return error
    ? <p role="alert">{error} <button className="btn-outline" onClick={() => { setError(''); setReload(reload + 1) }}>Retry</button></p>
    : <p role="status">Loading AI settings…</p>

  const reindex = settings.embedding_model !== draft.embedding_model || settings.auto_index !== draft.auto_index
  const changed = reindex || settings.chat_model !== draft.chat_model
  async function refreshKeys() {
    const { data } = await projectApi.getAi(id)
    setSettings(data)
  }

  return (
    <section className="space-y-5 text-sm">
      <h2 className="font-semibold text-base">AI settings · {project.name}</h2>
      <p className="max-w-3xl text-neutral-300 leading-relaxed">
        Repairs send code, error details and relevant documentation to your chat provider.
        Indexing and search send project documentation and queries to your embedding provider.
        Providers may charge for usage, including key tests and reindexing.
      </p>
      <fieldset className="space-y-5 disabled:opacity-60" disabled={busy}>
        <div className="grid sm:grid-cols-2 gap-4">
          <ModelPicker title="Chat model for repairs" choices={settings.chat_models} value={draft.chat_model}
            change={chat_model => setDraft({ ...draft, chat_model })} />
          <ModelPicker title="Embedding model for search" choices={settings.embedding_models} value={draft.embedding_model}
            change={embedding_model => setDraft({ ...draft, embedding_model })} />
        </div>
        <label className="flex gap-3 rounded-lg border border-border p-4">
          <Checkbox className="mt-1" checked={draft.auto_index}
            onCheckedChange={checked => setDraft({ ...draft, auto_index: checked === true })} />
          <span>
            <strong className="block mb-1">Automatically index snapshot documentation</strong>
            <span className="text-neutral-300">
              Allow Triage to send supported documents, manifests and search queries to the selected
              embedding provider for retained snapshots and future uploads. Charges may apply.
              Turning this off stops new indexing and retrieval. Existing vectors stay until their snapshots expire.
            </span>
          </span>
        </label>
        {reindex && draft.auto_index && <p className="text-amber-300">Saving queues retained snapshots for indexing.</p>}
        <button className="btn-primary disabled:opacity-50" disabled={!changed} onClick={() => run(async () => {
          setSettings(await saveModels(id, draft, reindex))
        }, 'Settings saved.')}>Save settings</button>
        <h3 className="font-semibold pt-3">Provider keys for this project</h3>
        {!settings.encryption_ready && <p className="text-amber-300">An administrator must configure key encryption before you can save keys.</p>}
        {Object.entries(settings.keys).map(([provider, key]) => {
          const name = providerNames[provider] ?? provider
          return (
            <form key={provider} className="flex flex-wrap gap-3 items-center border-t border-neutral-800 pt-4"
              onSubmit={e => {
                e.preventDefault()
                const input = e.currentTarget.querySelector('input')!
                const value = input.value.trim()
                input.value = ''
                if (!value) return
                void run(async () => {
                  await projectApi.saveKey(id, provider, value)
                  await refreshKeys()
                }, name + ' key saved.')
              }}>
              <div className="w-36">
                {name}
                <div className="text-xs text-neutral-400">{key.saved ? (key.available ? 'Project key saved' : 'Saved key unavailable') : key.available ? 'Server key available' : 'No key available'}</div>
              </div>
              <input type="password" autoComplete="off" required maxLength={4096} disabled={!settings.encryption_ready}
                className="input-field flex-1 min-w-40" aria-label={name + ' API key'} placeholder="Enter API key" />
              <button className="btn-outline disabled:opacity-50" disabled={!settings.encryption_ready}>{key.saved ? 'Replace key' : 'Save key'}</button>
              {(key.available || key.saved) && <>
                <button type="button" className="btn-outline" onClick={() => run(async () => {
                  await projectApi.testKey(id, provider)
                }, name + ' key test passed.')}>{key.saved ? 'Test saved key' : 'Test server key'}</button>
                {key.saved && <button type="button" className="btn-outline text-rose-300" onClick={() => {
                  if (window.confirm('Delete the ' + name + ' key for ' + project.name + '?')) {
                    void run(async () => {
                      await projectApi.deleteKey(id, provider)
                      await refreshKeys()
                    }, name + ' key deleted.')
                  }
                }}>Delete key</button>}
              </>}
            </form>
          )
        })}
      </fieldset>
      <p role="status" className={error ? 'text-rose-300' : 'text-emerald-300'}>{busy ? 'Working…' : error || message}</p>
    </section>
  )
}
