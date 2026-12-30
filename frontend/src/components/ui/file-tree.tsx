'use client'

// React Imports
import type { ComponentProps, CSSProperties, FocusEvent, KeyboardEvent, ReactNode } from 'react'
import { createContext, useContext, useEffect, useRef, useState } from 'react'

// Component Imports
// Util Imports
import { cn } from '@/lib/utils'
import { ChevronRightIcon, FolderOpenIcon, FolderIcon, FileIcon } from 'lucide-react'

type FileTreeNode = {
  id: string
  name: string
  children?: FileTreeNode[]
}

type FileTreeContextValue = {
  expanded: string[]
  selected: string | null
  sticky: boolean
  toggle: (id: string, open?: boolean) => void
  select: (id: string) => void
  rove: (item: HTMLElement) => void
}

const FileTreeContext = createContext<FileTreeContextValue | null>(null)
const FileTreeDepthContext = createContext(0)

const useFileTree = () => {
  const context = useContext(FileTreeContext)

  if (!context) {
    throw new Error('useFileTree must be used within a FileTree')
  }

  return context
}

function useControllable<T>(value: T | undefined, defaultValue: T, onChange?: (value: T) => void) {
  const [internal, setInternal] = useState(defaultValue)
  const isControlled = value !== undefined

  const setValue = (next: T) => {
    if (!isControlled) setInternal(next)
    onChange?.(next)
  }

  return [isControlled ? value : internal, setValue] as const
}

const getVisibleItems = (root: HTMLElement) =>
  Array.from(root.querySelectorAll<HTMLElement>('[role="treeitem"]')).filter(
    item => !item.closest('[role="group"][data-state="closed"]')
  )

type FileTreeProps = Omit<ComponentProps<'div'>, 'onKeyDown'> & {
  expanded?: string[]
  defaultExpanded?: string[]
  onExpandedChange?: (expanded: string[]) => void
  selected?: string | null
  defaultSelected?: string | null
  onSelectedChange?: (id: string) => void
  indent?: number
  stickyFolders?: boolean
}

function FileTree({
  expanded: expandedProp,
  defaultExpanded = [],
  onExpandedChange,
  selected: selectedProp,
  defaultSelected = null,
  onSelectedChange,
  indent = 16,
  stickyFolders = false,
  ref,
  className,
  style,
  children,
  ...props
}: FileTreeProps) {
  const rootRef = useRef<HTMLDivElement>(null)
  const [expanded, setExpanded] = useControllable(expandedProp, defaultExpanded, onExpandedChange)
  const [selected, setSelected] = useControllable<string | null>(selectedProp, defaultSelected)

  const toggle = (id: string, open?: boolean) => {
    const isOpen = expanded.includes(id)
    const nextOpen = open ?? !isOpen

    if (nextOpen === isOpen) return

    setExpanded(nextOpen ? [...expanded, id] : expanded.filter(item => item !== id))
  }

  const select = (id: string) => {
    setSelected(id)
    onSelectedChange?.(id)
  }

  // Roving tabindex is applied to the DOM directly so moving focus never re-renders the rows
  const rove = (item: HTMLElement) => {
    const root = rootRef.current

    if (!root) return

    root.querySelectorAll<HTMLElement>('[role="treeitem"][tabindex="0"]').forEach(other => {
      if (other !== item) other.tabIndex = -1
    })
    item.tabIndex = 0
    root.tabIndex = -1
  }

  const focusItem = (item: HTMLElement | undefined) => item?.focus()

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const root = rootRef.current
    const current = (event.target as HTMLElement).closest<HTMLElement>('[role="treeitem"]')

    if (!root || !current || event.target !== current) return

    const items = getVisibleItems(root)
    const index = items.indexOf(current)
    const id = current.dataset.id ?? ''
    const isFolder = current.hasAttribute('aria-expanded')
    const isOpen = current.getAttribute('aria-expanded') === 'true'

    switch (event.key) {
      case 'ArrowDown':
        focusItem(items[index + 1])
        break
      case 'ArrowUp':
        focusItem(items[index - 1])
        break
      case 'Home':
        focusItem(items[0])
        break
      case 'End':
        focusItem(items[items.length - 1])
        break
      case 'ArrowRight':
        if (isFolder && !isOpen) toggle(id, true)
        else if (isFolder) focusItem(items[index + 1])
        break
      case 'ArrowLeft':
        if (isFolder && isOpen) toggle(id, false)
        else
          focusItem(
            current.parentElement
              ?.closest('[role="group"]')
              ?.parentElement?.querySelector<HTMLElement>(':scope > [role="treeitem"]') ?? undefined
          )
        break
      case 'Enter':
      case ' ':
        current.click()
        break
      default:
        return
    }

    event.preventDefault()
  }

  // Keeps the tree reachable with Tab when the focused row is deleted or hidden inside a collapsed folder
  useEffect(() => {
    const root = rootRef.current

    if (!root) return

    const active = root.querySelector<HTMLElement>('[role="treeitem"][tabindex="0"]')

    if (active && !active.closest('[role="group"][data-state="closed"]')) return

    if (active) active.tabIndex = -1
    root.tabIndex = 0
  })

  const handleFocus = (event: FocusEvent<HTMLDivElement>) => {
    if (event.target !== rootRef.current || !rootRef.current) return

    const items = getVisibleItems(rootRef.current)

    focusItem(items.find(item => item.dataset.id === selected) ?? items[0])
  }

  return (
    <FileTreeContext.Provider value={{ expanded, selected, sticky: stickyFolders, toggle, select, rove }}>
      <div
        ref={node => {
          rootRef.current = node

          if (typeof ref === 'function') ref(node)
          else if (ref) ref.current = node
        }}
        role='tree'
        data-slot='file-tree'
        tabIndex={0}
        onKeyDown={handleKeyDown}
        onFocus={handleFocus}
        style={{ '--file-tree-indent': `${indent}px`, ...style } as CSSProperties}
        className={cn('flex flex-col text-sm outline-none', className)}
        {...props}
      >
        {children}
      </div>
    </FileTreeContext.Provider>
  )
}

