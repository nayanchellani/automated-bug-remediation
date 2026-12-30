import { createHighlighterCore } from 'shiki/core'
import { createJavaScriptRegexEngine } from 'shiki/engine/javascript'

// Only load grammars used in the dashboard. This module is imported on first use.
const highlighter = createHighlighterCore({
  engine: createJavaScriptRegexEngine(),
  themes: [import('shiki/themes/github-dark.mjs'), import('shiki/themes/github-light.mjs')],
  langs: [
    import('shiki/langs/bash.mjs'), import('shiki/langs/diff.mjs'),
    import('shiki/langs/jsx.mjs'), import('shiki/langs/json.mjs'),
    import('shiki/langs/python.mjs'), import('shiki/langs/tsx.mjs'),
    import('shiki/langs/typescript.mjs'), import('shiki/langs/log.mjs'),
  ],
})

export async function codeToHtml(code: string, options: { lang: string; themes: { dark: string; light: string } }) {
  return (await highlighter).codeToHtml(code, options)
}
