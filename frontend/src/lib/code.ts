import type { BundledLanguage } from 'shiki'

const LANGUAGES: Record<string, BundledLanguage> = {
  js: 'jsx', jsx: 'jsx', mjs: 'jsx', cjs: 'jsx', ts: 'typescript', tsx: 'tsx', json: 'json', py: 'python',
}

export function languageOf(file: string | null | undefined): BundledLanguage {
  return LANGUAGES[file?.split('.').pop()?.toLowerCase() ?? ''] ?? 'log'
}

/** The API sends each line as "> 31 | code", where ">" marks the error. Split that from the code. */
export function parseCodeSlice(slice: string): { code: string; startLine: number; errorLine?: number } {
  const rows = slice.split('\n').map((row) => /^([> ]) +(\d+) \| (.*)$/.exec(row.replace(/\r$/, '')))
  if (!rows[0] || rows.includes(null)) return { code: slice, startLine: 1 }
  const error = rows.find((row) => row![1] === '>')
  return {
    code: rows.map((row) => row![3]).join('\n'),
    startLine: Number(rows[0][2]),
    errorLine: error ? Number(error[2]) : undefined,
  }
}
