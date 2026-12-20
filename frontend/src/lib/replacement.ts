// Only offer line replacement when a single unified diff hunk describes both ranges.
export function replacement(diff: string) {
  const lines = diff.split(/\r?\n/)
  const index = lines.findIndex(line => line.startsWith('@@'))
  const match = lines[index]?.match(/^@@ -(\d+)(?:,(\d+))? \+\d+(?:,(\d+))? @@/)
  if (!match) return null
  const startLine = Number(match[1])
  const removed = Number(match[2] ?? 1)
  if (!startLine || !removed) return null
  let original = 0
  const replacementLines: string[] = []
  for (const line of lines.slice(index + 1)) {
    if (!line || line === '\\ No newline at end of file') continue
    if (!/^[ +-]/.test(line)) return null
    if (!line.startsWith('+')) original++
    if (!line.startsWith('-')) replacementLines.push(line.slice(1))
  }
  if (original !== removed || replacementLines.length !== Number(match[3] ?? 1)) return null
  const cleanCode = replacementLines.join('\n')
  if (!cleanCode) return null
  return { startLine, endLine: startLine + removed - 1, cleanCode }
}
