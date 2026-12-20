import { replacement } from '../lib/replacement'
import { AiPanel } from './AiPanel'
import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react'
import { useAuth } from '../context/useAuth'
import {
  projectApi,
  authApi,
  setApiToken,
  type Project,
  type ModelSelection,
  type ApiKeyItem,
  type ApiKeyCreatedResponse,
  type Incident,
  type Snapshot,
  type SnapshotOption,
  type Dependency,
  type SnapshotFile,
  type VulnAuditOut,
  type VulnerabilityOut,
  type ScanOut,
  type FindingOut,
  type OrchestratedScanOut,
  type IncidentContextOut,
  type RagStatusOut,
  type RagSearchHitOut,
  type FixAttemptOut,
} from '../lib/api'
import {
  Settings2,
  Key,
  Copy,
  Check,
  Trash2,
  AlertTriangle,
  Plus,
  Terminal,
  Shield,
  RefreshCw,
  FolderPlus,
  Bug,
  Activity,
  Layers,
  Package,
  Folder,
  File as FileIcon,
  ChevronRight,
  ChevronDown,
  ShieldAlert,
  Code2,
  Play,
  CheckCircle2,
  XCircle,
  X,
  BookOpen,
  Search,
} from 'lucide-react'

// Tree node structure for collapsible directory view
interface TreeNode {
  name: string
  path: string
  isDir: boolean
  size?: number
  children?: { [key: string]: TreeNode }
}

function buildTree(files: SnapshotFile[]): TreeNode {
  const root: TreeNode = { name: 'root', path: '', isDir: true, children: {} }

  for (const file of files) {
    const parts = file.path.split('/')
    let curr = root

    for (let i = 0; i < parts.length; i++) {
      const part = parts[i]
      const isLast = i === parts.length - 1
      const subPath = parts.slice(0, i + 1).join('/')

      if (!curr.children) curr.children = {}

      if (isLast) {
        curr.children[part] = {
          name: part,
          path: subPath,
          isDir: false,
          size: file.size,
        }
      } else {
        if (!curr.children[part]) {
          curr.children[part] = {
            name: part,
            path: subPath,
            isDir: true,
            children: {},
          }
        }
        curr = curr.children[part]
      }
    }
  }

  return root
}

