import type { FileTreeNode } from '@/components/ui/file-tree'
import type { SnapshotFile } from './api'

export type SnapshotNode = FileTreeNode & { size?: number; children?: SnapshotNode[] }

/** Turn flat snapshot paths into a tree, folders first. Also returns every folder ID. */
export function buildSnapshotTree(files: SnapshotFile[]): { nodes: SnapshotNode[]; folders: string[] } {
  const nodes: SnapshotNode[] = []
  const folders = new Map<string, SnapshotNode[]>([['', nodes]])

  const childrenOf = (path: string): SnapshotNode[] => {
    const known = folders.get(path)
    if (known) return known
    const children: SnapshotNode[] = []
    folders.set(path, children)
    const slash = path.lastIndexOf('/')
    childrenOf(slash < 0 ? '' : path.slice(0, slash)).push({ id: path, name: path.slice(slash + 1), children })
    return children
  }

  for (const file of files) {
    const slash = file.path.lastIndexOf('/')
    childrenOf(slash < 0 ? '' : file.path.slice(0, slash))
      .push({ id: file.path, name: file.path.slice(slash + 1), size: file.size })
  }
  for (const children of folders.values()) {
    children.sort((a, b) => Number(!a.children) - Number(!b.children) || a.name.localeCompare(b.name))
  }
  folders.delete('')
  return { nodes, folders: [...folders.keys()] }
}
