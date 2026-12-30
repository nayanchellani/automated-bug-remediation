let copying = false

/**
 * Copy text and report whether it worked. Returns null, without copying, while another copy is
 * running. All buttons share one clipboard, so a slow copy could otherwise finish last and replace
 * newer text, or report the wrong result.
 */
export function copyText(text: string, button: HTMLElement): Promise<boolean> | null {
  if (copying) return null
  copying = true
  return writeText(text, button).finally(() => { copying = false })
}

/**
 * navigator.clipboard is missing on plain http (except localhost) and can be denied by the browser,
 * so fall back to execCommand. The temporary field goes next to the button: an open modal dialog
 * makes the rest of the page inert, and an inert field cannot be selected.
 */
async function writeText(text: string, button: HTMLElement): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    const field = document.createElement('textarea')
    field.value = text
    field.style.position = 'fixed'
    field.style.opacity = '0'
    button.after(field)
    try {
      field.focus({ preventScroll: true })
      field.select()
      return document.activeElement === field && document.execCommand('copy')
    } catch {
      return false
    } finally {
      field.remove()
      button.focus({ preventScroll: true })
    }
  }
}
