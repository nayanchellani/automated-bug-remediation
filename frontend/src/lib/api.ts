import axios from 'axios'

export const API_BASE_URL: string = (
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
).replace(/\/$/, '')

const api = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
})

let _accessToken: string | null = null

export function setApiToken(token: string | null) {
  _accessToken = token
}

api.interceptors.request.use((config) => {
  if (_accessToken) {
    config.headers['Authorization'] = `Bearer ${_accessToken}`
  }
  return config
})

// Single-flight refresh: concurrent 401s share one /auth/refresh call
let refreshPromise: Promise<string> | null = null

function refreshAccessToken(): Promise<string> {
  if (!refreshPromise) {
    refreshPromise = api
      .post<TokenResponse>('/auth/refresh')
      .then(({ data }) => {
        setApiToken(data.access_token)
        return data.access_token
      })
      .finally(() => {
        refreshPromise = null
      })
  }
  return refreshPromise
}

api.interceptors.response.use(
  (res) => res,
  async (error) => {
    const original = error.config
    // Network errors / cancelled requests may carry no config: nothing to retry
    if (!original) return Promise.reject(error)

    // Only attempt refresh if this was NOT already an auth endpoint (to prevent refresh loops)
    const isAuthEndpoint = original.url?.includes('/auth/')
    if (error.response?.status === 401 && !original._retry && !isAuthEndpoint) {
      original._retry = true
      try {
        const token = await refreshAccessToken()
        original.headers['Authorization'] = `Bearer ${token}`
        return api(original)
      } catch {
        setApiToken(null)
        if (window.location.pathname !== '/login' && window.location.pathname !== '/signup') {
          window.location.href = '/login'
        }
      }
    }
    return Promise.reject(error)
  }
)

export interface RegisterPayload {
  email: string
  password: string
}

export interface LoginPayload {
  email: string
  password: string
}

export interface TokenResponse {
  access_token: string
  token_type: string
}

export interface UserOut {
  id: number
  email: string
}

export const authApi = {
  register: (payload: RegisterPayload) =>
    api.post<UserOut>('/auth/register', payload),

  login: (payload: LoginPayload) =>
    api.post<TokenResponse>('/auth/login', payload),

  logout: () =>
    api.post('/auth/logout'),

  refresh: () =>
    api.post<TokenResponse>('/auth/refresh'),
}

export interface Project {
  id: number
  name: string
  user_id: number
  created_at: string
}

export interface ApiKeyItem {
  id: number
  project_id: number
  prefix: string
  scope: 'telemetry' | 'upload'
  created_at: string
  last_used_at: string | null
  revoked_at: string | null
}

export interface ApiKeyCreatedResponse {
  id: number
  project_id: number
  prefix: string
  scope: 'telemetry' | 'upload'
  raw_key: string
  created_at: string
}

export interface Incident {
  id: number
  name: string
  message: string
  file: string | null
  line: number | null
  count: number
  release: string | null
  first_seen: string
  last_seen: string
}

export interface SnapshotFile {
  path: string
  size: number
}

export interface Snapshot {
  id: string
  project_id: number
  created_at: string
  sha256: string
  file_count: number
  total_bytes: number
  tree: SnapshotFile[]
}

export interface Dependency {
  id: string
  snapshot_id: string
  ecosystem: string
  name: string
  version: string | null
  is_dev: boolean
  source_file: string
  kind: 'registry' | 'local'
}

export interface VulnerabilityOut {
  id: string
  audit_id: string
  osv_id: string
  package_name: string
  ecosystem: string
  installed_version: string | null
  fixed_version: string | null
  severity: 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW' | 'UNKNOWN'
  summary: string
}

export interface VulnAuditOut {
  id: string
  project_id: number
  snapshot_id: string
  status: 'running' | 'completed' | 'partial' | 'failed'
  started_at: string
  finished_at: string | null
  vuln_count: number
  error: string | null
  vulns: VulnerabilityOut[]
}