function formatBytes(bytes?: number): string {
  if (!bytes && bytes !== 0) return ''
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function FileTreeNode({ node }: { node: TreeNode }) {
  const [isOpen, setIsOpen] = useState(true)

  if (!node.isDir) {
    return (
      <div className="flex items-center justify-between py-1 px-2 hover:bg-neutral-900/60 rounded text-xs font-mono text-neutral-300">
        <div className="flex items-center gap-2">
          <FileIcon className="w-3.5 h-3.5 text-neutral-500" />
          <span>{node.name}</span>
        </div>
        <span className="text-neutral-500 text-[11px]">{formatBytes(node.size)}</span>
      </div>
    )
  }

  const childKeys = Object.keys(node.children || {}).sort((a, b) => {
    const aIsDir = node.children![a].isDir
    const bIsDir = node.children![b].isDir
    if (aIsDir && !bIsDir) return -1
    if (!aIsDir && bIsDir) return 1
    return a.localeCompare(b)
  })

  return (
    <div className="text-xs font-mono">
      <div
        onClick={() => setIsOpen(!isOpen)}
        className="flex items-center gap-1.5 py-1 px-1.5 hover:bg-neutral-900/60 rounded cursor-pointer select-none text-neutral-200"
      >
        {isOpen ? (
          <ChevronDown className="w-3.5 h-3.5 text-neutral-500" />
        ) : (
          <ChevronRight className="w-3.5 h-3.5 text-neutral-500" />
        )}
        <Folder className="w-3.5 h-3.5 text-amber-500/80 fill-amber-500/20" />
        <span className="font-medium text-neutral-200">{node.name}</span>
      </div>
      {isOpen && (
        <div className="pl-4 border-l border-[#222222] ml-2 mt-0.5 space-y-0.5">
          {childKeys.map((key) => (
            <FileTreeNode key={key} node={node.children![key]} />
          ))}
        </div>
      )}
    </div>
  )
}

function TabButton({
  active,
  onClick,
  icon,
  label,
  badge,
}: {
  active: boolean
  onClick: () => void
  icon: React.ReactNode
  label: string
  badge?: string
}) {
  return (
    <button
      onClick={onClick}
      className={`pb-3 text-xs font-medium flex items-center gap-2 border-b-2 transition-colors cursor-pointer whitespace-nowrap shrink-0 ${
        active
          ? 'border-white text-white'
          : 'border-transparent text-neutral-400 hover:text-neutral-200'
      }`}
    >
      {icon}
      {label}
      {badge && (
        <span className="px-1.5 py-0.5 rounded-full bg-neutral-900 border border-[#333] text-[10px] text-neutral-300">
          {badge}
        </span>
      )}
    </button>
  )
}

const INCIDENT_PAGE_SIZE = 20
// Backend caps `limit` at 100 and we request one extra row to detect "has more"
const INCIDENT_MAX_LIMIT = 99
const INCIDENT_POLL_MS = 4000

// navigator.clipboard only exists on secure origins (https / localhost); fall back to execCommand
function copyText(text: string) {
  if (navigator.clipboard?.writeText) {
    navigator.clipboard.writeText(text).catch(() => {})
    return
  }
  const ta = document.createElement('textarea')
  ta.value = text
  ta.style.position = 'fixed'
  ta.style.opacity = '0'
  document.body.appendChild(ta)
  ta.select()
  try { document.execCommand('copy') } catch { /* nothing else to try */ }
  document.body.removeChild(ta)
}

function RepairStatus({ status }: { status: FixAttemptOut['status'] }) {
  const passed = status === 'static_passed'
  const label = passed ? 'Static checks passed' : status === 'verified' ? 'unverified' : status
  const color = passed ? 'text-emerald-300' : status === 'failed' ? 'text-rose-300' : 'text-amber-300'
  return <span className={color}>{label} · No runtime verification</span>
}

export default function DashboardPage() {
  const { logout, accessToken, setAccessToken } = useAuth()
  const [projects, setProjects] = useState<Project[]>([])
  const [selectedProject, setSelectedProject] = useState<Project | null>(null)
  const [activeTab, setActiveTab] = useState<'incidents' | 'structure' | 'libraries' | 'security' | 'findings' | 'apikeys' | 'ai'>('incidents')

  // Incidents state
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [loadingIncidents, setLoadingIncidents] = useState(true)
  const [incidentLimit, setIncidentLimit] = useState(INCIDENT_PAGE_SIZE)
  const [hasMoreIncidents, setHasMoreIncidents] = useState(false)
  const [incidentsError, setIncidentsError] = useState<string | null>(null)

  // Snapshot / Structure state
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [loadingSnapshot, setLoadingSnapshot] = useState(false)

  // Libraries / Dependencies state
  const [dependencies, setDependencies] = useState<Dependency[]>([])
  const [loadingDependencies, setLoadingDependencies] = useState(false)

  // Vuln Audit state
  const [vulnAudit, setVulnAudit] = useState<VulnAuditOut | null>(null)
  const [loadingVulnAudit, setLoadingVulnAudit] = useState(false)
  const [runningAudit, setRunningAudit] = useState(false)
  const [vulnAuditError, setVulnAuditError] = useState<string | null>(null)

  // Static Analysis Findings state
  const [latestScan, setLatestScan] = useState<ScanOut | null>(null)
  const [findings, setFindings] = useState<FindingOut[]>([])
  const [loadingScan, setLoadingScan] = useState(false)
  const [runningScan, setRunningScan] = useState(false)
  const [scanError, setScanError] = useState<string | null>(null)
  const [findingSeverityFilter, setFindingSeverityFilter] = useState<string>('all')
  const [findingTypeFilter, setFindingTypeFilter] = useState<string>('all')

  // Orchestration state
  const [latestOrchestration, setLatestOrchestration] = useState<OrchestratedScanOut | null>(null)
  const [runningOrchestration, setRunningOrchestration] = useState(false)
  const [orchestrationError, setOrchestrationError] = useState<string | null>(null)
  const [orchStages, setOrchStages] = useState<Record<string, { status: 'pending' | 'running' | 'completed' | 'partial' | 'failed'; message?: string }>>({})

  // Incident Context Modal state
  const [snapshotOptions, setSnapshotOptions] = useState<SnapshotOption[] | null>(null)
  const contextController = useRef<AbortController | null>(null)
  const [selectedIncidentContext, setSelectedIncidentContext] = useState<IncidentContextOut | null>(null)
  const [loadingIncidentContext, setLoadingIncidentContext] = useState(false)
  const [incidentContextError, setIncidentContextError] = useState<string | null>(null)
  const [showContextModal, setShowContextModal] = useState(false)

  // RAG Docs state
  const [ragStatus, setRagStatus] = useState<RagStatusOut | null>(null)
  const [indexingDocs, setIndexingDocs] = useState(false)
  const [ragError, setRagError] = useState<string | null>(null)
  const [ragQuery, setRagQuery] = useState('')
  const [ragResults, setRagResults] = useState<RagSearchHitOut[]>([])
  const [searchingDocs, setSearchingDocs] = useState(false)

  // AI Repair state
  const [repairAttempt, setRepairAttempt] = useState<FixAttemptOut | null>(null)
  const [runningRepair, setRunningRepair] = useState(false)
  const [repairError, setRepairError] = useState<string | null>(null)
  const [copiedDiff, setCopiedDiff] = useState(false)
  const [copiedCleanCode, setCopiedCleanCode] = useState(false)

  // Static Finding AI Repair state (keyed by finding.id)
  const [findingRepairs, setFindingRepairs] = useState<Record<string, FixAttemptOut>>({})
  const [runningFindingRepairId, setRunningFindingRepairId] = useState<string | null>(null)
  const [findingRepairErrors, setFindingRepairErrors] = useState<Record<string, string>>({})
  const [copiedFindingCleanId, setCopiedFindingCleanId] = useState<string | null>(null)

  // API Keys state
  const [keyScope, setKeyScope] = useState<ApiKeyItem["scope"]>("telemetry")
  const [apiKeys, setApiKeys] = useState<ApiKeyItem[]>([])
  const [loadingKeys, setLoadingKeys] = useState(true)
  const [creatingKey, setCreatingKey] = useState(false)
  const [revokingId, setRevokingId] = useState<number | null>(null)
  const [createdKeyData, setCreatedKeyData] = useState<ApiKeyCreatedResponse | null>(null)
  const [copied, setCopied] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  // Project creation state
  const [showNewProjectModal, setShowNewProjectModal] = useState(false)
  const [newProjectName, setNewProjectName] = useState('')
  const [creatingProject, setCreatingProject] = useState(false)

  const loadProjects = useCallback(async () => {
    try {
      const res = await projectApi.list()
      setProjects(res.data)
      if (res.data.length > 0) {
        setSelectedProject((prev) => {
          if (prev && res.data.some((p) => p.id === prev.id)) {
            return prev
          }
          return res.data[0]
        })
      } else {
        setSelectedProject(null)
      }
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to load projects')
    }
  }, [])

  // Every loader takes an AbortSignal: when the project changes (or the page unmounts) the
  // in-flight requests are cancelled and their results are ignored, so a slow response for
  // the previous project can never overwrite the current project's data.
  const loadApiKeys = useCallback(async (projectId: number, signal?: AbortSignal) => {
    try {
      const res = await projectApi.listApiKeys(projectId, signal)
      if (signal?.aborted) return
      setApiKeys(res.data)
    } catch (err: any) {
      if (signal?.aborted) return
      setErrorMsg(err.response?.data?.detail || 'Failed to load API keys')
    } finally {
      if (!signal?.aborted) setLoadingKeys(false)
    }
  }, [])

  const loadIncidents = useCallback(
    async (projectId: number, limit: number, signal?: AbortSignal, isInitial = false) => {
      try {
        // Ask for one extra row so we know whether more incidents exist
        const res = await projectApi.listIncidents(projectId, limit + 1, 0, signal)
        if (signal?.aborted) return
        setHasMoreIncidents(res.data.length > limit)
        setIncidents(res.data.slice(0, limit))
        setIncidentsError(null)
      } catch (err: any) {
        if (signal?.aborted) return
        setIncidentsError(err.response?.data?.detail || 'Could not reach the server')
      } finally {
        if (isInitial && !signal?.aborted) setLoadingIncidents(false)
      }
    },
    [],
  )

  const loadSnapshot = useCallback(async (projectId: number, signal?: AbortSignal) => {
    try {
      const res = await projectApi.getLatestSnapshot(projectId, signal)
      if (signal?.aborted) return
      setSnapshot(res.data)
    } catch {
      if (signal?.aborted) return
      setSnapshot(null)
    } finally {
      if (!signal?.aborted) setLoadingSnapshot(false)
    }
  }, [])

  const loadDependencies = useCallback(async (projectId: number, signal?: AbortSignal) => {
    try {
      const res = await projectApi.getDependencies(projectId, signal)
      if (signal?.aborted) return
      setDependencies(res.data)
    } catch {
      if (signal?.aborted) return
      setDependencies([])
    } finally {      if (!signal?.aborted) setLoadingDependencies(false)
    }
  }, [])

  const loadVulnAudit = useCallback(async (projectId: number, signal?: AbortSignal) => {
    setLoadingVulnAudit(true)
    setVulnAuditError(null)
    try {
      const res = await projectApi.getLatestVulnAudit(projectId, signal)
      if (signal?.aborted) return
      setVulnAudit(res.data)
    } catch (err: any) {
      if (signal?.aborted) return
      if (err.response?.status === 404) {
        setVulnAudit(null)
      } else {
        setVulnAuditError(err.response?.data?.detail || 'Failed to load audit')
      }
    } finally {
      if (!signal?.aborted) {
        setLoadingVulnAudit(false)
      }
    }
  }, [])

  const loadScanAndFindings = useCallback(async (projectId: number, signal?: AbortSignal) => {
    setLoadingScan(true)
    setScanError(null)
    try {
      const scanRes = await projectApi.getLatestScan(projectId, signal)
      if (signal?.aborted) return
      setLatestScan(scanRes.data)
      const findingsRes = await projectApi.listFindings(projectId, undefined, undefined, signal)
      if (signal?.aborted) return
      setFindings(findingsRes.data)
    } catch (err: any) {
      if (signal?.aborted) return
      if (err.response?.status === 404) {
        setLatestScan(null)
        setFindings([])
      } else {
        setScanError(err.response?.data?.detail || 'Failed to load static scan')
      }
    } finally {
      if (!signal?.aborted) setLoadingScan(false)
    }
  }, [])

  const loadOrchestration = useCallback(async (projectId: number, signal?: AbortSignal) => {
    try {
      const res = await projectApi.getLatestOrchestration(projectId, signal)
      if (signal?.aborted) return
      setLatestOrchestration(res.data)
    } catch {
      if (signal?.aborted) return
      setLatestOrchestration(null)
    }
  }, [])

  const loadRagStatus = useCallback(async (projectId: number, signal?: AbortSignal) => {
    try {
      const res = await projectApi.getRagStatus(projectId, signal)
      if (signal?.aborted) return
      setRagStatus(res.data)
    } catch {
      if (signal?.aborted) return
      setRagStatus(null)
    }
  }, [])

  useEffect(() => {
    // eslint-disable-next-line -- initial fetch; setState happens after the await
    void loadProjects()
  }, [loadProjects])

  const projectId = selectedProject?.id ?? null
  // Controller of the current project's requests (also used by "Load more")
  const projectControllerRef = useRef<AbortController | null>(null)

  // Load everything for the selected project. Previous project's data is cleared immediately.
  const [prevProjectId, setPrevProjectId] = useState(projectId)
  if (prevProjectId !== projectId) {
    // Reset during render (not in an effect) so no frame shows the previous project's data
    setPrevProjectId(projectId)
    setKeyScope("telemetry")
    setApiKeys([])
    setIncidents([])
    setHasMoreIncidents(false)
    setIncidentsError(null)
    setIncidentLimit(INCIDENT_PAGE_SIZE)
    setSnapshot(null)
    setDependencies([])
    setVulnAudit(null)
    setVulnAuditError(null)
    setLatestScan(null)
    setFindings([])
    setScanError(null)
    setLatestOrchestration(null)
    setOrchestrationError(null)
    setOrchStages({})
    setRunningOrchestration(false)
    setRunningScan(false)
    setRunningAudit(false)
    setFindingRepairs({})
    setFindingRepairErrors({})
    setRunningFindingRepairId(null)
    setCreatedKeyData(null)
    setSelectedIncidentContext(null)
    setShowContextModal(false)
    setIncidentContextError(null)
    setRagStatus(null)
    setRagError(null)
    setRagQuery('')
    setRagResults([])
    // Loading flags are raised here too, so the fetch effect never sets state synchronously
    const loading = projectId !== null
    setLoadingKeys(loading)
    setLoadingIncidents(loading)
    setLoadingSnapshot(loading)
    setLoadingDependencies(loading)
  }

  useEffect(() => {
    if (projectId === null) return

    const controller = new AbortController()
    projectControllerRef.current = controller
    // Loaders only set state after an await, so nothing runs synchronously in this effect
    // oxlint-disable-next-line react/set-state-in-effect
    loadApiKeys(projectId, controller.signal)
    loadIncidents(projectId, INCIDENT_PAGE_SIZE, controller.signal, true)
    loadSnapshot(projectId, controller.signal)
    loadDependencies(projectId, controller.signal)
    loadVulnAudit(projectId, controller.signal)
    loadScanAndFindings(projectId, controller.signal)
    loadOrchestration(projectId, controller.signal)
    loadRagStatus(projectId, controller.signal)

    return () => {
      controller.abort()
      contextController.current?.abort()
    }
  }, [projectId, loadApiKeys, loadIncidents, loadSnapshot, loadDependencies, loadVulnAudit, loadScanAndFindings, loadOrchestration, loadRagStatus])

  // Poll incidents only while the Incidents tab is open and the browser tab is visible
  useEffect(() => {
    if (projectId === null || activeTab !== 'incidents') return

    let controller: AbortController | null = null
    const poll = () => {
      if (document.hidden) return
      controller?.abort()
      controller = new AbortController()
      loadIncidents(projectId, incidentLimit, controller.signal)
    }

    const timer = setInterval(poll, INCIDENT_POLL_MS)
    const onVisibilityChange = () => {
      if (!document.hidden) poll()
    }
    document.addEventListener('visibilitychange', onVisibilityChange)

    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisibilityChange)
      controller?.abort()
    }
  }, [projectId, activeTab, incidentLimit, loadIncidents])

  const handleLoadMoreIncidents = () => {
    if (projectId === null) return
    const next = Math.min(incidentLimit + INCIDENT_PAGE_SIZE, INCIDENT_MAX_LIMIT)
    setIncidentLimit(next)
    loadIncidents(projectId, next, projectControllerRef.current?.signal)
  }

  const saveModels = async (id: number, models: ModelSelection, reindex: boolean) => {
    const signal = projectControllerRef.current?.signal
    const { data } = await projectApi.updateAi(id, models)
    if (reindex && !signal?.aborted) {
      setRagResults([])
      void loadRagStatus(id, signal)
    }
    return data
  }

  const handleInspectIncident = async (incidentId: number, snapshotId?: string) => {
    if (!selectedProject) return
    contextController.current?.abort()
    const controller = new AbortController()
    contextController.current = controller
    const { signal } = controller
    setRunningRepair(false)
    setCopiedCleanCode(false)
    setCopiedDiff(false)
    setShowContextModal(true)
    setLoadingIncidentContext(true)
    setIncidentContextError(null)
    setSelectedIncidentContext(null)
    setRepairAttempt(null)
    setRepairError(null)
    try {
      const [ctxRes, repairsRes, options] = await Promise.all([
        projectApi.getIncidentContext(selectedProject.id, incidentId, snapshotId, signal),
        projectApi.listRepairs(selectedProject.id, incidentId, signal).catch(() => ({ data: [] as FixAttemptOut[] })),
        projectApi.listSnapshots(selectedProject.id, signal).catch(() => null),
      ])
      if (signal.aborted) return
      setSnapshotOptions(options?.data ?? null)
      setSelectedIncidentContext(ctxRes.data)
      const match = ctxRes.data.snapshot_id
      setRepairAttempt(repairsRes.data.find(rep => match && rep.snapshot_id === match) ?? null)
    } catch (err: any) {
      if (signal.aborted) return
      setIncidentContextError(err.response?.data?.detail || 'Failed to load incident context')
    } finally {
      if (!signal.aborted) setLoadingIncidentContext(false)
    }
  }

  const handleTriggerRepair = async () => {
    const signal = contextController.current?.signal
    if (!selectedProject || !selectedIncidentContext?.snapshot_id || !signal || signal.aborted) return
    setRunningRepair(true)
    setRepairError(null)
    try {
      const res = await projectApi.triggerRepair(selectedProject.id, selectedIncidentContext.incident.id,
        selectedIncidentContext.snapshot_id, signal)
      if (signal.aborted) return
      setRepairAttempt(res.data)
    } catch (err: any) {
      if (signal.aborted) return
      setRepairError(err.response?.data?.detail || 'AI repair failed')
    } finally {
      if (!signal.aborted) setRunningRepair(false)
    }
  }

  const handleTriggerFindingRepair = async (findingId: string) => {
    if (!selectedProject) return
    const signal = projectControllerRef.current?.signal
    setRunningFindingRepairId(findingId)
    setFindingRepairErrors((prev) => {
      const next = { ...prev }
      delete next[findingId]
      return next
    })
    try {
      const res = await projectApi.triggerFindingRepair(selectedProject.id, findingId)
      if (signal?.aborted) return
      setFindingRepairs((prev) => ({ ...prev, [findingId]: res.data }))
    } catch (err: any) {
      if (signal?.aborted) return
      setFindingRepairErrors((prev) => ({
        ...prev,
        [findingId]: err.response?.data?.detail || 'AI repair failed',
      }))
    } finally {
      if (!signal?.aborted) setRunningFindingRepairId(null)
    }
  }

  const handleIndexDocs = async () => {
    if (!selectedProject) return
    setIndexingDocs(true)
    setRagError(null)
    try {
      await projectApi.indexDocs(selectedProject.id)
      await loadRagStatus(selectedProject.id)
    } catch (err: any) {
      setRagError(err.response?.data?.detail || 'Failed to index docs')
    } finally {
      setIndexingDocs(false)
    }
  }

  const handleSearchDocs = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedProject || !ragQuery.trim()) return
    setSearchingDocs(true)
    setRagError(null)
    try {
      const res = await projectApi.searchDocs(selectedProject.id, ragQuery.trim(), 5)
      setRagResults(res.data.results)
    } catch (err: any) {
      setRagError(err.response?.data?.detail || 'Doc search failed')
    } finally {
      setSearchingDocs(false)
    }
  }

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newProjectName.trim()) return
    try {
      setCreatingProject(true)
      setErrorMsg(null)
      const res = await projectApi.create(newProjectName.trim())
      setProjects((prev) => [...prev, res.data])
      setSelectedProject(res.data)
      setNewProjectName('')
      setShowNewProjectModal(false)
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to create project')
    } finally {
      setCreatingProject(false)
    }
  }

  const handleCreateApiKey = async () => {
    if (!selectedProject) return
    try {
      setCreatingKey(true)
      setErrorMsg(null)
      const res = await projectApi.createApiKey(selectedProject.id, keyScope)
      setCreatedKeyData(res.data)
      await loadApiKeys(selectedProject.id)
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to generate API key')
    } finally {
      setCreatingKey(false)
    }
  }

  const handleRevokeKey = async (keyId: number) => {
    if (!selectedProject) return
    if (!window.confirm('Are you sure you want to revoke this API key? This action cannot be undone.')) {
      return
    }
    try {
      setRevokingId(keyId)
      await projectApi.revokeApiKey(selectedProject.id, keyId)
      await loadApiKeys(selectedProject.id)
    } catch (err: any) {
      setErrorMsg(err.response?.data?.detail || 'Failed to revoke API key')
    } finally {
      setRevokingId(null)
    }
  }

  const handleRunAudit = async () => {
    if (!selectedProject) return
    const signal = projectControllerRef.current?.signal
    try {
      setRunningAudit(true)
      setVulnAuditError(null)
      const res = await projectApi.runVulnAudit(selectedProject.id)
      if (signal?.aborted) return
      setVulnAudit(res.data)
    } catch (err: any) {
      if (signal?.aborted) return
      setVulnAuditError(err.response?.data?.detail || 'Audit failed')
    } finally {
      if (!signal?.aborted) setRunningAudit(false)
    }
  }

  const handleRunScan = async () => {
    if (!selectedProject) return
    const signal = projectControllerRef.current?.signal
    try {
      setRunningScan(true)
      setScanError(null)
      const res = await projectApi.runScan(selectedProject.id)
      if (signal?.aborted) return
      setLatestScan(res.data)
      const findingsRes = await projectApi.listFindings(selectedProject.id)
      if (signal?.aborted) return
      setFindings(findingsRes.data)
    } catch (err: any) {
      if (signal?.aborted) return
      setScanError(err.response?.data?.detail || 'Static analysis scan failed')
    } finally {
      if (!signal?.aborted) setRunningScan(false)
    }
  }

  const handleRunFullScan = async () => {
    if (!selectedProject) return
    const signal = projectControllerRef.current?.signal
    setRunningOrchestration(true)
    setOrchestrationError(null)
    setOrchStages({
      init: { status: 'pending' },
      osv_audit: { status: 'pending' },
      static_analysis: { status: 'pending' },
      validation: { status: 'pending' },
    })

    try {
      const baseUrl = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
      let token = accessToken
      let resp = await fetch(`${baseUrl}/projects/${selectedProject.id}/orchestration/run`, {
        method: 'POST',
        headers: {
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        credentials: 'include',
      })

      if (resp.status === 401) {
        const refreshRes = await authApi.refresh()
        token = refreshRes.data.access_token
        setApiToken(token)
        setAccessToken(token)
        resp = await fetch(`${baseUrl}/projects/${selectedProject.id}/orchestration/run`, {
          method: 'POST',
          headers: {
            Authorization: `Bearer ${token}`,
          },
          credentials: 'include',
        })
      }

      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({}))
        throw new Error(errData.detail || `Failed to start scan (${resp.status})`)
      }

      const reader = resp.body?.getReader()
      if (!reader) throw new Error('ReadableStream not supported')

      const decoder = new TextDecoder()
      let buffer = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        // Let the server finish its scan when users switch projects.
        if (signal?.aborted) continue
        buffer += decoder.decode(value, { stream: true })

        const parts = buffer.split('\n\n')
        buffer = parts.pop() || ''

        for (const part of parts) {
          const lines = part.split('\n')
          let eventType = 'message'
          let dataStr = ''
          for (const line of lines) {
            if (line.startsWith('event: ')) eventType = line.slice(7).trim()
            else if (line.startsWith('data: ')) dataStr = line.slice(6).trim()
          }
          if (!dataStr) continue
          const data = JSON.parse(dataStr)

          if (eventType === 'stage_start') {
            setOrchStages((prev) => ({
              ...prev,
              [data.stage]: { status: 'running', message: data.message },
            }))
          } else if (eventType === 'stage_complete') {
            setOrchStages((prev) => ({
              ...prev,
              [data.stage]: {
                status: data.status === 'partial' || (data.stage === 'validation' && data.health_score == null)
                  ? 'partial'
                  : data.error || data.status === 'failed' ? 'failed' : 'completed',
                message: data.error || undefined,
              },
            }))
          } else if (eventType === 'scan_complete') {
            setOrchestrationError(data.error || null)
            await Promise.all([
              loadOrchestration(selectedProject.id, signal),
              loadVulnAudit(selectedProject.id, signal),
              loadScanAndFindings(selectedProject.id, signal),
            ])
          }
        }
      }
    } catch (err: any) {
      if (signal?.aborted) return
      setOrchestrationError(err.message || 'Orchestrated scan failed')
    } finally {
      if (!signal?.aborted) setRunningOrchestration(false)
    }
  }

  const handleCopyKey = () => {
    if (!createdKeyData) return
    const textToCopy = `${createdKeyData.scope === 'upload' ? 'TRIAGE_UPLOAD_KEY' : 'TRIAGE_API_KEY'}=${createdKeyData.raw_key}`
    copyText(textToCopy)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  const fileTree = useMemo(() => {
    if (!snapshot || !snapshot.tree) return null
    return buildTree(snapshot.tree)
  }, [snapshot])

  return (
    <div className="min-h-screen bg-black text-white flex flex-col font-sans selection:bg-neutral-800">
      {/* Top Navbar */}
      <nav className="border-b border-[#333333] px-6 py-4 flex items-center justify-between bg-black/50 backdrop-blur sticky top-0 z-20">
        <div className="flex items-center gap-3">
          <div className="w-2.5 h-2.5 rounded-full bg-white shadow-[0_0_10px_rgba(255,255,255,0.5)]" />
          <span className="text-sm font-semibold tracking-tight">Triage Engine</span>
          <span className="text-xs px-2 py-0.5 rounded border border-[#333333] text-neutral-400 bg-neutral-900">
            Console
          </span>
        </div>
        <div className="flex items-center gap-4">
          <button
            id="logout-btn"
            onClick={logout}
            className="btn-outline text-xs px-3 py-1.5 hover:bg-neutral-900"
          >
            Sign out
          </button>
        </div>
      </nav>

      {/* Main Container */}
      <main className="flex-1 max-w-5xl w-full mx-auto px-6 py-10 space-y-8">
        {/* Project Header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-6 border-b border-[#222222]">
          <div>
            <div className="text-xs uppercase tracking-wider text-neutral-500 font-mono mb-1">Active Project</div>
            <h1 className="text-2xl font-bold tracking-tight text-white flex items-center gap-2">
              {selectedProject?.name || 'Loading project...'}
            </h1>
          </div>
          <div className="flex items-center gap-3">
            {projects.length > 1 && (
              <div className="flex items-center gap-2">
                <span className="text-xs text-neutral-400">Switch:</span>
                <select
                  className="bg-neutral-950 border border-[#333333] text-xs px-2.5 py-1.5 text-white rounded focus:outline-none focus:border-white"
                  value={selectedProject?.id || ''}
                  onChange={(e) => {
                    const p = projects.find((proj) => proj.id === Number(e.target.value))
                    if (p) setSelectedProject(p)
                  }}
                >
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <button
              id="create-project-btn"
              onClick={() => setShowNewProjectModal(true)}
              className="btn-outline text-xs px-3 py-1.5 flex items-center gap-1.5 hover:bg-neutral-900 cursor-pointer"
            >
              <FolderPlus className="w-3.5 h-3.5 text-neutral-400" />
              New Project
            </button>
          </div>
        </div>

        {errorMsg && (
          <div className="p-3 bg-red-950/40 border border-red-800 text-red-300 text-xs rounded flex items-center justify-between">
            <span>{errorMsg}</span>
            <button onClick={() => setErrorMsg(null)} className="text-neutral-400 hover:text-white ml-2">×</button>
          </div>
        )}

        {/* Unified Full Scan Orchestration Banner */}
        {selectedProject && (
          <div className="border border-[#262626] bg-neutral-950/60 rounded-lg p-4 space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="flex items-center gap-4">
                <div>
                  <div className="text-xs font-semibold text-white flex items-center gap-2">
                    <Shield className="w-4 h-4 text-emerald-400" />
                    Diagnostic Health Overview
                  </div>
                  <div className="text-[11px] text-neutral-400 mt-0.5">
                    {latestOrchestration
                      ? `Last full scan (${latestOrchestration.status}): ${new Date(latestOrchestration.started_at).toLocaleString()} · ${latestOrchestration.total_findings} total findings`
                      : 'Run a full orchestrated scan across dependencies (OSV.dev) and source code (AST).'}
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-3">
                {latestOrchestration?.status === 'completed' && latestOrchestration.health_score !== null && latestOrchestration?.health_score !== undefined && (
                  <div
                    className={`px-3 py-1 rounded-full text-xs font-semibold border ${
                      latestOrchestration.health_score >= 80
                        ? 'bg-emerald-950/50 text-emerald-300 border-emerald-800'
                        : latestOrchestration.health_score >= 50
                        ? 'bg-amber-950/50 text-amber-300 border-amber-800'
                        : 'bg-rose-950/50 text-rose-300 border-rose-800'
                    }`}
                  >
                    Health Score: {latestOrchestration.health_score}/100
                  </div>
                )}

                <button
                  onClick={handleRunFullScan}
                  disabled={runningOrchestration || !snapshot}
                  title={!snapshot ? 'Push a snapshot with npx triage push first' : undefined}
                  className="bg-white text-black hover:bg-neutral-200 disabled:opacity-50 disabled:cursor-not-allowed text-xs font-semibold px-3.5 py-1.5 rounded flex items-center gap-1.5 transition-colors cursor-pointer"
                >
                  {runningOrchestration ? (
                    <>
                      <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                      Scanning…
                    </>
                  ) : (
                    <>
                      <Play className="w-3.5 h-3.5 fill-current" />
                      Run Full Scan
                    </>
                  )}
                </button>
              </div>
            </div>

            {!runningOrchestration && !orchestrationError && latestOrchestration?.error && (
              <p role="alert" className="text-xs text-amber-300">{latestOrchestration.error}</p>
            )}
            {orchestrationError && (
              <div className="p-2.5 bg-red-950/40 border border-red-800 text-red-300 text-xs rounded">
                {orchestrationError}
              </div>
            )}

            {(runningOrchestration || Object.keys(orchStages).length > 0) && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-2 border-t border-[#222222]">
                {[
                  { key: 'init', label: 'Initialize' },
                  { key: 'osv_audit', label: 'OSV Audit' },
                  { key: 'static_analysis', label: 'Static AST' },
                  { key: 'validation', label: 'Health Score' },
                ].map(({ key, label }) => {
                  const st = orchStages[key]?.status || 'pending'
                  return (
                    <div
                      key={key}
                      className="flex items-center gap-2 text-xs px-2.5 py-1.5 rounded bg-black/50 border border-[#222222]"
                    >
                      {st === 'completed' ? (
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                      ) : st === 'partial' ? (
                        <AlertTriangle className="w-3.5 h-3.5 text-amber-300 shrink-0" />
                      ) : st === 'failed' ? (
                        <XCircle className="w-3.5 h-3.5 text-rose-400 shrink-0" />
                      ) : st === 'running' ? (
                        <RefreshCw className="w-3.5 h-3.5 text-sky-400 animate-spin shrink-0" />
                      ) : (
                        <div className="w-3.5 h-3.5 rounded-full border border-neutral-600 shrink-0" />
                      )}
                      <span className={st === 'running' ? 'text-white font-medium' : 'text-neutral-400'}>
                        {label}{st === 'partial' && (key === 'validation' ? ' unavailable' : ' incomplete')}
                      </span>
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        )}

        {/* Tab Switcher (scrolls horizontally on narrow screens) */}
        <div className="flex items-center gap-4 border-b border-[#222222] overflow-x-auto">
          <TabButton active={activeTab === 'incidents'} onClick={() => setActiveTab('incidents')} icon={<Activity className="w-4 h-4" />} label="Runtime Incidents" badge={incidents.length > 0 ? `${incidents.length}${hasMoreIncidents ? '+' : ''}` : undefined} />
          <TabButton active={activeTab === 'structure'} onClick={() => setActiveTab('structure')} icon={<Layers className="w-4 h-4" />} label="Structure" badge={snapshot ? `${snapshot.file_count} files` : undefined} />
          <TabButton active={activeTab === 'libraries'} onClick={() => setActiveTab('libraries')} icon={<Package className="w-4 h-4" />} label="Libraries" badge={dependencies.length > 0 ? String(dependencies.length) : undefined} />
          <TabButton active={activeTab === 'security'} onClick={() => setActiveTab('security')} icon={<ShieldAlert className="w-4 h-4" />} label="Security" badge={!vulnAudit ? undefined : vulnAudit.status === 'completed' ? String(vulnAudit.vuln_count) : vulnAudit.status} />
          <TabButton active={activeTab === 'findings'} onClick={() => setActiveTab('findings')} icon={<Code2 className="w-4 h-4" />} label="Code Analysis" badge={latestScan ? String(latestScan.finding_count) : undefined} />
          <TabButton active={activeTab === 'ai'} onClick={() => setActiveTab('ai')} icon={<Settings2 className="w-4 h-4" />} label="AI settings" />
          <TabButton active={activeTab === 'apikeys'} onClick={() => setActiveTab('apikeys')} icon={<Key className="w-4 h-4" />} label="API Keys & Telemetry" />
        </div>

        {activeTab === 'ai' && selectedProject && (
          <AiPanel key={selectedProject.id} project={selectedProject} saveModels={saveModels} />
        )}

        {/* Incidents Tab */}
        {activeTab === 'incidents' && (
          <section className="space-y-6">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-base font-semibold tracking-tight text-white flex items-center gap-2">
                  <Bug className="w-4 h-4 text-rose-400" />
                  Live Runtime Incidents
                </h2>
                <p className="text-xs text-neutral-400 mt-0.5">
                  Deduplicated runtime errors captured in real-time from your SDK telemetry.
                </p>
              </div>
              <div className="flex items-center gap-2">
                {incidentsError ? (
                  <>
                    <span className="w-2 h-2 rounded-full bg-red-500" />
                    <span className="text-[11px] text-red-400 font-mono" title={incidentsError}>
                      Updates paused, retrying...
                    </span>
                  </>
                ) : (
                  <>
                    <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
                    <span className="text-[11px] text-neutral-400 font-mono">Live (polling 4s)</span>
                  </>
                )}
              </div>
            </div>

            <div className="border border-[#262626] bg-[#0c0c0c] rounded-lg overflow-hidden shadow-sm">
              {loadingIncidents ? (
                <div className="p-8 text-center text-xs text-neutral-500 flex items-center justify-center gap-2">
                  <RefreshCw className="w-4 h-4 animate-spin text-neutral-400" />
                  Fetching incidents...
                </div>
              ) : incidents.length === 0 ? (
                <div className="p-10 text-center space-y-4">
                  <div className="w-10 h-10 rounded-full bg-neutral-900 border border-[#222] mx-auto flex items-center justify-center">
                    <Activity className="w-5 h-5 text-neutral-500 animate-pulse" />
                  </div>
                  <div className="space-y-1">
                    <p className="text-sm font-medium text-neutral-300">Waiting for first event...</p>
                    <p className="text-xs text-neutral-500 max-w-md mx-auto leading-relaxed">
                      Initialize the SDK in your codebase. Once an uncaught exception or crash occurs, it will automatically appear here.
                    </p>
                  </div>
                  <div className="max-w-md mx-auto text-left bg-black border border-[#222] rounded p-3 font-mono text-xs text-neutral-300 space-y-2">
                    <div className="text-neutral-500 text-[11px] font-sans"># 1. Install SDK</div>
                    <div className="text-neutral-200">npm install @triage/sdk</div>
                    <div className="text-neutral-500 text-[11px] font-sans pt-1"># 2. Add to server entry</div>
                    <div className="text-neutral-400">
                      import &#123; init &#125; from '@triage/sdk'<br/>
                      init(&#123; apiKey: process.env.TRIAGE_API_KEY &#125;)
                    </div>
                  </div>
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead>
                      <tr className="border-b border-[#222222] bg-[#111111]/80 text-neutral-400">
                        <th className="py-3 px-4 font-medium">Error Name</th>
                        <th className="py-3 px-4 font-medium">Message</th>
                        <th className="py-3 px-4 font-medium">Location</th>
                        <th className="py-3 px-4 font-medium text-center">Occurrences</th>
                        <th className="py-3 px-4 font-medium text-right">Last Seen</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#1c1c1c]">
                      {incidents.map((item) => (
                        <tr
                          key={item.id}
                          onClick={() => handleInspectIncident(item.id)}
                          className="hover:bg-neutral-900/60 transition-colors cursor-pointer"
                          title="Click to inspect AST context & correlated findings"
                        >
                          <td className="py-3.5 px-4 font-mono font-semibold text-rose-400">
                            {item.name}
                          </td>
                          <td className="py-3.5 px-4 text-neutral-300 max-w-xs truncate" title={item.message}>
                            {item.message}
                          </td>
                          <td className="py-3.5 px-4 font-mono text-neutral-400">
                            {item.file ? (
                              <span>
                                {item.file}{item.line ? `:${item.line}` : ''}
                              </span>
                            ) : (
                              <span className="text-neutral-600">—</span>
                            )}
                          </td>
                          <td className="py-3.5 px-4 text-center">
                            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] bg-neutral-900 border border-[#333] text-neutral-200 font-mono font-bold">
                              {item.count}×
                            </span>
                          </td>
                          <td className="py-3.5 px-4 text-neutral-400 text-right whitespace-nowrap font-mono text-[11px]">
                            {new Date(item.last_seen).toLocaleTimeString(undefined, {
                              hour: '2-digit',
                              minute: '2-digit',
                              second: '2-digit',
                            })}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {!loadingIncidents && incidents.length > 0 && (hasMoreIncidents || incidentLimit > INCIDENT_PAGE_SIZE) && (
                <div className="border-t border-[#222222] p-3 flex items-center justify-center gap-3 text-[11px] text-neutral-500">
                  <span>Showing {incidents.length} incidents</span>
                  {hasMoreIncidents && incidentLimit < INCIDENT_MAX_LIMIT && (
                    <button onClick={handleLoadMoreIncidents} className="btn-outline text-[11px] px-3 py-1 cursor-pointer">
                      Load more
                    </button>
                  )}
                  {hasMoreIncidents && incidentLimit >= INCIDENT_MAX_LIMIT && <span>(latest {INCIDENT_MAX_LIMIT} shown)</span>}
                </div>
              )}
            </div>
          </section>
        )}

        {/* Structure Tab (File Tree) */}
        {activeTab === 'structure' && (
          <section className="space-y-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-semibold tracking-tight text-white flex items-center gap-2">
                  <Layers className="w-4 h-4 text-cyan-400" />
                  Project Structure
                </h2>
                <p className="text-xs text-neutral-400 mt-0.5">
                  Codebase file tree archived during snapshot push.
                </p>
              </div>
              {snapshot && (
                <div className="flex flex-wrap items-center gap-3">
                  <div className="text-xs text-neutral-400 font-mono">
                    Last pushed {new Date(snapshot.created_at).toLocaleString()} • {formatBytes(snapshot.total_bytes)}
                  </div>
                  <button
                    onClick={handleIndexDocs}
                    disabled={indexingDocs}
                    className="btn-outline text-xs px-3 py-1.5 flex items-center gap-1.5 hover:bg-neutral-900 cursor-pointer disabled:opacity-50"
                  >
                    <BookOpen className={`w-3.5 h-3.5 text-violet-400 ${indexingDocs ? 'animate-pulse' : ''}`} />
                    {indexingDocs ? 'Indexing…' : 'Index Docs (RAG)'}
                  </button>
                  {ragStatus && (
                    <span className="px-2.5 py-1 rounded-full bg-violet-950/40 border border-violet-800/60 text-violet-300 text-[11px] font-mono">
                      {ragStatus.indexed_chunks} chunks indexed
                    </span>
                  )}
                </div>
              )}
            </div>

            {ragError && (
              <div className="p-3 bg-red-950/40 border border-red-800 text-red-300 text-xs rounded">
                {ragError}
              </div>
            )}

            {/* Semantic Doc Search (RAG) */}
            {snapshot && ragStatus && ragStatus.indexed_chunks > 0 && (
              <div className="border border-[#262626] bg-[#0c0c0c] rounded-lg p-4 space-y-3">
                <form onSubmit={handleSearchDocs} className="flex items-center gap-2">
                  <div className="relative flex-1">
                    <Search className="w-3.5 h-3.5 text-neutral-500 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      value={ragQuery}
                      onChange={(e) => setRagQuery(e.target.value)}
                      placeholder="Semantic search across project docs & conventions (e.g. 'how to handle database sessions')..."
                      className="w-full bg-black border border-[#333] rounded pl-9 pr-3 py-1.5 text-xs text-white placeholder:text-neutral-600 focus:outline-none focus:border-violet-500"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={searchingDocs || !ragQuery.trim()}
                    className="btn-outline text-xs px-3 py-1.5 hover:bg-neutral-900 cursor-pointer disabled:opacity-50"
                  >
                    {searchingDocs ? 'Searching…' : 'Search Docs'}
                  </button>
                </form>

                {ragResults.length > 0 && (
                  <div className="space-y-2 pt-1">
                    {ragResults.map((hit) => (
                      <div key={hit.id} className="p-3 rounded bg-black/70 border border-[#222] space-y-1 text-xs">
                        <div className="flex items-center justify-between font-mono text-[11px]">
                          <span className="text-violet-300 font-semibold">{hit.source_file} (chunk #{hit.chunk_index})</span>
                          <span className="text-neutral-400">score: {(hit.score * 100).toFixed(1)}%</span>
                        </div>
                        <p className="text-neutral-300 whitespace-pre-wrap leading-relaxed">{hit.content}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            <div className="border border-[#262626] bg-[#0c0c0c] rounded-lg p-5">
              {loadingSnapshot ? (
                <div className="p-8 text-center text-xs text-neutral-500 flex items-center justify-center gap-2">
                  <RefreshCw className="w-4 h-4 animate-spin text-neutral-400" />
                  Loading file tree...
                </div>
              ) : !snapshot || !fileTree || Object.keys(fileTree.children || {}).length === 0 ? (
                <div className="p-10 text-center space-y-4">
                  <div className="w-10 h-10 rounded-full bg-neutral-900 border border-[#222] mx-auto flex items-center justify-center">
                    <Layers className="w-5 h-5 text-neutral-500" />
                  </div>
                  <div className="space-y-1">
                    <p className="text-sm font-medium text-neutral-300">No snapshot uploaded yet</p>
                    <p className="text-xs text-neutral-500 max-w-md mx-auto leading-relaxed">
                      Run the Triage CLI from your project root to capture and upload a snapshot of your repository.
                    </p>
                  </div>
                  <div className="max-w-md mx-auto text-left bg-black border border-[#222] rounded p-3 font-mono text-xs text-neutral-300">
                    <div className="text-neutral-500 text-[11px] font-sans pb-1"># In your project folder:</div>
                    <div>npx triage push</div>
                  </div>
                </div>
              ) : (
                <div className="space-y-1">
                  {Object.keys(fileTree.children || {})
                    .sort((a, b) => {
                      const aIsDir = fileTree.children![a].isDir
                      const bIsDir = fileTree.children![b].isDir
                      if (aIsDir && !bIsDir) return -1
                      if (!aIsDir && bIsDir) return 1
                      return a.localeCompare(b)
                    })
                    .map((childKey) => (
                      <FileTreeNode key={childKey} node={fileTree.children![childKey]} />
                    ))}
                </div>
              )}
            </div>
          </section>
        )}

        {/* Libraries Tab (Dependencies) */}
        {activeTab === 'libraries' && (
          <section className="space-y-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-semibold tracking-tight text-white flex items-center gap-2">
                  <Package className="w-4 h-4 text-emerald-400" />
                  Libraries & Packages
                </h2>
                <p className="text-xs text-neutral-400 mt-0.5">
                  Parsed server-side from lockfiles and manifests for OSV vulnerability auditing.
                </p>
              </div>
              {dependencies.length > 0 && (
                <span className="text-xs text-neutral-400 font-mono">
                  {dependencies.length} packages discovered
                </span>
              )}
            </div>

            <div className="border border-[#262626] bg-[#0c0c0c] rounded-lg overflow-hidden shadow-sm">
              {loadingDependencies ? (
                <div className="p-8 text-center text-xs text-neutral-500 flex items-center justify-center gap-2">
                  <RefreshCw className="w-4 h-4 animate-spin text-neutral-400" />
                  Loading dependencies...
                </div>
              ) : dependencies.length === 0 ? (
                <div className="p-10 text-center space-y-4">
                  <div className="w-10 h-10 rounded-full bg-neutral-900 border border-[#222] mx-auto flex items-center justify-center">
                    <Package className="w-5 h-5 text-neutral-500" />
                  </div>
                  <div className="space-y-1">
                    <p className="text-sm font-medium text-neutral-300">No libraries discovered</p>
                    <p className="text-xs text-neutral-500 max-w-md mx-auto leading-relaxed">
                      Upload a snapshot containing a <span className="font-mono text-neutral-300">package-lock.json</span>, <span className="font-mono text-neutral-300">package.json</span>, or <span className="font-mono text-neutral-300">requirements.txt</span>.
                    </p>
                  </div>
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead>
                      <tr className="border-b border-[#222222] bg-[#111111]/80 text-neutral-400">
                        <th className="py-3 px-4 font-medium">Package Name</th>
                        <th className="py-3 px-4 font-medium">Version</th>
                        <th className="py-3 px-4 font-medium">Type</th>
                        <th className="py-3 px-4 font-medium">Ecosystem</th>
                        <th className="py-3 px-4 font-medium text-right">Manifest</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#1c1c1c]">
                      {dependencies.map((dep) => (
                        <tr key={dep.id} className="hover:bg-neutral-900/40 transition-colors">
                          <td className="py-3 px-4 font-mono font-medium text-neutral-200">
                            {dep.name}
                          </td>
                          <td className="py-3 px-4 font-mono">
                            {dep.version ? (
                              <span className="text-emerald-400 bg-emerald-950/40 px-1.5 py-0.5 rounded border border-emerald-900/50">
                                {dep.version}
                              </span>
                            ) : (
                              <span className="text-amber-400 bg-amber-950/40 px-1.5 py-0.5 rounded border border-amber-900/50" title="Approximate or unpinned version">
                                approx / unknown
                              </span>
                            )}
                          </td>
                          <td className="py-3 px-4">
                            {dep.is_dev ? (
                              <span className="text-neutral-400 bg-neutral-900 px-1.5 py-0.5 rounded border border-[#333] text-[10px]">
                                dev
                              </span>
                            ) : (
                              <span className="text-blue-400 bg-blue-950/40 px-1.5 py-0.5 rounded border border-blue-900/50 text-[10px]">
                                prod
                              </span>
                            )}
                          </td>
                          <td className="py-3 px-4 font-mono text-neutral-400">
                            {dep.ecosystem}
                          </td>
                          <td className="py-3 px-4 font-mono text-neutral-500 text-right">
                            {dep.source_file}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </section>
        )}

        {/* Security / Vuln Audit Tab */}
        {activeTab === 'security' && (
          <section className="space-y-6">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                  <ShieldAlert className="w-4 h-4 text-orange-400" />
                  Dependency Vulnerability Audit
                </h2>
                <p className="text-xs text-neutral-500 mt-0.5">
                  Checks all dependencies in the latest snapshot against OSV.dev (CVEs &amp; GHSA advisories).
                </p>
              </div>
              <button
                onClick={handleRunAudit}
                disabled={runningAudit}
                className="btn-outline text-xs px-3 py-1.5 flex items-center gap-1.5 hover:bg-neutral-900 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${runningAudit ? 'animate-spin' : ''}`} />
                {runningAudit ? 'Scanning…' : 'Run Audit'}
              </button>
            </div>

            {vulnAuditError && (
              <div className="p-3 bg-red-950/40 border border-red-800 text-red-300 text-xs rounded">
                {vulnAuditError}
              </div>
            )}

            {loadingVulnAudit && (
              <div className="text-xs text-neutral-500 py-8 text-center">Loading…</div>
            )}

            {!loadingVulnAudit && !vulnAudit && !vulnAuditError && (
              <div className="text-xs text-neutral-500 py-8 text-center border border-dashed border-[#333] rounded-lg">
                No audit yet — click <span className="text-white font-medium">Run Audit</span> to scan dependencies.
              </div>
            )}

            {!loadingVulnAudit && vulnAudit && (
              <>
                <div className="flex items-center gap-6 text-xs text-neutral-400 border border-[#2a2a2a] rounded-lg px-4 py-3 bg-neutral-950/40">
                  <span>Status: <span className={vulnAudit.status === 'completed' ? 'text-green-400' : vulnAudit.status === 'failed' ? 'text-red-400' : 'text-yellow-400'}>{vulnAudit.status}</span></span>
                  <span>Vulnerabilities found: <span className="text-white font-semibold">{vulnAudit.vuln_count}</span></span>
                  {vulnAudit.finished_at && (
                    <span>Scanned: <span className="text-neutral-300">{new Date(vulnAudit.finished_at).toLocaleString()}</span></span>
                  )}
                </div>

                {vulnAudit.error && (
                  <div className="text-xs text-red-300 p-3 bg-red-950/30 border border-red-800 rounded">
                    Error: {vulnAudit.error}
                  </div>
                )}

                {vulnAudit.vulns.length > 0 ? (
                  <div className="border border-[#2a2a2a] rounded-lg overflow-hidden">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="border-b border-[#2a2a2a] bg-neutral-950/60">
                          <th className="text-left px-4 py-2.5 text-neutral-400 font-medium">Package</th>
                          <th className="text-left px-4 py-2.5 text-neutral-400 font-medium">Ecosystem</th>
                          <th className="text-left px-4 py-2.5 text-neutral-400 font-medium">Installed</th>
                          <th className="text-left px-4 py-2.5 text-neutral-400 font-medium">Fix available</th>
                          <th className="text-left px-4 py-2.5 text-neutral-400 font-medium">Severity</th>
                          <th className="text-left px-4 py-2.5 text-neutral-400 font-medium">Advisory</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#1e1e1e]">
                        {vulnAudit.vulns
                          .slice()
                          .sort((a, b) => {
                            const order = { CRITICAL: 0, HIGH: 1, MEDIUM: 2, LOW: 3, UNKNOWN: 4 }
                            return (order[a.severity] ?? 4) - (order[b.severity] ?? 4)
                          })
                          .map((v: VulnerabilityOut) => (
                            <tr key={v.id} className="hover:bg-neutral-900/40 transition-colors">
                              <td className="px-4 py-2.5 font-mono text-neutral-200">{v.package_name}</td>
                              <td className="px-4 py-2.5 text-neutral-400">{v.ecosystem}</td>
                              <td className="px-4 py-2.5 font-mono text-neutral-400">{v.installed_version ?? '—'}</td>
                              <td className="px-4 py-2.5 font-mono">
                                {v.fixed_version
                                  ? <span className="text-green-400">{v.fixed_version}</span>
                                  : <span className="text-neutral-600">—</span>}
                              </td>
                              <td className="px-4 py-2.5">
                                <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase ${
                                  v.severity === 'CRITICAL' ? 'bg-red-950/60 text-red-300 border border-red-800'
                                  : v.severity === 'HIGH' ? 'bg-orange-950/60 text-orange-300 border border-orange-800'
                                  : v.severity === 'MEDIUM' ? 'bg-yellow-950/60 text-yellow-300 border border-yellow-800'
                                  : v.severity === 'UNKNOWN' ? 'bg-neutral-900 text-neutral-300 border border-neutral-700'
                                  : 'bg-blue-950/60 text-blue-300 border border-blue-800'
                                }`}>
                                  {v.severity}
                                </span>
                              </td>
                              <td className="px-4 py-2.5">
                                <a
                                  href={`https://osv.dev/vulnerability/${v.osv_id}`}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="font-mono text-neutral-400 hover:text-white underline underline-offset-2"
                                  title={v.summary}
                                >
                                  {v.osv_id}
                                </a>
                              </td>
                            </tr>
                          ))}
                      </tbody>
                    </table>
                  </div>
                ) : vulnAudit.status !== 'completed' || vulnAudit.error ? (
                  <p className="text-sm text-amber-300">Audit incomplete. Some dependencies may be unchecked.</p>
                ) : (
                  <div className="text-xs text-green-400 py-6 text-center border border-dashed border-green-900/50 rounded-lg bg-green-950/10">
                    ✓ No known vulnerabilities found in this snapshot's dependencies.
                  </div>
                )}
              </>
            )}
          </section>
        )}

        {/* Static Analysis Findings Tab */}
        {activeTab === 'findings' && (
          <section className="space-y-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <h2 className="text-base font-semibold tracking-tight text-white flex items-center gap-2">
                  <Code2 className="w-4 h-4 text-sky-400" />
                  Static Code Analysis
                </h2>
                <p className="text-xs text-neutral-400 mt-0.5">
                  AST and syntax inspection of project source files for syntax errors, undeclared variables, and code flaws.
                </p>
              </div>
              <button
                onClick={handleRunScan}
                disabled={runningScan || !snapshot}
                className="btn-outline text-xs px-3 py-1.5 flex items-center gap-1.5 hover:bg-neutral-900 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                title={!snapshot ? 'Upload a snapshot with npx triage push first' : undefined}
              >
                <RefreshCw className={`w-3.5 h-3.5 ${runningScan ? 'animate-spin' : ''}`} />
                {runningScan ? 'Analyzing…' : 'Run Scan'}
              </button>
            </div>

            {scanError && (
              <div className="p-3 bg-red-950/40 border border-red-800 text-red-300 text-xs rounded">
                {scanError}
              </div>
            )}

            {loadingScan && (
              <div className="text-xs text-neutral-500 py-8 text-center">Loading scan findings…</div>
            )}

            {!loadingScan && !latestScan && !scanError && (
              <div className="text-xs text-neutral-500 py-8 text-center border border-dashed border-[#333] rounded-lg">
                No static analysis scans yet. Click <span className="text-white font-medium">Run Scan</span> to inspect the code.
              </div>
            )}

            {!loadingScan && latestScan && (
              <>
                <div className="flex flex-wrap items-center gap-6 text-xs text-neutral-400 border border-[#2a2a2a] rounded-lg px-4 py-3 bg-neutral-950/40">
                  <span>Status: <span className={latestScan.status === 'completed' ? 'text-green-400 font-medium' : latestScan.status === 'failed' ? 'text-red-400 font-medium' : 'text-yellow-400 font-medium'}>{latestScan.status}</span></span>
                  <span>Files analyzed: <span className="text-white font-semibold">{latestScan.files_analyzed}</span></span>
                  <span>Total findings: <span className="text-white font-semibold">{latestScan.finding_count}</span></span>
                  {latestScan.finished_at && (
                    <span>Last run: <span className="text-neutral-300">{new Date(latestScan.finished_at).toLocaleString()}</span></span>
                  )}
                </div>

                {latestScan.error && (
                  <div className="text-xs text-red-300 p-3 bg-red-950/30 border border-red-800 rounded">
                    Analysis Error: {latestScan.error}
                  </div>
                )}

                {/* Filter Controls */}
                <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
                  <div className="flex items-center gap-2">
                    <span className="text-neutral-400">Severity:</span>
                    <select
                      value={findingSeverityFilter}
                      onChange={(e) => setFindingSeverityFilter(e.target.value)}
                      className="bg-neutral-950 border border-[#333] rounded px-2 py-1 text-white text-xs focus:outline-none focus:border-neutral-500"
                    >
                      <option value="all">All Severities</option>
                      <option value="error">Error</option>
                      <option value="warning">Warning</option>
                    </select>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-neutral-400">Type:</span>
                    <select
                      value={findingTypeFilter}
                      onChange={(e) => setFindingTypeFilter(e.target.value)}
                      className="bg-neutral-950 border border-[#333] rounded px-2 py-1 text-white text-xs focus:outline-none focus:border-neutral-500"
                    >
                      <option value="all">All Types</option>
                      <option value="syntax">Syntax</option>
                      <option value="lint">Lint</option>
                    </select>
                  </div>
                </div>

                {/* Findings List */}
                {findings
                  .filter((f) => (findingSeverityFilter === 'all' ? true : f.severity === findingSeverityFilter))
                  .filter((f) => (findingTypeFilter === 'all' ? true : f.type === findingTypeFilter))
                  .length > 0 ? (
                  <div className="space-y-3">
                    {findings
                      .filter((f) => (findingSeverityFilter === 'all' ? true : f.severity === findingSeverityFilter))
                      .filter((f) => (findingTypeFilter === 'all' ? true : f.type === findingTypeFilter))
                      .map((f) => (
                        <div
                          key={f.id}
                          className="border border-[#2a2a2a] bg-neutral-950/70 rounded-lg p-4 space-y-2 hover:border-[#3a3a3a] transition-colors"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                            <div className="flex items-center gap-2 font-mono">
                              <span
                                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase ${
                                  f.severity === 'error'
                                    ? 'bg-rose-950/60 text-rose-300 border border-rose-800'
                                    : 'bg-amber-950/60 text-amber-300 border border-amber-800'
                                }`}
                              >
                                {f.severity}
                              </span>
                              <span className="text-neutral-300 font-semibold">{f.file}</span>
                              <span className="text-neutral-500">:{f.line}:{f.column}</span>
                            </div>
                            <span className="text-[11px] font-mono text-neutral-400 bg-neutral-900 border border-[#333] px-2 py-0.5 rounded">
                              {f.rule}
                            </span>
                          </div>

                          <p className="text-xs text-neutral-200">{f.message}</p>

                          {f.snippet && (
                            <pre className="p-2.5 rounded bg-black/80 border border-[#222] text-[11px] font-mono text-neutral-300 overflow-x-auto leading-relaxed whitespace-pre-wrap">
                              {f.snippet}
                            </pre>
                          )}

                          <div className="pt-2 flex items-center justify-end">
                            <button
                              onClick={() => handleTriggerFindingRepair(f.id)}
                              disabled={runningFindingRepairId === f.id || !snapshot}
                              className="bg-emerald-500 text-black hover:bg-emerald-400 disabled:opacity-50 disabled:cursor-not-allowed text-[11px] font-semibold px-2.5 py-1 rounded flex items-center gap-1.5 cursor-pointer"
                            >
                              <RefreshCw className={`w-3 h-3 ${runningFindingRepairId === f.id ? 'animate-spin' : ''}`} />
                              {runningFindingRepairId === f.id ? 'Generating & Checking…' : 'Generate AI Fix'}
                            </button>
                          </div>

                          {findingRepairErrors[f.id] && (
                            <div className="p-2 bg-red-950/40 border border-red-800 text-red-300 text-xs rounded">
                              {findingRepairErrors[f.id]}
                            </div>
                          )}

                          {findingRepairs[f.id] && (() => {
                            const rep = findingRepairs[f.id]
                            const { startLine, endLine, cleanCode } = replacement(rep.diff || '') ?? {}

                            return (
                              <div className="mt-2 border border-[#262626] bg-black/70 rounded-lg p-3 space-y-2.5 text-xs">
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex items-center gap-2">
                                    <RepairStatus status={rep.status} />
                                    <span className="text-neutral-400 font-mono text-[11px]">
                                      Attempts: {rep.attempts}/3
                                    </span>
                                    {startLine && (
                                      <span className="px-2 py-0.5 rounded bg-sky-950/50 border border-sky-800/70 text-sky-300 font-mono text-[10px]">
                                        Replace lines {startLine}{endLine && endLine !== startLine ? `–${endLine}` : ''} in {rep.patched_file}
                                      </span>
                                    )}
                                  </div>
                                  {rep.diff && (
                                    <button
                                      onClick={() => {
                                        copyText(cleanCode ?? rep.diff ?? '')
                                        setCopiedFindingCleanId(f.id)
                                        setTimeout(() => setCopiedFindingCleanId(null), 2000)
                                      }}
                                      className="bg-emerald-500/20 text-emerald-300 border border-emerald-700/60 hover:bg-emerald-500/30 text-[11px] px-2.5 py-1 rounded flex items-center gap-1.5 cursor-pointer"
                                    >
                                      {copiedFindingCleanId === f.id ? (
                                        <>
                                          <Check className="w-3 h-3 text-emerald-400" />
                                          Copied!
                                        </>
                                      ) : (
                                        <>
                                          <Copy className="w-3 h-3" />
                                          {cleanCode ? 'Copy Clean Code' : 'Copy Diff'}
                                        </>
                                      )}
                                    </button>
                                  )}
                                </div>

                                {rep.error && <p className="text-rose-300">{rep.error}</p>}
                                {rep.root_cause && (
                                  <div className="text-neutral-200 leading-relaxed">
                                    <span className="text-neutral-400 font-semibold">Root Cause: </span>
                                    {rep.root_cause}
                                  </div>
                                )}

                                {rep.diff && (
                                  <pre className="p-2.5 rounded bg-[#070707] border border-[#222] font-mono text-[11px] text-emerald-200 overflow-x-auto leading-relaxed select-all">
                                    {rep.diff}
                                  </pre>
                                )}

                                {rep.verification_logs && (
                                  <div className="text-[11px] font-mono text-neutral-400 bg-neutral-950 border border-[#222] rounded p-2">
                                    {rep.verification_logs}
                                  </div>
                                )}
                              </div>
                            )
                          })()}
                        </div>
                      ))}
                  </div>
                ) : (
                  <div className="text-xs text-neutral-400 py-6 text-center border border-dashed border-[#333] rounded-lg">
                    {latestScan.status !== 'completed' ? 'Analysis incomplete.' : findings.length === 0
                      ? '✓ No static analysis findings detected in this snapshot!'
                      : 'No findings match the selected filters.'}
                  </div>
                )}
              </>
            )}
          </section>
        )}

        {/* API Keys Tab */}
        {activeTab === 'apikeys' && (          <section className="space-y-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <h2 className="text-base font-semibold tracking-tight text-white flex items-center gap-2">
                  <Key className="w-4 h-4 text-neutral-400" />
                  API Keys
                </h2>
                <p className="text-xs text-neutral-400 mt-0.5">
                  SDKs use telemetry keys. Keep upload keys private in your CLI or CI environment. Five active keys per project.
                </p>
              </div>
              <select aria-label="Key purpose" className="bg-black border border-neutral-700 text-xs p-2"
                value={keyScope} onChange={e => setKeyScope(e.target.value as ApiKeyItem["scope"])}>
                <option value="telemetry">Telemetry only</option>
                <option value="upload">Snapshot upload only</option>
              </select>
              <button
                id="create-api-key-btn"
                onClick={handleCreateApiKey}
                disabled={creatingKey || !selectedProject}
                className="btn-primary text-xs flex items-center gap-1.5 shadow-sm disabled:opacity-50 cursor-pointer"
              >
                {creatingKey ? (
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Plus className="w-3.5 h-3.5" />
                )}
                Create API Key
              </button>
            </div>

            {/* Keys List */}
            <div className="border border-[#262626] bg-[#0c0c0c] rounded-lg overflow-hidden shadow-sm">
              {loadingKeys ? (
                <div className="p-8 text-center text-xs text-neutral-500 flex items-center justify-center gap-2">
                  <RefreshCw className="w-4 h-4 animate-spin text-neutral-400" />
                  Loading credentials...
                </div>
              ) : apiKeys.length === 0 ? (
                <div className="p-10 text-center space-y-3">
                  <div className="w-10 h-10 rounded-full bg-neutral-900 border border-[#222] mx-auto flex items-center justify-center">
                    <Key className="w-5 h-5 text-neutral-500" />
                  </div>
                  <div className="space-y-1">
                    <p className="text-sm font-medium text-neutral-300">No API keys yet</p>
                    <p className="text-xs text-neutral-500 max-w-sm mx-auto">
                      Use a telemetry key in your application. Keep upload keys out of browser code.
                    </p>
                  </div>
                  {selectedProject && (
                    <button
                      onClick={handleCreateApiKey}
                      className="btn-outline text-xs inline-flex items-center gap-1.5 mt-2"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      Generate First Key
                    </button>
                  )}
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead>
                      <tr className="border-b border-[#222222] bg-[#111111]/80 text-neutral-400">
                        <th className="py-3 px-4 font-medium">Key Prefix</th>
                        <th className="py-3 px-4 font-medium">Created</th>
                        <th className="py-3 px-4 font-medium">Last Used</th>
                        <th className="py-3 px-4 font-medium">Status</th>
                        <th className="py-3 px-4 font-medium text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#1c1c1c]">
                      {apiKeys.map((key) => {
                        const isRevoked = Boolean(key.revoked_at)
                        return (
                          <tr key={key.id} className="hover:bg-neutral-900/40 transition-colors">
                            <td className="py-3.5 px-4 font-mono font-medium text-neutral-200">
                              <span className="bg-neutral-900 px-2 py-0.5 rounded border border-[#2a2a2a]">
                                {key.prefix}... · {key.scope}
                              </span>
                            </td>
                            <td className="py-3.5 px-4 text-neutral-400">
                              {new Date(key.created_at).toLocaleDateString(undefined, {
                                month: 'short',
                                day: 'numeric',
                                year: 'numeric',
                              })}
                            </td>
                            <td className="py-3.5 px-4 text-neutral-400">
                              {key.last_used_at ? (
                                new Date(key.last_used_at).toLocaleDateString(undefined, {
                                  month: 'short',
                                  day: 'numeric',
                                  hour: '2-digit',
                                  minute: '2-digit',
                                })
                              ) : (
                                <span className="text-neutral-600">Never</span>
                              )}
                            </td>
                            <td className="py-3.5 px-4">
                              {isRevoked ? (
                                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] bg-red-950/60 text-red-400 border border-red-900/50">
                                  <span className="w-1.5 h-1.5 rounded-full bg-red-500" />
                                  Revoked
                                </span>
                              ) : (
                                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] bg-emerald-950/60 text-emerald-400 border border-emerald-900/50">
                                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                                  Active
                                </span>
                              )}
                            </td>
                            <td className="py-3.5 px-4 text-right">
                              {!isRevoked && (
                                <button
                                  onClick={() => handleRevokeKey(key.id)}
                                  disabled={revokingId === key.id}
                                  className="text-neutral-400 hover:text-red-400 transition-colors inline-flex items-center gap-1 p-1 rounded hover:bg-neutral-800 disabled:opacity-50"
                                  title="Revoke API Key"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                  <span className="text-[11px]">Revoke</span>
                                </button>
                              )}
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </section>
        )}

        {/* Integration Guide Box (only relevant next to the API keys) */}
        {activeTab === 'apikeys' && (
          <section className="border border-[#222222] bg-[#0a0a0a] rounded-lg p-5 space-y-3">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-neutral-400">
              <Terminal className="w-4 h-4 text-neutral-300" />
              Quick Setup
            </div>
            <p className="text-xs text-neutral-400 leading-relaxed">
              Configure your environment with your generated key to begin capturing crashes:
            </p>
            <div className="bg-black border border-[#222] p-3 rounded font-mono text-xs text-neutral-300 select-all">
              TRIAGE_API_KEY=tk_live_...
            </div>
          </section>
        )}
      </main>

      {/* New Project Modal */}
      {showNewProjectModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-sm animate-fade-in">
          <div className="bg-[#0f0f0f] border border-[#333333] max-w-md w-full p-6 rounded-xl shadow-2xl space-y-4">
            <div className="flex items-center gap-2.5">
              <FolderPlus className="w-5 h-5 text-white" />
              <h3 className="text-base font-semibold text-white">Create New Project</h3>
            </div>
            <form onSubmit={handleCreateProject} className="space-y-4">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-neutral-400">Project Name</label>
                <input
                  type="text"
                  required
                  placeholder="e.g. backend-api, web-app"
                  value={newProjectName}
                  onChange={(e) => setNewProjectName(e.target.value)}
                  className="input-field rounded-md"
                  autoFocus
                />
              </div>
              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowNewProjectModal(false)}
                  className="btn-outline text-xs px-3 py-1.5"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creatingProject || !newProjectName.trim()}
                  className="btn-primary text-xs px-4 py-1.5 disabled:opacity-50"
                >
                  {creatingProject ? 'Creating...' : 'Create Project'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Secret Key Modal */}
      {createdKeyData && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-sm animate-fade-in">
          <div className="bg-[#0f0f0f] border border-[#333333] max-w-lg w-full p-6 rounded-xl shadow-2xl space-y-5 animate-scale-up">
            <div className="flex items-start gap-3">
              <div className="p-2.5 rounded-full bg-neutral-900 border border-[#333] text-white">
                <Shield className="w-5 h-5 text-emerald-400" />
              </div>
              <div className="space-y-1">
                <h3 className="text-base font-semibold text-white">Save your {createdKeyData.scope} key</h3>
                <p className="text-xs text-neutral-400">
                  Your new API key has been created for project <span className="text-white font-medium">{selectedProject?.name}</span>.
                </p>
              </div>
            </div>

            <div className="p-3 bg-amber-950/40 border border-amber-800/60 rounded-md flex items-start gap-2.5 text-amber-200">
              <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
              <div className="text-xs space-y-0.5 leading-relaxed">
                <span className="font-semibold block">You won't see this again!</span>
                <span>Make sure to copy your API key now. We do not store the unhashed key and cannot recover it later.</span>
              </div>
            </div>

            <div className="space-y-2">
              <label className="text-[11px] uppercase tracking-wider text-neutral-400 font-mono">
                Environment Variable
              </label>
              <div className="flex items-center gap-2 bg-black border border-[#333333] p-2.5 rounded-lg group focus-within:border-white transition-colors">
                <input
                  type="text"
                  readOnly
                  value={`${createdKeyData.scope === 'upload' ? 'TRIAGE_UPLOAD_KEY' : 'TRIAGE_API_KEY'}=${createdKeyData.raw_key}`}
                  className="bg-transparent font-mono text-xs text-neutral-200 w-full focus:outline-none select-all"
                  id="api-key-display-input"
                />
                <button
                  id="copy-key-btn"
                  onClick={handleCopyKey}
                  className="px-3 py-1 bg-white text-black text-xs font-semibold rounded hover:bg-neutral-200 transition-colors flex items-center gap-1.5 shrink-0 cursor-pointer"
                >
                  {copied ? (
                    <>
                      <Check className="w-3.5 h-3.5 text-black" />
                      Copied!
                    </>
                  ) : (
                    <>
                      <Copy className="w-3.5 h-3.5" />
                      Copy
                    </>
                  )}
                </button>
              </div>
            </div>

            <div className="pt-2 flex justify-end">
              <button
                id="close-modal-btn"
                onClick={() => setCreatedKeyData(null)}
                className="btn-outline text-xs px-4 py-2 hover:bg-neutral-900"
              >
                I have saved my key
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Incident Context & AST Slice Modal */}
      {showContextModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[#0d0d0d] border border-[#333] rounded-xl max-w-3xl w-full max-h-[85vh] flex flex-col overflow-hidden shadow-2xl">
            <div className="px-5 py-4 border-b border-[#222] flex items-center justify-between">
              <div className="flex items-center gap-2.5 min-w-0">
                <Bug className="w-4 h-4 text-rose-400 shrink-0" />
                <h3 className="text-sm font-semibold text-white truncate">
                  {selectedIncidentContext
                    ? `${selectedIncidentContext.incident.name}: ${selectedIncidentContext.incident.message}`
                    : 'Incident Context & AST Slice'}
                </h3>
              </div>
              <button
                onClick={() => setShowContextModal(false)}
                className="text-neutral-400 hover:text-white p-1 rounded cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-5 text-xs">
              {loadingIncidentContext && (
                <div className="py-12 text-center text-neutral-400 flex items-center justify-center gap-2">
                  <RefreshCw className="w-4 h-4 animate-spin" />
                  Correlating runtime trace with snapshot AST...
                </div>
              )}

              {incidentContextError && (
                <div className="p-3 bg-red-950/40 border border-red-800 text-red-300 rounded">
                  {incidentContextError}
                </div>
              )}

              {!loadingIncidentContext && selectedIncidentContext && (
                <>
                  <label className="grid gap-2 text-xs text-neutral-300">
                    Incident release {selectedIncidentContext.incident.release ?? 'unknown'} · Snapshot match {selectedIncidentContext.snapshot_match}
                    <select className="input-field min-w-0" disabled={runningRepair || !snapshotOptions}
                      value={selectedIncidentContext.snapshot_match === 'manual' ? selectedIncidentContext.snapshot_id ?? '' : ''}
                      onChange={e => handleInspectIncident(selectedIncidentContext.incident.id, e.target.value || undefined)}>
                      <option value="">Automatic release match {selectedIncidentContext.snapshot_match === 'release' && selectedIncidentContext.snapshot_id}</option>
                      {snapshotOptions?.map(option => (
                        <option key={option.id} value={option.id} disabled={!option.available}>
                          {option.release || 'No release'} · {new Date(option.created_at).toLocaleString()} · {option.id.slice(0, 8)}{option.available ? '' : ' (unavailable)'}
                        </option>
                      ))}
                    </select>
                    {!snapshotOptions && <span role="alert">Snapshot list unavailable. Reopen this incident to retry.</span>}
                    {!selectedIncidentContext.snapshot_id && <span className="text-amber-300">Choose the snapshot that corresponds to this deployment before generating a repair.</span>}
                  </label>

                  {/* Location & Enclosing Symbol */}
                  <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono bg-black/60 border border-[#222] rounded-lg px-3.5 py-2.5">
                    <span className="text-neutral-400">
                      File:{' '}
                      <span className="text-white font-semibold">
                        {selectedIncidentContext.matched_file || selectedIncidentContext.incident.file || 'Unknown'}
                      </span>
                      {selectedIncidentContext.incident.line ? `:${selectedIncidentContext.incident.line}` : ''}
                    </span>
                    {selectedIncidentContext.enclosing_symbol && (
                      <span className="px-2 py-0.5 rounded bg-sky-950/50 border border-sky-800 text-sky-300">
                        Symbol: {selectedIncidentContext.enclosing_symbol}
                      </span>
                    )}
                    {selectedIncidentContext.start_line && selectedIncidentContext.end_line && (
                      <span className="text-neutral-500">
                        (lines {selectedIncidentContext.start_line}–{selectedIncidentContext.end_line})
                      </span>
                    )}
                  </div>

                  {/* Correlated Static Findings */}
                  {selectedIncidentContext.correlated_findings.length > 0 && (
                    <div className="space-y-2">
                      <div className="text-[11px] uppercase tracking-wider text-amber-400 font-semibold">
                        Correlated Static Analysis Findings ({selectedIncidentContext.correlated_findings.length})
                      </div>
                      <div className="space-y-2">
                        {selectedIncidentContext.correlated_findings.map((f) => (
                          <div key={f.id} className="p-3 rounded-lg bg-amber-950/20 border border-amber-800/60 space-y-1">
                            <div className="flex items-center justify-between font-mono">
                              <span className="text-amber-300 font-semibold">{f.rule}</span>
                              <span className="text-neutral-400">line {f.line}:{f.column}</span>
                            </div>
                            <p className="text-neutral-200">{f.message}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* AST Code Slice */}
                  <div className="space-y-2">
                    <div className="text-[11px] uppercase tracking-wider text-neutral-400 font-semibold">
                      AST-Scoped Code Slice
                    </div>
                    {selectedIncidentContext.code_slice ? (
                      <pre className="p-3.5 rounded-lg bg-black border border-[#222] font-mono text-[11px] text-neutral-200 overflow-x-auto leading-relaxed">
                        {selectedIncidentContext.code_slice}
                      </pre>
                    ) : (
                      <div className="p-4 rounded-lg border border-dashed border-[#333] text-neutral-500 text-center">
                        No matching source available. Push your codebase with <code className="text-neutral-300">npx triage push</code>.
                      </div>
                    )}
                  </div>

                  {/* Imports */}
                  {selectedIncidentContext.imports.length > 0 && (
                    <div className="space-y-2">
                      <div className="text-[11px] uppercase tracking-wider text-neutral-400 font-semibold">
                        File Imports ({selectedIncidentContext.imports.length})
                      </div>
                      <pre className="p-3 rounded-lg bg-black/60 border border-[#222] font-mono text-[11px] text-neutral-400 overflow-x-auto leading-relaxed">
                        {selectedIncidentContext.imports.join('\n')}
                      </pre>
                    </div>
                  )}

                  {/* Related Project Docs (RAG) */}
                  {selectedIncidentContext.related_docs && selectedIncidentContext.related_docs.length > 0 && (
                    <div className="space-y-2">
                      <div className="text-[11px] uppercase tracking-wider text-violet-400 font-semibold">
                        Related Project Docs ({selectedIncidentContext.related_docs.length})
                      </div>
                      <div className="space-y-2">
                        {selectedIncidentContext.related_docs.map((doc) => (
                          <div key={doc.id} className="p-3 rounded-lg bg-violet-950/20 border border-violet-800/50 space-y-1">
                            <div className="flex items-center justify-between font-mono text-[11px]">
                              <span className="text-violet-300 font-semibold">{doc.source_file}</span>
                              <span className="text-neutral-400">similarity: {(doc.score * 100).toFixed(1)}%</span>
                            </div>
                            <p className="text-neutral-300 whitespace-pre-wrap leading-relaxed">{doc.content}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Raw Stack Trace */}
                  <div className="space-y-2">
                    <div className="text-[11px] uppercase tracking-wider text-neutral-400 font-semibold">
                      Stack Trace
                    </div>
                    <pre className="p-3 rounded-lg bg-black/60 border border-[#222] font-mono text-[11px] text-neutral-400 overflow-x-auto whitespace-pre-wrap leading-relaxed max-h-40">
                      {selectedIncidentContext.stack}
                    </pre>
                  </div>

                  {/* AI repair proposal */}
                  <div className="pt-3 border-t border-[#222] space-y-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-[11px] uppercase tracking-wider text-emerald-400 font-semibold">
                          AI repair proposal
                        </div>
                        <p className="text-[11px] text-neutral-500 mt-0.5">
                          Uses code and related docs to propose a patch. Static checks only. Run your tests before applying.
                        </p>
                      </div>
                      <button
                        onClick={handleTriggerRepair}
                        disabled={runningRepair || !selectedIncidentContext.snapshot_id || !selectedIncidentContext.matched_file}
                        className="bg-emerald-500 text-black hover:bg-emerald-400 disabled:opacity-50 disabled:cursor-not-allowed text-xs font-semibold px-3 py-1.5 rounded flex items-center gap-1.5 cursor-pointer"
                      >
                        <RefreshCw className={`w-3.5 h-3.5 ${runningRepair ? 'animate-spin' : ''}`} />
                        {runningRepair ? 'Generating & Checking…' : 'Generate AI Fix'}
                      </button>
                    </div>

                    {repairError && (
                      <div className="p-2.5 bg-red-950/40 border border-red-800 text-red-300 rounded">
                        {repairError}
                      </div>
                    )}

                    {repairAttempt && (
                      <div className="border border-[#262626] bg-black/70 rounded-lg p-3.5 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <RepairStatus status={repairAttempt.status} />
                            <span className="text-neutral-400 font-mono text-[11px]">
                              Attempts: {repairAttempt.attempts}/3
                            </span>
                          </div>
                          {repairAttempt.patched_file && (
                            <span className="font-mono text-[11px] text-neutral-300">
                              {repairAttempt.patched_file}
                            </span>
                          )}
                        </div>

                        {repairAttempt.root_cause && (
                          <div className="text-neutral-200 leading-relaxed">
                            <span className="text-neutral-400 font-semibold">Root Cause: </span>
                            {repairAttempt.root_cause}
                          </div>
                        )}

                        {repairAttempt.error && (
                          <div className="text-rose-300 text-[11px] font-mono">
                            {repairAttempt.error}
                          </div>
                        )}

                        {repairAttempt.diff && (() => {
                          const { startLine, endLine, cleanCode } = replacement(repairAttempt.diff || '') ?? {}

                          return (
                            <div className="space-y-1.5">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <div className="flex items-center gap-2">
                                  <span className="text-[10px] uppercase tracking-wider text-neutral-500 font-semibold">
                                    Proposed Diff
                                  </span>
                                  {startLine && (
                                    <span className="px-2 py-0.5 rounded bg-sky-950/50 border border-sky-800/70 text-sky-300 font-mono text-[10px]">
                                      Replace lines {startLine}{endLine && endLine !== startLine ? `–${endLine}` : ''} in {repairAttempt.patched_file}
                                    </span>
                                  )}
                                </div>
                                <div className="flex items-center gap-2">
                                  {cleanCode && (
                                    <button
                                      onClick={() => {
                                        copyText(cleanCode)
                                        setCopiedCleanCode(true)
                                        setTimeout(() => setCopiedCleanCode(false), 2000)
                                      }}
                                      className="bg-emerald-500/20 text-emerald-300 border border-emerald-700/60 hover:bg-emerald-500/30 text-[11px] px-2.5 py-1 rounded flex items-center gap-1.5 cursor-pointer"
                                    >
                                      {copiedCleanCode ? (
                                        <>
                                          <Check className="w-3 h-3 text-emerald-400" />
                                          Copied Code!
                                        </>
                                      ) : (
                                        <>
                                          <Copy className="w-3 h-3" />
                                          Copy Clean Code
                                        </>
                                      )}
                                    </button>
                                  )}
                                  <button
                                    onClick={() => {
                                      copyText(repairAttempt.diff || '')
                                      setCopiedDiff(true)
                                      setTimeout(() => setCopiedDiff(false), 2000)
                                    }}
                                    className="btn-outline text-[11px] px-2.5 py-1 flex items-center gap-1.5 hover:bg-neutral-900 cursor-pointer"
                                  >
                                    {copiedDiff ? (
                                      <>
                                        <Check className="w-3 h-3 text-emerald-400" />
                                        Copied!
                                      </>
                                    ) : (
                                      <>
                                        <Copy className="w-3 h-3" />
                                        Copy Diff
                                      </>
                                    )}
                                  </button>
                                </div>
                              </div>
                              <pre className="p-3 rounded bg-[#070707] border border-[#222] font-mono text-[11px] text-emerald-200 overflow-x-auto leading-relaxed select-all">
                                {repairAttempt.diff}
                              </pre>
                            </div>
                          )
                        })()}

                        {repairAttempt.verification_logs && (
                          <div className="text-[11px] font-mono text-neutral-400 bg-neutral-950 border border-[#222] rounded p-2">
                            {repairAttempt.verification_logs}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
