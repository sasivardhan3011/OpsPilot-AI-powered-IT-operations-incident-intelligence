import type {
  AiStatus,
  AiTestResult,
  AlertCorrelationReport,
  AlertRule,
  AnomalyEvent,
  AuditLogItem,
  BlastRadiusSummary,
  CollectorStatus,
  CopilotAskResponse,
  DashboardSummary,
  DeploymentEvent,
  DraftRunbook,
  HybridMatch,
  Incident,
  InvestigationRun,
  LogEntry,
  MaintenanceWindow,
  MetricPoint,
  MultimodalAnalysis,
  NotificationItem,
  PostmortemExport,
  RagStatus,
  Runbook,
  ServiceEdge,
  StructuredRCAReport,
  User,
  UserRole,
} from '../types'

const API_BASE = import.meta.env.VITE_API_URL || '/api/v1'

class ApiClient {
  private token: string | null = localStorage.getItem('opspilot_token')

  setToken(token: string | null) {
    this.token = token
    if (token) {
      localStorage.setItem('opspilot_token', token)
    } else {
      localStorage.removeItem('opspilot_token')
    }
  }

  getToken(): string | null {
    return this.token
  }

  private async request<T>(path: string, options: RequestInit = {}): Promise<T> {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...(options.headers as Record<string, string> | undefined),
    }
    if (this.token) {
      headers.Authorization = `Bearer ${this.token}`
    }
    const resp = await fetch(`${API_BASE}${path}`, { ...options, headers })
    if (!resp.ok) {
      let detail = `HTTP ${resp.status}`
      try {
        const body = await resp.json()
        detail = body.detail || detail
      } catch {
        // ignore parse failure
      }
      throw new Error(detail)
    }
    return resp.json() as Promise<T>
  }

  login(email: string, password: string) {
    return this.request<{ access_token: string; user: User }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    })
  }

  getMe() {
    return this.request<User>('/auth/me')
  }

  getUsers() {
    return this.request<User[]>('/auth/users')
  }

  updateUserRole(userId: number, role: UserRole, is_active?: boolean) {
    return this.request<User>(`/auth/users/${userId}`, {
      method: 'PATCH',
      body: JSON.stringify({ role, is_active }),
    })
  }

  getSummary() {
    return this.request<DashboardSummary>('/reports/summary')
  }

  getServices() {
    return this.request<string[]>('/telemetry/services')
  }

  getMetrics(service?: string, limit = 45) {
    const q = new URLSearchParams({ limit: String(limit) })
    if (service) q.set('service', service)
    return this.request<MetricPoint[]>(`/telemetry/metrics?${q.toString()}`)
  }

  getLogs(params: { service?: string; level?: string; search?: string; limit?: number } = {}) {
    const q = new URLSearchParams({ limit: String(params.limit || 80) })
    if (params.service) q.set('service', params.service)
    if (params.level) q.set('level', params.level)
    if (params.search) q.set('search', params.search)
    return this.request<LogEntry[]>(`/telemetry/logs?${q.toString()}`)
  }

  getDeployments(service?: string) {
    const q = new URLSearchParams({ limit: '25' })
    if (service) q.set('service', service)
    return this.request<DeploymentEvent[]>(`/telemetry/deployments?${q.toString()}`)
  }

  getAnomalies(service?: string, onlyAnomalies = false) {
    const q = new URLSearchParams({ limit: '50', only_anomalies: String(onlyAnomalies) })
    if (service) q.set('service', service)
    return this.request<AnomalyEvent[]>(`/anomalies?${q.toString()}`)
  }

  retrainModel(service: string) {
    return this.request<{ training: Record<string, unknown> }>(`/anomalies/train/${service}`, {
      method: 'POST',
    })
  }

  getIncidents(status?: string) {
    const q = new URLSearchParams()
    if (status) q.set('status', status)
    const suffix = q.toString() ? `?${q.toString()}` : ''
    return this.request<Incident[]>(`/incidents${suffix}`)
  }

  updateIncident(id: number, body: { status?: string; severity?: string; assigned_to?: string }) {
    return this.request<Incident>(`/incidents/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    })
  }

  triggerRca(incidentId: number) {
    return this.request<StructuredRCAReport>(`/incidents/${incidentId}/rca`, {
      method: 'POST',
    })
  }

  getRunbooks() {
    return this.request<Runbook[]>('/runbooks')
  }

  createRunbook(body: Omit<Runbook, 'id' | 'updated_at'>) {
    return this.request<Runbook>('/runbooks', {
      method: 'POST',
      body: JSON.stringify(body),
    })
  }

  getNotifications() {
    return this.request<NotificationItem[]>('/notifications')
  }

  getAuditLogs() {
    return this.request<AuditLogItem[]>('/audit')
  }

  injectScenario(service: string, scenario: string, trigger_rca = true) {
    return this.request<{
      service: string
      scenario: string
      incident_id: number | null
      rca_generated: boolean
    }>('/telemetry/simulate/inject', {
      method: 'POST',
      body: JSON.stringify({ service, scenario, trigger_rca }),
    })
  }

  emitLiveTick() {
    return this.request<{ ticks: Array<Record<string, unknown>> }>('/telemetry/simulate/tick', {
      method: 'POST',
    })
  }

  getPostmortem(incidentId: number) {
    return this.request<PostmortemExport>(`/incidents/${incidentId}/postmortem`)
  }

  getTopology() {
    return this.request<ServiceEdge[]>('/topology')
  }

  addTopologyEdge(body: Omit<ServiceEdge, 'id'>) {
    return this.request<ServiceEdge>('/topology', {
      method: 'POST',
      body: JSON.stringify(body),
    })
  }

  deleteTopologyEdge(edgeId: number) {
    return this.request<void>(`/topology/${edgeId}`, { method: 'DELETE' })
  }

  getBlastRadius(service: string) {
    return this.request<BlastRadiusSummary>(`/topology/blast-radius/${service}`)
  }

  getRules() {
    return this.request<AlertRule[]>('/rules')
  }

  upsertRule(body: Omit<AlertRule, 'id' | 'updated_at'>) {
    return this.request<AlertRule>('/rules', {
      method: 'PUT',
      body: JSON.stringify(body),
    })
  }

  getMaintenanceWindows() {
    return this.request<MaintenanceWindow[]>('/maintenance-windows')
  }

  createMaintenanceWindow(body: { service: string; reason: string; duration_minutes: number }) {
    return this.request<MaintenanceWindow>('/maintenance-windows', {
      method: 'POST',
      body: JSON.stringify(body),
    })
  }

  deleteMaintenanceWindow(id: number) {
    return this.request<void>(`/maintenance-windows/${id}`, { method: 'DELETE' })
  }

  askCopilot(question: string, service?: string) {
    return this.request<CopilotAskResponse>('/copilot/ask', {
      method: 'POST',
      body: JSON.stringify({ question, service: service || null }),
    })
  }

  getCollectorStatus() {
    return this.request<CollectorStatus>('/telemetry/collector/status')
  }

  syncCollector() {
    return this.request<CollectorStatus>('/telemetry/collector/sync', { method: 'POST' })
  }

  getAiStatus() {
    return this.request<AiStatus>('/ai/status')
  }

  testGemini() {
    return this.request<AiTestResult>('/ai/test', { method: 'POST' })
  }

  investigateIncident(incidentId: number) {
    return this.request<InvestigationRun>(`/incidents/${incidentId}/investigate`, { method: 'POST' })
  }

  getLatestInvestigation(incidentId: number) {
    return this.request<InvestigationRun | null>(`/incidents/${incidentId}/investigation`)
  }

  draftRunbook(incidentId: number) {
    return this.request<DraftRunbook>(`/incidents/${incidentId}/draft-runbook`, { method: 'POST' })
  }

  getRagStatus() {
    return this.request<RagStatus>('/rag/status')
  }

  reindexRag() {
    return this.request<{ status: RagStatus; runbooks_embedded: number; incident_memories_embedded: number }>(
      '/rag/reindex',
      { method: 'POST' },
    )
  }

  searchRag(q: string, service?: string) {
    const params = new URLSearchParams({ q })
    if (service) params.set('service', service)
    return this.request<HybridMatch[]>(`/rag/search?${params.toString()}`)
  }

  getAlertCorrelations() {
    return this.request<AlertCorrelationReport>('/alerts/correlations')
  }

  async analyzeMultimodal(rawText: string, file?: File | null): Promise<MultimodalAnalysis> {
    const formData = new FormData()
    formData.append('raw_text', rawText)
    if (file) {
      formData.append('image', file)
    }
    const headers: Record<string, string> = {}
    if (this.token) {
      headers.Authorization = `Bearer ${this.token}`
    }
    const resp = await fetch(`${API_BASE}/ai/analyze-multimodal`, {
      method: 'POST',
      headers,
      body: formData,
    })
    if (!resp.ok) {
      let detail = `HTTP ${resp.status}`
      try {
        const body = await resp.json()
        detail = body.detail || detail
      } catch {
        // ignore parse failure
      }
      throw new Error(detail)
    }
    return resp.json() as Promise<MultimodalAnalysis>
  }

  getMultimodalHistory() {
    return this.request<MultimodalAnalysis[]>('/ai/analyses')
  }
}

export const api = new ApiClient()
