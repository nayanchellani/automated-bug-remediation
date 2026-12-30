'use client'

// React Imports
import type { KeyboardEvent } from 'react'
import { useState } from 'react'

// Component Imports
import { Button } from '@/components/ui/button'
import type { FileTreeNode } from '@/components/ui/file-tree'
import { FileTree, FileTreeFile, FileTreeFolder, flattenTree, getAncestorIds } from '@/components/ui/file-tree'

// Util Imports
import { cn } from '@/lib/utils'
import { FileTextIcon, PinIcon, PinOffIcon } from 'lucide-react'

const pages: FileTreeNode[] = [
  {
    id: 'start',
    name: 'Getting started',
    children: [
      { id: 'start/welcome', name: 'Welcome' },
      { id: 'start/first-week', name: 'Your first week' },
      { id: 'start/tools', name: 'Tools & access' }
    ]
  },
  {
    id: 'engineering',
    name: 'Engineering',
    children: [
      { id: 'engineering/code-review', name: 'Code review' },
      {
        id: 'engineering/releases',
        name: 'Releases',
        children: [
          { id: 'engineering/releases/checklist', name: 'Release checklist' },
          { id: 'engineering/releases/hotfix', name: 'Hotfix process' }
        ]
      },
      { id: 'engineering/on-call', name: 'On-call' }
    ]
  },
  {
    id: 'design',
    name: 'Design',
    children: [
      { id: 'design/brand', name: 'Brand basics' },
      { id: 'design/writing', name: 'Writing style' }
    ]
  },
  { id: 'time-off', name: 'Time off' }
]

const namesById = new Map(flattenTree(pages).map(node => [node.id, node.name]))

const getParentName = (id: string) => namesById.get((getAncestorIds(pages, id) ?? []).at(-1) ?? '')

const nestedCard = 'ms-3 my-0.5 rounded-lg bg-muted/60 p-1 dark:bg-muted/40'

const pageRow =
  'hover:bg-background/70 data-[selected=true]:bg-background data-[selected=true]:text-foreground data-[selected=true]:shadow-xs data-[selected=true]:ring-1 data-[selected=true]:ring-border'

const PageIcon = () => (
  <FileTextIcon aria-hidden='true' className='text-muted-foreground size-4 shrink-0' />
)

const FileTreePinnedDocsDemo = () => {
  const [pinned, setPinned] = useState(['engineering/releases/checklist'])
  const [selected, setSelected] = useState<string | null>('start/welcome')
  const [expanded, setExpanded] = useState(['start', 'engineering'])

  const togglePin = (id: string) =>
    setPinned(current => (current.includes(id) ? current.filter(item => item !== id) : [...current, id]))

  const openPage = (id: string) => {
    const ancestors = getAncestorIds(pages, id) ?? []

    setSelected(id)
    setExpanded(current => [...current, ...ancestors.filter(ancestor => !current.includes(ancestor))])
  }

  const pinButton = (id: string, isPinned: boolean) => (
    <Button
      variant='ghost'
      size='icon-xs'
      tabIndex={-1}
      aria-label={`${isPinned ? 'Unpin' : 'Pin'} ${namesById.get(id)}`}
      onClick={event => {
        event.stopPropagation()
        togglePin(id)
      }}
      className={cn(
        'hover:bg-transparent',
        isPinned
          ? 'text-primary'
          : 'text-muted-foreground opacity-0 group-hover/file-tree-row:opacity-100 group-focus-visible/file-tree-row:opacity-100'
      )}
    >
      <PinIcon className={cn('size-3.5', isPinned && 'fill-current')} />
    </Button>
  )

  const pinShortcut = (id: string) => ({
    'aria-keyshortcuts': 'P',
    onKeyDown: (event: KeyboardEvent) => {
      if (event.key?.toLowerCase() === 'p' && event.target === event.currentTarget) togglePin(id)
    }
  })

  const renderNodes = (nodes: FileTreeNode[]) =>
    nodes.map(node =>
      node.children ? (
        <FileTreeFolder key={node.id} id={node.id} name={node.name} contentClassName={nestedCard}>
          {renderNodes(node.children)}
        </FileTreeFolder>
      ) : (
        <FileTreeFile
          key={node.id}
          id={node.id}
          name={node.name}
          icon={<PageIcon />}
          className={pageRow}
          suffix={pinButton(node.id, pinned.includes(node.id))}
          {...pinShortcut(node.id)}
        />
      )
    )

  return (
    <div className='bg-card flex w-full max-w-xs flex-col gap-3 rounded-xl border p-2 shadow-xs'>
      <section className='flex flex-col gap-1'>
        <span className='text-muted-foreground px-2 pt-1 text-xs font-medium'>Pinned</span>
        {pinned.length ? (
          <FileTree aria-label='Pinned pages' selected={selected} onSelectedChange={openPage} indent={0}>
            {pinned.map(id => (
              <FileTreeFile
                key={id}
                id={id}
                name={namesById.get(id)}
                icon={
                  <PinIcon aria-hidden='true' className='text-primary size-4 shrink-0' />
                }
                suffix={
                  <>
                    <span className='text-muted-foreground truncate text-xs group-hover/file-tree-row:hidden group-focus-visible/file-tree-row:hidden'>
                      {getParentName(id)}
                    </span>
                    <Button
                      variant='ghost'
                      size='icon-xs'
                      tabIndex={-1}
                      aria-label={`Unpin ${namesById.get(id)}`}
                      onClick={event => {
                        event.stopPropagation()
                        togglePin(id)
                      }}
                      className='text-muted-foreground hidden group-hover/file-tree-row:flex group-focus-visible/file-tree-row:flex hover:bg-transparent'
                    >
                      <PinOffIcon className='size-3.5' />
                    </Button>
                  </>
                }
                {...pinShortcut(id)}
              />
            ))}
          </FileTree>
        ) : (
          <p className='text-muted-foreground mx-2 rounded-md border border-dashed px-3 py-2 text-center text-xs'>
            Hover a page and pin it for quick access
          </p>
        )}
      </section>
      <section className='flex flex-col gap-1'>
        <span className='text-muted-foreground px-2 text-xs font-medium'>Handbook</span>
        <FileTree
          aria-label='Handbook pages'
          expanded={expanded}
          onExpandedChange={setExpanded}
          selected={selected}
          onSelectedChange={setSelected}
          indent={0}
        >
          {renderNodes(pages)}
        </FileTree>
      </section>
    </div>
  )
}

export default FileTreePinnedDocsDemo
