import type React from 'react'
import { useEffect, useState } from 'react'
import { Check, Copy } from 'lucide-react'
import { copyText } from '../lib/clipboard'

type Props = {
  id?: string
  text: string
  label: string
  className: string
  iconOnly?: boolean
}

// Module level, so React runs it once on mount and later renders do not take focus again
function focusAndSelect(field: HTMLTextAreaElement | null) {
  field?.focus()
  field?.select()
}

/** Place it in a wrapping flex row: after a failed copy, a full-width field with the text follows the button. */
export function CopyButton({ id, text, label, className, iconOnly }: Props) {
  const [result, setResult] = useState<'copied' | 'failed' | null>(null)

  useEffect(() => {
    if (result !== 'copied') return
    const timer = setTimeout(() => setResult(null), 2000)
    return () => clearTimeout(timer)
  }, [result])

  const handleCopy = async (event: React.MouseEvent<HTMLButtonElement>) => {
    const copy = copyText(text, event.currentTarget)
    if (!copy) return
    setResult(null)
    setResult(await copy ? 'copied' : 'failed')
  }

  const Icon = result === 'copied' ? Check : Copy
  return (
    <>
      <button id={id} type="button" onClick={handleCopy} className={`${className} flex items-center gap-1.5 shrink-0`}>
        <Icon className="w-3.5 h-3.5" />
        <span aria-live="polite" className={iconOnly ? 'sr-only' : undefined}>{result === 'copied' ? 'Copied!' : label}</span>
      </button>
      {result === 'failed' && (
        <div className={`basis-full min-w-0 space-y-2 ${iconOnly ? 'p-3' : ''}`}>
          <p role="alert" className="text-xs text-red-300">
            Your browser blocked copying. The text is selected below: press Ctrl+C, or Cmd+C on a Mac.
          </p>
          <textarea
            ref={focusAndSelect}
            readOnly
            rows={3}
            value={text}
            aria-label="Text to copy"
            className="input-field font-mono text-xs"
          />
        </div>
      )}
    </>
  )
}
