import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity,
  BookOpen,
  Bot,
  BrainCircuit,
  LogOut,
  Network,
  Radio,
  Shield,
  Sparkles,
  Terminal,
  Wand2,
} from 'lucide-react'
import { api } from './api/client'
import { AiStudioTab } from './components/AiStudioTab'
import { AnomaliesTab } from './components/AnomaliesTab'
import { CopilotDrawer } from './components/CopilotDrawer'
import { IncidentsRcaTab } from './components/IncidentsRcaTab'
import { LoginModal } from './components/LoginModal'
import { LogsExplorerTab } from './components/LogsExplorerTab'
import { OverviewTab } from './components/OverviewTab'
import { PipelineBanner } from './components/PipelineBanner'
import { RulesTopologyTab } from './components/RulesTopologyTab'
import { RunbooksGovernanceTab } from './components/RunbooksGovernanceTab'
import type {
  AiStatus,
  AlertCorrelationReport,
  AlertRule,
  AnomalyEvent,
  AuditLogItem,
  BlastRadiusSummary,
  CollectorStatus,
  DashboardSummary,
  DeploymentEvent,
  Incident,
  LogEntry,
  MaintenanceWindow,
  MetricPoint,
  MultimodalAnalysis,
  NotificationItem,
  RagStatus,
  Runbook,
  ServiceEdge,
  User,
  UserRole,
} from './types'

type TabId = 'overview' | 'incidents' | 'anomalies' | 'logs' | 'topology' | 'ai' | 'governance'