export interface FindingOut {
  id: string
  scan_id: string
  type: 'syntax' | 'lint' | 'security'
  severity: 'error' | 'warning'
  rule: string
  file: string
  line: number
  column: number
  message: string
  snippet: string
  source_tool: string
}

export interface ScanOut {
  id: string
  project_id: number
  snapshot_id: string
  status: 'running' | 'completed' | 'partial' | 'failed'
  started_at: string
  finished_at: string | null
  files_analyzed: number
  finding_count: number
  error: string | null
}

export interface OrchestratedScanOut {
  id: string
  project_id: number
  snapshot_id: string
  status: 'pending' | 'running' | 'completed' | 'partial' | 'failed'
  current_stage: string
  health_score: number | null
  vuln_audit_id: string | null
  scan_id: string | null
  total_findings: number
  started_at: string
  finished_at: string | null
  error: string | null
}

export interface OrchestrationEvent {
  event: string
  data: Record<string, any>
}

export interface RagStatusOut {
  enabled: boolean
  status: 'pending' | 'indexing' | 'ready' | 'failed' | 'skipped'
  reason: string | null
  indexed_chunks: number
  indexed_files: number
  snapshot_id: string | null
}

export interface RagSearchHitOut {
  id: string
  source_file: string
  chunk_index: number
  content: string
  score: number
}

export interface RagSearchOut {
  query: string
  results: RagSearchHitOut[]
}

export interface FixAttemptOut {
  id: string
  project_id: number
  incident_id: number | null
  finding_id: string | null
  snapshot_id: string | null
  status: 'pending' | 'generating' | 'verified' | 'static_passed' | 'unverified' | 'failed'
  attempts: number
  root_cause: string | null
  patched_file: string | null
  diff: string | null
  verification_logs: string | null
  error: string | null
  created_at: string
  finished_at: string | null
}

export interface IncidentContextOut {
  snapshot_match: 'release' | 'manual' | 'unmatched' | 'ambiguous' | 'unavailable'
  incident: Incident
  stack: string
  snapshot_id: string | null
  matched_file: string | null
  enclosing_symbol: string | null
  start_line: number | null
  end_line: number | null
  imports: string[]
  code_slice: string | null
  correlated_findings: FindingOut[]
  related_docs: RagSearchHitOut[]
}

export interface SnapshotOption extends Omit<Snapshot, 'tree'> {
  release: string | null
  available: boolean
}

export interface ModelSelection {
  auto_index: boolean
  chat_model: string
  embedding_model: string
}

export interface AiSettings extends ModelSelection {
  chat_models: Record<string, string[]>
  embedding_models: Record<string, string[]>
  keys: Record<string, { saved: boolean; available: boolean }>
  encryption_ready: boolean
}

