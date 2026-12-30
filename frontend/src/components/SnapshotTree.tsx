import { useMemo } from 'react'
import { FileTree, FileTreeFile, FileTreeFolder } from '@/components/ui/file-tree'
import type { SnapshotFile } from '../lib/api'
import { formatBytes } from '../lib/format'
import { buildSnapshotTree, type SnapshotNode } from '../lib/snapshot-tree'

// Opening every folder of a large snapshot renders thousands of rows at once
const EXPAND_ALL_LIMIT = 500

const renderNodes = (nodes: SnapshotNode[]) => nodes.map((node) => node.children ? (
  <FileTreeFolder key={node.id} id={node.id} name={node.name}>{renderNodes(node.children)}</FileTreeFolder>
) : (
  <FileTreeFile
    key={node.id}
    id={node.id}
    name={node.name}
    suffix={<span className="text-xs text-muted-foreground">{formatBytes(node.size)}</span>}
  />
))

/** Give it a key for each snapshot, so open folders reset with the files. */
export function SnapshotTree({ files }: { files: SnapshotFile[] }) {
  const { nodes, folders } = useMemo(() => buildSnapshotTree(files), [files])
  return (
    <FileTree aria-label="Snapshot files" defaultExpanded={files.length <= EXPAND_ALL_LIMIT ? folders : []}>
      {renderNodes(nodes)}
    </FileTree>
  )
}
