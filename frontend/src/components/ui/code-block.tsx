'use client'

import * as React from 'react'

import type { BundledLanguage } from 'shiki'
import { cn } from '@/lib/utils'
import { ScrollArea, ScrollBar } from '@/components/ui/scroll-area'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { CopyButton } from '@/components/CopyButton'

// ─── Types ───────────────────────────────────────────────────────────────────

export type CodeBlockFile = {
  filename: string
  /** Distinguish examples that share a tab label when switching frameworks. */
  contentKey?: string
  code: string
  language?: BundledLanguage
  panelClassName?: string
  paneStyle?: React.CSSProperties
  highlightLines?: number[]
  highlightClassName?: string
  showLineNumbers?: boolean
  /** Number of the first line. highlightLines uses the same numbering. */
  startLine?: number
}

export type CodeBlockProps = React.ComponentProps<'div'> & {
  code?: string
  language?: BundledLanguage
  filename?: string
  files?: CodeBlockFile[]
  showCopy?: boolean
  panelClassName?: string
  paneStyle?: React.CSSProperties
  highlightLines?: number[]
  highlightClassName?: string
  showLineNumbers?: boolean
}

// Internal Helpers
function splitShikiLines(html: string): string[] {
  const match = html.match(/<code[^>]*>([\s\S]*?)<\/code>/)

  if (!match) return [html]

  // Split on newlines; last element after trailing newline may be empty
  const lines = match[1].split('\n')

  if (lines[lines.length - 1] === '') lines.pop()

  return lines
}

async function highlight(code: string, lang: BundledLanguage = 'tsx'): Promise<string> {
  try {
    // Loaded on first use, because the highlighter is large
    const { codeToHtml } = await import('@/lib/highlight')

    return await codeToHtml(code, {
      lang,
      themes: { light: 'github-light', dark: 'github-dark' }
    })
  } catch {
    // Fallback: wrap in plain-text pre/code so the UI never breaks
    const escaped = code.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

    return `<pre><code>${escaped}</code></pre>`
  }
}

// Single

type CodeBlockPaneProps = {
  code: string
  language?: BundledLanguage
  showCopy?: boolean
  className?: string
  style?: React.CSSProperties
  highlightLines?: number[]
  highlightClassName?: string
  showLineNumbers?: boolean
  startLine?: number
}

function CodeBlockPane({
  code,
  language = 'tsx',
  showCopy = true,
  className,
  style,
  highlightLines,
  highlightClassName = 'bg-amber-400/40',
  showLineNumbers = false,
  startLine = 1
}: CodeBlockPaneProps) {
  const [html, setHtml] = React.useState<string>('')

  React.useEffect(() => {
    let cancelled = false

    highlight(code, language).then(result => {
      if (!cancelled) setHtml(result)
    })

    return () => {
      cancelled = true
    }
  }, [code, language])

  const hasHighlights = highlightLines && highlightLines.length > 0
  const useLineView = hasHighlights || showLineNumbers

  // Pre-compute Shiki's background so we can match the container
  const lines = React.useMemo(() => (html ? splitShikiLines(html) : []), [html])

  return (
    <div data-slot='code-block-pane' className={cn('cn-code-block-pane', className)} style={style}>
      <ScrollArea className='max-h-96 *:data-[slot=scroll-area-viewport]:h-auto! *:data-[slot=scroll-area-viewport]:max-h-96'>
        {showCopy && <CopyButton iconOnly text={code} label='Copy code' className='absolute top-2 right-2 z-10' />}
        {html ? (
          useLineView ? (
            <>
              <pre className='shiki bg-transparent! p-0 font-mono text-sm leading-relaxed'>
                <code className='block w-max min-w-full'>
                  {lines.map((line, i) => {
                    const lineNumber = startLine + i
                    const isHighlighted = highlightLines?.includes(lineNumber) ?? false

                    return (
                      <div
                        key={i}
                        className={cn('flex items-stretch px-4 py-[0.5px]', isHighlighted && highlightClassName)}
                      >
                        {showLineNumbers && (
                          <div className='text-muted-foreground mr-4 min-w-4 shrink-0 text-right font-mono text-xs leading-relaxed select-none'>
                            {lineNumber}
                          </div>
                        )}
                        {/* Line tokens are trusted Shiki HTML output */}
                        <span className='flex-1' dangerouslySetInnerHTML={{ __html: line || '&nbsp;' }} />
                      </div>
                    )
                  })}
                </code>
              </pre>
              <ScrollBar orientation='horizontal' />
            </>
          ) : (
            <>
              <div
                className={cn(
                  'cn-code-block-highlight [&>pre]:p-4 [&>pre]:text-sm [&>pre]:leading-relaxed',
                  '[&>pre]:bg-transparent! [&>pre]:font-mono [&>pre]:whitespace-pre'
                )}
                dangerouslySetInnerHTML={{ __html: html }}
              />
              <ScrollBar orientation='horizontal' />
            </>
          )
        ) : (
          <pre className='p-4 font-mono text-sm leading-relaxed text-neutral-300'>{code}</pre>
        )}
      </ScrollArea>
    </div>
  )
}