export default function App() {
  const [user, setUser] = useState<User | null>(null)
  const [authChecked, setAuthChecked] = useState(false)
  const [activeTab, setActiveTab] = useState<TabId>('overview')

  const [summary, setSummary] = useState<DashboardSummary | null>(null)
  const [services, setServices] = useState<string[]>([])
  const [selectedService, setSelectedService] = useState('checkout-api')
  const [metrics, setMetrics] = useState<MetricPoint[]>([])
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [selectedIncidentId, setSelectedIncidentId] = useState<number | null>(null)
  const [anomalies, setAnomalies] = useState<AnomalyEvent[]>([])
  const [logs, setLogs] = useState<LogEntry[]>([])
  const [deployments, setDeployments] = useState<DeploymentEvent[]>([])
  const [runbooks, setRunbooks] = useState<Runbook[]>([])
  const [notifications, setNotifications] = useState<NotificationItem[]>([])
  const [users, setUsers] = useState<User[]>([])
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([])

  // Operational & Gemini AI state
  const [edges, setEdges] = useState<ServiceEdge[]>([])
  const [blastRadius, setBlastRadius] = useState<BlastRadiusSummary | null>(null)
  const [rules, setRules] = useState<AlertRule[]>([])
  const [maintenanceWindows, setMaintenanceWindows] = useState<MaintenanceWindow[]>([])
  const [collectorStatus, setCollectorStatus] = useState<CollectorStatus | null>(null)
  const [aiStatus, setAiStatus] = useState<AiStatus | null>(null)
  const [ragStatus, setRagStatus] = useState<RagStatus | null>(null)
  const [correlations, setCorrelations] = useState<AlertCorrelationReport | null>(null)
  const [analyses, setAnalyses] = useState<MultimodalAnalysis[]>([])
  const [liveStreaming, setLiveStreaming] = useState(false)
  const [copilotOpen, setCopilotOpen] = useState(false)
  const [bannerMsg, setBannerMsg] = useState<string | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  const refreshLiveRef = useRef<() => Promise<void>>(async () => {})

  const loadAll = useCallback(async (svc = selectedService) => {
    const [sum, svcs, mets, incs, anom, lgs, deps, rbs, notifs, topo, br, rls, mws, col, aiSt, ragSt, corr, mmHist] =
      await Promise.all([
        api.getSummary(),
        api.getServices(),
        api.getMetrics(svc, 45),
        api.getIncidents(),
        api.getAnomalies(),
        api.getLogs({ limit: 80 }),
        api.getDeployments(),
        api.getRunbooks(),
        api.getNotifications(),
        api.getTopology(),
        api.getBlastRadius(svc),
        api.getRules(),
        api.getMaintenanceWindows(),
        api.getCollectorStatus(),
        api.getAiStatus(),
        api.getRagStatus(),
        api.getAlertCorrelations(),
        api.getMultimodalHistory(),
      ])
    setSummary(sum)
    setServices(svcs)
    setMetrics(mets)
    setIncidents(incs)
    setAnomalies(anom)
    setLogs(lgs)
    setDeployments(deps)
    setRunbooks(rbs)
    setNotifications(notifs)
    setEdges(topo)
    setBlastRadius(br)
    setRules(rls)
    setMaintenanceWindows(mws)
    setCollectorStatus(col)
    setAiStatus(aiSt)
    setRagStatus(ragSt)
    setCorrelations(corr)
    setAnalyses(mmHist)
    setSelectedIncidentId((curr) => (curr === null && incs.length > 0 ? incs[0].id : curr))
  }, [selectedService])

  // Lightweight live refresh (only updates streaming telemetry/summary/anomalies/incidents!)
  const refreshLiveTick = useCallback(async () => {
    const [sum, mets, incs, anom, notifs] = await Promise.all([
      api.getSummary(),
      api.getMetrics(selectedService, 45),
      api.getIncidents(),
      api.getAnomalies(),
      api.getNotifications(),
    ])
    setSummary(sum)
    setMetrics(mets)
    setIncidents(incs)
    setAnomalies(anom)
    setNotifications(notifs)
  }, [selectedService])

  useEffect(() => {
    refreshLiveRef.current = refreshLiveTick
  }, [refreshLiveTick])

  const loadGovernance = useCallback(async (role: UserRole) => {
    if (role === 'admin' || role === 'sre') {
      const [u, a] = await Promise.all([api.getUsers(), api.getAuditLogs()])
      setUsers(u)
      setAuditLogs(a)
    }
  }, [])

  useEffect(() => {
    const token = api.getToken()
    if (!token) {
      setAuthChecked(true)
      return
    }
    api
      .getMe()
      .then(async (me) => {
        setUser(me)
        await loadAll()
        await loadGovernance(me.role)
      })
      .catch(() => {
        api.setToken(null)
      })
      .finally(() => setAuthChecked(true))
  }, [loadAll, loadGovernance])

  useEffect(() => {
    if (!user) return
    Promise.all([
      api.getMetrics(selectedService, 45).then(setMetrics),
      api.getBlastRadius(selectedService).then(setBlastRadius),
    ]).catch(() => {})
  }, [selectedService, user])

  // WebSocket Live Auto-Streaming (stable connection, lightweight refreshes!)
  useEffect(() => {
    if (!liveStreaming || !user) return
    const token = api.getToken() || ''
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const ws = new WebSocket(`${proto}//${window.location.host}/api/v1/stream?token=${encodeURIComponent(token)}`)

    ws.onmessage = () => {
      refreshLiveRef.current().catch(() => {})
    }
    ws.onerror = () => {
      setLiveStreaming(false)
      setErrorMsg('Live telemetry WebSocket disconnected.')
    }
    return () => {
      ws.close()
    }
  }, [liveStreaming, user])

  const handleLogin = async (email: string, password: string) => {
    const res = await api.login(email, password)
    api.setToken(res.access_token)
    setUser(res.user)
    await loadAll('checkout-api')
    await loadGovernance(res.user.role)
  }

  const handleLogout = () => {
    setLiveStreaming(false)
    api.setToken(null)
    setUser(null)
  }

  const flash = (msg: string) => {
    setErrorMsg(null)
    setBannerMsg(msg)
    setTimeout(() => setBannerMsg(null), 4000)
  }

  const flashError = (err: unknown, fallback: string) => {
    const msg = err instanceof Error ? err.message : fallback
    setBannerMsg(null)
    setErrorMsg(msg)
    setTimeout(() => setErrorMsg(null), 6000)
  }

  const handleInjectScenario = async (service: string, scenario: string) => {
    const res = await api.injectScenario(service, scenario, true)
    await loadAll(service)
    await loadGovernance(user!.role)
    if (res.incident_id) {
      setSelectedIncidentId(res.incident_id)
      setActiveTab('incidents')
      flash(`Injected '${scenario}' on ${service} — ML anomaly flagged & AI RCA generated!`)
    } else {
      flash(`Injected '${scenario}' on ${service} (incident creation suppressed by rule or maintenance window).`)
    }
  }

  const handleEmitTick = async () => {
    await api.emitLiveTick()
    await loadAll(selectedService)
    flash('Streamed live telemetry tick across all 5 microservices.')
  }

  const handleUpdateIncidentStatus = async (id: number, status: string) => {
    await api.updateIncident(id, { status })
    await loadAll(selectedService)
    await loadGovernance(user!.role)
    flash(`Incident #${id} marked as ${status}.`)
  }

  const handleRunRca = async (id: number) => {
    await api.triggerRca(id)
    await loadAll(selectedService)
    await loadGovernance(user!.role)
    flash(`AI RAG RCA regenerated for Incident #${id}.`)
  }

  const handleDownloadPostmortem = async (id: number) => {
    const pm = await api.getPostmortem(id)
    const blob = new Blob([pm.markdown], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = pm.filename
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
    flash(`Downloaded ${pm.filename}`)
  }

  const handleRetrain = async (svc: string) => {
    await api.retrainModel(svc)
    await loadAll(svc)
    await loadGovernance(user!.role)
    flash(`Retrained Isolation Forest baseline model for ${svc}.`)
  }

  const handleFilterLogs = async (params: { service?: string; level?: string; search?: string }) => {
    const rows = await api.getLogs({ ...params, limit: 100 })
    setLogs(rows)
  }

  const handleCreateRunbook = async (body: Omit<Runbook, 'id' | 'updated_at'>) => {
    await api.createRunbook(body)
    await loadAll(selectedService)
    await loadGovernance(user!.role)
    flash('Runbook saved and indexed into Vector RAG knowledge base.')
  }

  const handleUpdateRole = async (userId: number, role: UserRole) => {
    await api.updateUserRole(userId, role)
    await loadGovernance(user!.role)
    flash(`Updated user #${userId} role to ${role}.`)
  }

  const handleAddEdge = async (body: Omit<ServiceEdge, 'id'>) => {
    await api.addTopologyEdge(body)
    await loadAll(selectedService)
    await loadGovernance(user!.role)
    flash(`Added dependency ${body.source_service} -> ${body.target_service}`)
  }

  const handleDeleteEdge = async (edgeId: number) => {
    await api.deleteTopologyEdge(edgeId)
    await loadAll(selectedService)
  }

  const handleSaveRule = async (body: Omit<AlertRule, 'id' | 'updated_at'>) => {
    await api.upsertRule(body)
    await loadAll(selectedService)
    await loadGovernance(user!.role)
    flash(`Saved SLO thresholds & retrained Isolation Forest for ${body.service}.`)
  }

  const handleCreateMaintenance = async (body: { service: string; reason: string; duration_minutes: number }) => {
    await api.createMaintenanceWindow(body)
    await loadAll(selectedService)
    await loadGovernance(user!.role)
    flash(`Maintenance suppression active for ${body.service} (${body.duration_minutes}m).`)
  }

  const handleDeleteMaintenance = async (id: number) => {
    await api.deleteMaintenanceWindow(id)
    await loadAll(selectedService)
  }

  const handleSyncCollector = async () => {
    const status = await api.syncCollector()
    setCollectorStatus(status)
    await loadAll(selectedService)
    flash(status.status_message)
  }

  const handleReindexRag = async () => {
    const res = await api.reindexRag()
    setRagStatus(res.status)
    await loadGovernance(user!.role)
    flash(
      `RAG indexed: ${res.runbooks_embedded} runbook embeddings, ${res.incident_memories_embedded} memory embeddings.`,
    )
  }

  const handleAnalyzeMultimodal = async (rawText: string, file?: File | null) => {
    const res = await api.analyzeMultimodal(rawText, file)
    await loadAll(selectedService)
    await loadGovernance(user!.role)
    flash(`Multimodal triage complete (${res.mode}): ${res.detected_service} — ${res.error_category}.`)
    return res
  }

  const loadLatestInvestigation = useCallback((id: number) => api.getLatestInvestigation(id), [])

  if (!authChecked) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#060913] text-sm text-slate-400">
        Initializing OpsPilot Intelligence Console...
      </div>
    )
  }

  if (!user) {
    return <LoginModal onLogin={handleLogin} />
  }

  const navItems: Array<{ id: TabId; label: string; icon: typeof Activity }> = [
    { id: 'overview', label: 'Command Center', icon: Activity },
    { id: 'incidents', label: 'Incidents & AI RCA', icon: Sparkles },
    { id: 'ai', label: 'AI Studio', icon: Wand2 },
    { id: 'anomalies', label: 'ML Engine', icon: BrainCircuit },
    { id: 'logs', label: 'Logs & Deploys', icon: Terminal },
    { id: 'topology', label: 'Topology & SLO', icon: Network },
    { id: 'governance', label: 'Runbooks & RBAC', icon: BookOpen },
  ]

  const activeMwCount = maintenanceWindows.filter((m) => m.is_active).length

  return (
    <div className="min-h-screen bg-[#060913] text-slate-100">
      {/* Top Navbar */}
      <header className="sticky top-0 z-20 border-b border-slate-800/80 bg-[#070b16]/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-purple-600 shadow">
              <Shield className="h-5 w-5 text-white" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-base font-bold tracking-tight text-white">OpsPilot</span>
                <span
                  className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                    aiStatus?.configured
                      ? 'bg-emerald-500/20 text-emerald-300'
                      : 'bg-indigo-500/15 text-indigo-300'
                  }`}
                >
                  {aiStatus?.configured ? 'GEMINI LIVE' : 'OFFLINE RAG'}
                </span>
                {activeMwCount > 0 && (
                  <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300">
                    MAINTENANCE ({activeMwCount})
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-400">
                Isolation Forest · Gemini {aiStatus?.model || '3.8-flash'} · Hybrid Vector RAG
              </p>
            </div>
          </div>

          <nav className="flex flex-wrap items-center gap-1">
            {navItems.map((item) => {
              const Icon = item.icon
              const active = activeTab === item.id
              return (
                <button
                  key={item.id}
                  onClick={() => setActiveTab(item.id)}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                    active
                      ? 'bg-indigo-600 text-white shadow-sm'
                      : 'text-slate-300 hover:bg-slate-800/70 hover:text-white'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {item.label}
                </button>
              )
            })}
          </nav>

          <div className="flex items-center gap-2">
            <button
              onClick={() => setLiveStreaming((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                liveStreaming
                  ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-300'
                  : 'border-slate-700 bg-slate-800/60 text-slate-300 hover:text-white'
              }`}
              title="Toggle WebSocket real-time telemetry streaming"
            >
              <Radio className={`h-3.5 w-3.5 ${liveStreaming ? 'animate-pulse text-emerald-400' : ''}`} />
              {liveStreaming ? 'Live ON' : 'Live OFF'}
            </button>

            <button
              onClick={() => setCopilotOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-purple-600 to-indigo-600 px-3 py-1.5 text-xs font-semibold text-white shadow hover:brightness-110"
            >
              <Bot className="h-3.5 w-3.5" />
              Ask Copilot
            </button>

            <div className="hidden text-right sm:block pl-1">
              <div className="text-xs font-medium text-white">{user.full_name}</div>
              <div className="font-mono text-[10px] uppercase text-teal-400">Role: {user.role}</div>
            </div>
            <button
              onClick={handleLogout}
              title="Sign out"
              className="rounded-lg border border-slate-700 bg-slate-800/60 p-2 text-slate-300 hover:bg-slate-700 hover:text-white"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto max-w-7xl space-y-5 px-4 py-5">
        {bannerMsg && (
          <div className="rounded-lg border border-teal-500/40 bg-teal-500/10 px-4 py-2.5 text-xs font-medium text-teal-200">
            {bannerMsg}
          </div>
        )}
        {errorMsg && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs font-medium text-rose-200">
            {errorMsg}
          </div>
        )}

        {summary && (
          <PipelineBanner
            summary={summary}
            activeTab={activeTab}
            onSelectTab={(tab) => {
              setActiveTab(tab)
              window.scrollTo({ top: 0, behavior: 'smooth' })
            }}
          />
        )}

        {activeTab === 'overview' && summary && (
          <OverviewTab
            summary={summary}
            selectedService={selectedService}
            onSelectService={setSelectedService}
            metrics={metrics}
            incidents={incidents}
            notifications={notifications}
            userRole={user.role}
            onInjectScenario={handleInjectScenario}
            onEmitTick={handleEmitTick}
            onOpenIncident={(id) => {
              setSelectedIncidentId(id)
              setActiveTab('incidents')
            }}
          />
        )}

        {activeTab === 'incidents' && (
          <IncidentsRcaTab
            incidents={incidents}
            selectedIncidentId={selectedIncidentId}
            onSelectIncident={setSelectedIncidentId}
            userRole={user.role}
            onUpdateStatus={handleUpdateIncidentStatus}
            onRunRca={handleRunRca}
            onDownloadPostmortem={handleDownloadPostmortem}
            onInvestigate={async (id) => {
              try {
                const run = await api.investigateIncident(id)
                await loadGovernance(user.role)
                flash(`Investigator Agent finished in ${run.total_duration_ms}ms (${run.mode}).`)
                return run
              } catch (err) {
                flashError(err, 'Investigator Agent failed')
                throw err
              }
            }}
            onLoadInvestigation={loadLatestInvestigation}
            onDraftRunbook={(id) => api.draftRunbook(id)}
            onApproveRunbookDraft={handleCreateRunbook}
          />
        )}

        {activeTab === 'ai' && (
          <AiStudioTab
            aiStatus={aiStatus}
            ragStatus={ragStatus}
            correlations={correlations}
            analyses={analyses}
            userRole={user.role}
            onTestGemini={() => api.testGemini()}
            onReindexRag={handleReindexRag}
            onSearchRag={(q) => api.searchRag(q)}
            onAnalyzeMultimodal={handleAnalyzeMultimodal}
            onOpenIncident={(id) => {
              setSelectedIncidentId(id)
              setActiveTab('incidents')
            }}
          />
        )}

        {activeTab === 'anomalies' && (
          <AnomaliesTab
            anomalies={anomalies}
            services={services}
            selectedService={selectedService}
            onSelectService={setSelectedService}
            userRole={user.role}
            onRetrain={handleRetrain}
          />
        )}

        {activeTab === 'logs' && (
          <LogsExplorerTab
            logs={logs}
            deployments={deployments}
            services={services}
            onFilterLogs={handleFilterLogs}
          />
        )}

        {activeTab === 'topology' && summary && (
          <RulesTopologyTab
            edges={edges}
            serviceHealth={summary.service_health}
            selectedService={selectedService}
            onSelectService={setSelectedService}
            blastRadius={blastRadius}
            rules={rules}
            maintenanceWindows={maintenanceWindows}
            collectorStatus={collectorStatus}
            userRole={user.role}
            onAddEdge={handleAddEdge}
            onDeleteEdge={handleDeleteEdge}
            onSaveRule={handleSaveRule}
            onCreateMaintenance={handleCreateMaintenance}
            onDeleteMaintenance={handleDeleteMaintenance}
            onSyncCollector={handleSyncCollector}
          />
        )}

        {activeTab === 'governance' && (
          <RunbooksGovernanceTab
            runbooks={runbooks}
            users={users}
            auditLogs={auditLogs}
            userRole={user.role}
            onCreateRunbook={handleCreateRunbook}
            onUpdateRole={handleUpdateRole}
          />
        )}
      </main>

      <CopilotDrawer
        open={copilotOpen}
        onClose={() => setCopilotOpen(false)}
        selectedService={selectedService}
        onAsk={(q, svc) => api.askCopilot(q, svc)}
      />
    </div>
  )
}