type FileTreeRowProps = Omit<ComponentProps<'div'>, 'id'> & {
  id: string
  name: ReactNode
  icon?: ReactNode
  suffix?: ReactNode
}

const rowClassName =
  'group/file-tree-row text-foreground hover:bg-accent/60 focus-visible:ring-ring/50 data-[selected=true]:bg-accent data-[selected=true]:text-accent-foreground relative flex h-8 cursor-pointer items-center gap-1.5 rounded-md pe-2 ps-[calc(var(--depth)*var(--file-tree-indent)+0.5rem)] outline-none select-none focus-visible:ring-[3px]'

function FileTreeFolder({
  id,
  name,
  icon,
  suffix,
  contentClassName,
  className,
  children,
  onClick,
  ...props
}: FileTreeRowProps & { contentClassName?: string }) {
  const { expanded, selected, sticky, toggle, select, rove } = useFileTree()
  const depth = useContext(FileTreeDepthContext)
  const isOpen = expanded.includes(id)
  const [hasOpened, setHasOpened] = useState(isOpen)

  if (isOpen && !hasOpened) setHasOpened(true)

  return (
    <div data-slot='file-tree-folder' className='flex flex-col'>
      <div
        role='treeitem'
        data-id={id}
        aria-level={depth + 1}
        aria-expanded={isOpen}
        aria-selected={selected === id}
        data-selected={selected === id}
        tabIndex={-1}
        onFocus={event => rove(event.currentTarget)}
        onClick={event => {
          toggle(id)
          select(id)
          onClick?.(event)
        }}
        style={{ '--depth': depth } as CSSProperties}
        className={cn(
          rowClassName,
          sticky &&
            'bg-background hover:bg-accent sticky top-[calc(var(--depth)*2rem)] z-[calc(20-var(--depth))] rounded-none',
          className
        )}
        {...props}
      >
        <ChevronRightIcon aria-hidden='true' className={cn(
                          'text-muted-foreground size-4 shrink-0 transition-transform duration-200',
                          isOpen && 'rotate-90'
                        )} />
        {icon ??
          (isOpen ? (
            <FolderOpenIcon aria-hidden='true' className='text-muted-foreground size-4 shrink-0' />
          ) : (
            <FolderIcon aria-hidden='true' className='text-muted-foreground size-4 shrink-0' />
          ))}
        <span title={id} className='min-w-0 flex-1 truncate'>{name}</span>
        {suffix}
      </div>
      <div
        role='group'
        data-state={isOpen ? 'open' : 'closed'}
        className={cn(
          sticky
            ? 'data-[state=closed]:hidden'
            : 'grid grid-rows-[0fr] transition-[grid-template-rows] duration-200 ease-out data-[state=open]:grid-rows-[1fr]'
        )}
      >
        <div className={cn(!sticky && 'min-h-0 overflow-hidden')}>
          <div className={cn('flex flex-col', contentClassName)}>
            {hasOpened && <FileTreeDepthContext.Provider value={depth + 1}>{children}</FileTreeDepthContext.Provider>}
          </div>
        </div>
      </div>
    </div>
  )
}

function FileTreeFile({ id, name, icon, suffix, className, onClick, ...props }: FileTreeRowProps) {
  const { selected, sticky, select, rove } = useFileTree()
  const depth = useContext(FileTreeDepthContext)

  return (
    <div
      role='treeitem'
      data-slot='file-tree-file'
      data-id={id}
      aria-level={depth + 1}
      aria-selected={selected === id}
      data-selected={selected === id}
      tabIndex={-1}
      onFocus={event => rove(event.currentTarget)}
      onClick={event => {
        select(id)
        onClick?.(event)
      }}
      style={{ '--depth': depth } as CSSProperties}
      className={cn(rowClassName, sticky && 'rounded-none', className)}
      {...props}
    >
      <span aria-hidden='true' className='size-4 shrink-0' />
      {icon ?? (
        <FileIcon aria-hidden='true' className='text-muted-foreground size-4 shrink-0' />
      )}
      <span title={id} className='min-w-0 flex-1 truncate'>{name}</span>
      {suffix}
    </div>
  )
}

const getAncestorIds = (nodes: FileTreeNode[], id: string, path: string[] = []): string[] | null => {
  for (const node of nodes) {
    if (node.id === id) return path

    if (node.children) {
      const found = getAncestorIds(node.children, id, [...path, node.id])

      if (found) return found
    }
  }

  return null
}

const flattenTree = (nodes: FileTreeNode[]): FileTreeNode[] =>
  nodes.flatMap(node => [node, ...(node.children ? flattenTree(node.children) : [])])

const getFileExtension = (name: string) => {
  const index = name.lastIndexOf('.')

  return index > 0 ? name.slice(index + 1).toLowerCase() : ''
}

export { FileTree, FileTreeFolder, FileTreeFile, useFileTree, getAncestorIds, flattenTree, getFileExtension }
export type { FileTreeNode, FileTreeProps }