export const projectApi = {
  getAi: (id: number, signal?: AbortSignal) => api.get<AiSettings>(`/projects/${id}/ai`, { signal }),
  updateAi: (id: number, models: ModelSelection) => api.put<AiSettings>(`/projects/${id}/ai`, models),
  saveKey: (id: number, provider: string, api_key: string) =>
    api.put<void>(`/projects/${id}/ai/keys/${encodeURIComponent(provider)}`, { api_key }),
  testKey: (id: number, provider: string) =>
    api.post<void>(`/projects/${id}/ai/keys/${encodeURIComponent(provider)}/test`),
  deleteKey: (id: number, provider: string) =>
    api.delete<void>(`/projects/${id}/ai/keys/${encodeURIComponent(provider)}`),
  listSnapshots: (id: number, signal?: AbortSignal) =>
    api.get<SnapshotOption[]>(`/projects/${id}/snapshots`, { signal }),
  list: () => api.get<Project[]>('/projects'),
  create: (name: string) => api.post<Project>('/projects', { name }),
  get: (id: number) => api.get<Project>(`/projects/${id}`),
  delete: (id: number) => api.delete<{ message: string; id: number }>(`/projects/${id}`),
  listApiKeys: (projectId: number, signal?: AbortSignal) =>
    api.get<ApiKeyItem[]>(`/projects/${projectId}/api-keys`, { signal }),
  createApiKey: (projectId: number, scope: ApiKeyItem["scope"]) => api.post<ApiKeyCreatedResponse>(`/projects/${projectId}/api-keys`, null, { params: { scope } }),
  revokeApiKey: (projectId: number, keyId: number) => api.delete<{ message: string; id: number }>(`/projects/${projectId}/api-keys/${keyId}`),
  listIncidents: (projectId: number, limit = 20, offset = 0, signal?: AbortSignal) =>
    api.get<Incident[]>(`/projects/${projectId}/incidents?limit=${limit}&offset=${offset}`, { signal }),
  getIncidentContext: (projectId: number, incidentId: number, snapshot_id?: string, signal?: AbortSignal) =>
    api.get<IncidentContextOut>(`/projects/${projectId}/incidents/${incidentId}/context`, { params: { snapshot_id }, signal }),
  getLatestSnapshot: (projectId: number, signal?: AbortSignal) =>
    api.get<Snapshot>(`/projects/${projectId}/snapshots/latest`, { signal }),
  getDependencies: (projectId: number, signal?: AbortSignal) =>
    api.get<Dependency[]>(`/projects/${projectId}/dependencies`, { signal }),
  runVulnAudit: (projectId: number) =>
    api.post<VulnAuditOut>(`/projects/${projectId}/vuln-audits`),
  getLatestVulnAudit: (projectId: number, signal?: AbortSignal) =>
    api.get<VulnAuditOut>(`/projects/${projectId}/vuln-audits/latest`, { signal }),
  runScan: (projectId: number) =>
    api.post<ScanOut>(`/projects/${projectId}/scans`),
  getLatestScan: (projectId: number, signal?: AbortSignal) =>
    api.get<ScanOut>(`/projects/${projectId}/scans/latest`, { signal }),
  listFindings: (projectId: number, severity?: string, type?: string, signal?: AbortSignal) => {
    const params = new URLSearchParams()
    if (severity) params.set('severity', severity)
    if (type) params.set('type', type)
    const qs = params.toString() ? `?${params.toString()}` : ''
    return api.get<FindingOut[]>(`/projects/${projectId}/findings${qs}`, { signal })
  },
  getLatestOrchestration: (projectId: number, signal?: AbortSignal) =>
    api.get<OrchestratedScanOut>(`/projects/${projectId}/orchestration/latest`, { signal }),
  getOrchestrationHistory: (projectId: number, signal?: AbortSignal) =>
    api.get<OrchestratedScanOut[]>(`/projects/${projectId}/orchestration/history`, { signal }),
  retryIndex: (projectId: number, snapshotId: string) =>
    api.post(`/projects/${projectId}/rag/retry`, null, { params: { snapshot_id: snapshotId } }),
  getRagStatus: (projectId: number, signal?: AbortSignal) =>
    api.get<RagStatusOut>(`/projects/${projectId}/rag/status`, { signal }),
  searchDocs: (projectId: number, snapshotId: string, q: string, signal?: AbortSignal) =>
    api.get<RagSearchOut>(`/projects/${projectId}/rag/search`, { params: { q, snapshot_id: snapshotId }, signal }),
  triggerRepair: (projectId: number, incidentId: number, snapshot_id: string, signal?: AbortSignal) =>
    api.post<FixAttemptOut>(`/projects/${projectId}/incidents/${incidentId}/repair`, null, { params: { snapshot_id }, signal }),
  listRepairs: (projectId: number, incidentId: number, signal?: AbortSignal) =>
    api.get<FixAttemptOut[]>(`/projects/${projectId}/incidents/${incidentId}/repairs`, { signal }),
  triggerFindingRepair: (projectId: number, findingId: string) =>
    api.post<FixAttemptOut>(`/projects/${projectId}/findings/${findingId}/repair`),
  listFindingRepairs: (projectId: number, findingId: string, signal?: AbortSignal) =>
    api.get<FixAttemptOut[]>(`/projects/${projectId}/findings/${findingId}/repairs`, { signal }),
}

export default api