function CodeBlock({
  code,
  language = 'tsx',
  filename,
  files,
  showCopy = true,
  className,
  panelClassName,
  paneStyle,
  highlightLines,
  highlightClassName,
  showLineNumbers,
  ...props
}: CodeBlockProps) {
  // Normalise to a files array so the rest of the component is uniform
  const normalizedFiles: CodeBlockFile[] = React.useMemo(() => {
    if (files && files.length > 0) return files

    if (code !== undefined) {
      return [
        {
          filename: filename ? `${filename}.${language}` : `index.${language}`,
          code,
          language,
          panelClassName,
          paneStyle,
          highlightLines,
          highlightClassName,
          showLineNumbers
        }
      ]
    }

    return []
  }, [files, code, language, filename, panelClassName, paneStyle, highlightLines, highlightClassName, showLineNumbers])

  const isMulti = normalizedFiles.length > 1
  const [activeTab, setActiveTab] = React.useState(normalizedFiles[0]?.filename ?? '')

  const activeFile = normalizedFiles.find(f => f.filename === activeTab) ?? normalizedFiles[0]

  if (normalizedFiles.length === 0) return null

  return (
    <div
      data-slot='code-block'
      className={cn('cn-code-block bg-muted/50 border-border overflow-hidden rounded-xl border text-sm', className)}
      {...props}
    >
      {/* Header */}
      <div
        data-slot='code-block-header'
        className='cn-code-block-header border-border flex flex-wrap items-center justify-between gap-x-2 border-b'
      >
        {isMulti ? (
          <Tabs value={activeFile.filename} onValueChange={setActiveTab} className='cn-code-block-tabs flex-1'>
            <TabsList variant='line' className='cn-code-block-tabs-list group-data-horizontal/tabs:h-auto'>
              {normalizedFiles.map(file => (
                <TabsTrigger
                  key={file.filename}
                  value={file.filename}
                  className='cn-code-block-tab h-auto px-3 py-2 text-xs font-medium'
                >
                  {file.filename}
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
        ) : (
          <span
            data-slot='code-block-filename'
            className='cn-code-block-filename text-muted-foreground min-w-0 flex-1 truncate px-3 py-2 text-xs font-medium'
          >
            {normalizedFiles[0].filename}
          </span>
        )}

        {showCopy && activeFile && (
          <CopyButton
            key={activeFile.contentKey ?? activeFile.filename}
            iconOnly
            text={activeFile.code}
            label={`Copy ${activeFile.filename}`}
            className='text-muted-foreground hover:text-foreground mr-1 p-1.5'
          />
        )}
      </div>

      {/* Code pane – no copy button inside since header already has one */}
      {activeFile && (
        <CodeBlockPane
          key={activeFile.contentKey ?? activeFile.filename}
          code={activeFile.code}
          language={activeFile.language}
          showCopy={false}
          className={activeFile.panelClassName}
          style={activeFile.paneStyle}
          highlightLines={activeFile.highlightLines}
          highlightClassName={activeFile.highlightClassName}
          showLineNumbers={activeFile.showLineNumbers}
          startLine={activeFile.startLine}
        />
      )}
    </div>
  )
}

export { CodeBlock, CodeBlockPane }
