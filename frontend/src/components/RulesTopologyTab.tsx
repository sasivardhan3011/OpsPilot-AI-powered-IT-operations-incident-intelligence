import { useEffect, useState } from 'react'
import { BellRing, CalendarOff, Plus, RefreshCw, Save, Trash2 } from 'lucide-react'
import type {
  AlertRule,
  BlastRadiusSummary,
  CollectorStatus,
  MaintenanceWindow,
  ServiceEdge,
  ServiceHealth,
  UserRole,
} from '../types'
import { ServiceTopologyCard } from './ServiceTopologyCard'

interface Props {
  edges: ServiceEdge[]
  serviceHealth: ServiceHealth[]
  selectedService: string
  onSelectService: (svc: string) => void
  blastRadius: BlastRadiusSummary | null
  rules: AlertRule[]
  maintenanceWindows: MaintenanceWindow[]
  collectorStatus: CollectorStatus | null
  userRole: UserRole
  onAddEdge: (body: Omit<ServiceEdge, 'id'>) => Promise<void>
  onDeleteEdge: (id: number) => Promise<void>
  onSaveRule: (body: Omit<AlertRule, 'id' | 'updated_at'>) => Promise<void>
  onCreateMaintenance: (body: { service: string; reason: string; duration_minutes: number }) => Promise<void>
  onDeleteMaintenance: (id: number) => Promise<void>
  onSyncCollector: () => Promise<void>
}

export function RulesTopologyTab({
  edges,
  serviceHealth,
  selectedService,
  onSelectService,
  blastRadius,
  rules,
  maintenanceWindows,
  collectorStatus,
  userRole,
  onAddEdge,
  onDeleteEdge,
  onSaveRule,
  onCreateMaintenance,
  onDeleteMaintenance,
  onSyncCollector,
}: Props) {
  const canMutate = userRole === 'admin' || userRole === 'sre'
  const services = serviceHealth.map((s) => s.service)

  const currentRule = rules.find((r) => r.service === selectedService) || rules[0]
  const [cpu, setCpu] = useState(92)
  const [mem, setMem] = useState(92)
  const [lat, setLat] = useState(850)
  const [errRate, setErrRate] = useState(4)
  const [dbPool, setDbPool] = useState(92)
  const [contam, setContam] = useState(0.08)
  const [webhookUrl, setWebhookUrl] = useState('')
  const [enabled, setEnabled] = useState(true)

  const [mwService, setMwService] = useState('*')
  const [mwReason, setMwReason] = useState('Planned canary rollout')
  const [mwDuration, setMwDuration] = useState(60)

  const [edgeSource, setEdgeSource] = useState('auth-gateway')
  const [edgeTarget, setEdgeTarget] = useState('recommendation-ml')
  const [edgeProto, setEdgeProto] = useState('grpc')
  const [syncing, setSyncing] = useState(false)
  const [panelError, setPanelError] = useState('')
  const [savingRule, setSavingRule] = useState(false)

  useEffect(() => {
    if (currentRule) {
      setCpu(currentRule.cpu_threshold_pct)
      setMem(currentRule.memory_threshold_pct)
      setLat(currentRule.latency_threshold_ms)
      setErrRate(currentRule.error_rate_threshold_pct)
      setDbPool(currentRule.db_connections_threshold_pct)
      setContam(currentRule.ml_contamination)
      setWebhookUrl(currentRule.webhook_url)
      setEnabled(currentRule.enabled)
    }
  }, [currentRule?.id, selectedService])

  const handleSaveRule = async (e: React.FormEvent) => {
    e.preventDefault()
    setSavingRule(true)
    setPanelError('')
    try {
      await onSaveRule({
        service: selectedService,
        cpu_threshold_pct: cpu,
        memory_threshold_pct: mem,
        latency_threshold_ms: lat,
        error_rate_threshold_pct: errRate,
        db_connections_threshold_pct: dbPool,
        ml_contamination: contam,
        webhook_url: webhookUrl,
        enabled,
      })
    } catch (err) {
      setPanelError(err instanceof Error ? err.message : 'Failed to save rule')
    } finally {
      setSavingRule(false)
    }
  }

  return (
    <div className="space-y-5">
      {panelError && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-300">
          {panelError}
        </div>
      )}
      {/* 1. Interactive Service Topology & Blast Radius */}
      <ServiceTopologyCard
        edges={edges}
        serviceHealth={serviceHealth}
        selectedService={selectedService}
        onSelectService={onSelectService}
        blastRadius={blastRadius}
      />

      {/* Edge Editor + Prometheus/Loki Pull Collector */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4">
          <h3 className="text-sm font-semibold text-white">Topology Dependency Edges ({edges.length})</h3>
          {canMutate && (
            <form
              onSubmit={async (e) => {
                e.preventDefault()
                if (edgeSource === edgeTarget) {
                  setPanelError('Source and target services must be different.')
                  return
                }
                setPanelError('')
                try {
                  await onAddEdge({
                    source_service: edgeSource,
                    target_service: edgeTarget,
                    protocol: edgeProto,
                    criticality: 'high',
                  })
                } catch (err) {
                  setPanelError(err instanceof Error ? err.message : 'Failed to add edge')
                }
              }}
              className="mt-3 flex flex-wrap items-center gap-2"
            >
              <select
                value={edgeSource}
                onChange={(e) => setEdgeSource(e.target.value)}
                className="rounded border border-slate-700 bg-[#080d1a] px-2 py-1.5 text-xs text-white"
              >
                {services.map((s) => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </select>
              <span className="text-xs text-slate-400">→</span>
              <select
                value={edgeTarget}
                onChange={(e) => setEdgeTarget(e.target.value)}
                className="rounded border border-slate-700 bg-[#080d1a] px-2 py-1.5 text-xs text-white"
              >
                {services.map((s) => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </select>
              <input
                value={edgeProto}
                onChange={(e) => setEdgeProto(e.target.value)}
                className="w-20 rounded border border-slate-700 bg-[#080d1a] px-2 py-1.5 text-xs text-white"
              />
              <button
                type="submit"
                className="inline-flex items-center gap-1 rounded bg-indigo-600 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
              >
                <Plus className="h-3.5 w-3.5" /> Add
              </button>
            </form>
          )}
          <div className="mt-3 max-h-40 space-y-1.5 overflow-y-auto text-xs">
            {edges.map((ed) => (
              <div key={ed.id} className="flex items-center justify-between rounded border border-slate-800 bg-[#080d1a] px-3 py-1.5">
                <span className="font-mono text-slate-200">
                  {ed.source_service} → {ed.target_service}{' '}
                  <span className="text-slate-400">({ed.protocol})</span>
                </span>
                {canMutate && (
                  <button
                    onClick={() => onDeleteEdge(ed.id)}
                    className="text-slate-500 hover:text-rose-400"
                    title="Remove edge"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>

        {/* Prometheus & Loki Pull Collector */}
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-white">Prometheus &amp; Loki Pull Collector</h3>
              {canMutate && (
                <button
                  type="button"
                  onClick={async () => {
                    setSyncing(true)
                    setPanelError('')
                    try {
                      await onSyncCollector()
                    } catch (err) {
                      setPanelError(err instanceof Error ? err.message : 'Collector sync failed')
                    } finally {
                      setSyncing(false)
                    }
                  }}
                  disabled={syncing}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-teal-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-500 disabled:opacity-50"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
                  Sync Prom / Loki
                </button>
              )}
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Polls external Prometheus PromQL &amp; Loki LogQL endpoints when running in Docker/Kubernetes.
            </p>
            {collectorStatus && (
              <div className="mt-3 space-y-2 rounded-lg border border-slate-800 bg-[#080d1a] p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-slate-400">Prometheus ({collectorStatus.prometheus_url})</span>
                  <span className={collectorStatus.prometheus_reachable ? 'text-emerald-400' : 'text-amber-400'}>
                    {collectorStatus.prometheus_reachable ? 'Connected' : 'Offline (Push/Sim mode)'}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-400">Loki ({collectorStatus.loki_url})</span>
                  <span className={collectorStatus.loki_reachable ? 'text-emerald-400' : 'text-amber-400'}>
                    {collectorStatus.loki_reachable ? 'Connected' : 'Offline (Push/Sim mode)'}
                  </span>
                </div>
                <div className="border-t border-slate-800 pt-1.5 text-[11px] text-slate-300">
                  {collectorStatus.status_message} · Pulled: {collectorStatus.samples_pulled}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 2. SLO Alert Rules & Webhooks + Maintenance Windows */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <form onSubmit={handleSaveRule} className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <BellRing className="h-4 w-4 text-amber-400" />
              <h3 className="text-sm font-semibold text-white">
                SLO Thresholds, ML Sensitivity &amp; Webhook ({selectedService})
              </h3>
            </div>
            <label className="inline-flex items-center gap-1.5 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={enabled}
                onChange={(e) => setEnabled(e.target.checked)}
                disabled={!canMutate}
              />
              Alerting Enabled
            </label>
          </div>

          <div className="grid grid-cols-2 gap-2.5 text-xs">
            <Field label="CPU Threshold (%)" val={cpu} onChange={setCpu} disabled={!canMutate} />
            <Field label="Memory Threshold (%)" val={mem} onChange={setMem} disabled={!canMutate} />
            <Field label="p95 Latency (ms)" val={lat} onChange={setLat} disabled={!canMutate} />
            <Field label="Error Rate (%)" val={errRate} onChange={setErrRate} step="0.1" disabled={!canMutate} />
            <Field label="DB Pool (%)" val={dbPool} onChange={setDbPool} disabled={!canMutate} />
            <Field label="ML Contamination (0.01-0.4)" val={contam} onChange={setContam} step="0.01" disabled={!canMutate} />
          </div>

          <div>
            <label className="mb-1 block text-[11px] text-slate-400">
              Outbound Slack / PagerDuty / Discord Webhook URL (optional)
            </label>
            <input
              value={webhookUrl}
              onChange={(e) => setWebhookUrl(e.target.value)}
              disabled={!canMutate}
              placeholder="https://hooks.slack.com/services/..."
              className="w-full rounded-lg border border-slate-700 bg-[#080d1a] px-3 py-2 font-mono text-xs text-white"
            />
          </div>

          {canMutate && (
            <button
              type="submit"
              disabled={savingRule}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" />
              {savingRule ? 'Saving & Retraining...' : 'Save Rule & Retrain Isolation Forest'}
            </button>
          )}
        </form>

        {/* Maintenance Windows */}
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-3">
          <div className="flex items-center gap-2">
            <CalendarOff className="h-4 w-4 text-teal-400" />
            <div>
              <h3 className="text-sm font-semibold text-white">Maintenance Windows (Alert Suppression)</h3>
              <p className="text-[11px] text-slate-400">
                Suppresses auto-incident creation during planned deployments while keeping ML telemetry active.
              </p>
            </div>
          </div>

          {canMutate && (
            <form
              onSubmit={async (e) => {
                e.preventDefault()
                await onCreateMaintenance({
                  service: mwService,
                  reason: mwReason,
                  duration_minutes: mwDuration,
                })
              }}
              className="grid grid-cols-1 gap-2 rounded-lg border border-slate-800 bg-[#080d1a] p-3 md:grid-cols-3"
            >
              <select
                value={mwService}
                onChange={(e) => setMwService(e.target.value)}
                className="rounded border border-slate-700 bg-[#0d1424] px-2 py-1.5 text-xs text-white"
              >
                <option value="*">All services (*)</option>
                {services.map((s) => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </select>
              <input
                value={mwReason}
                onChange={(e) => setMwReason(e.target.value)}
                placeholder="Reason"
                className="rounded border border-slate-700 bg-[#0d1424] px-2 py-1.5 text-xs text-white"
              />
              <div className="flex gap-1.5">
                <input
                  type="number"
                  min={5}
                  max={1440}
                  value={mwDuration}
                  onChange={(e) => setMwDuration(Number(e.target.value))}
                  className="w-16 rounded border border-slate-700 bg-[#0d1424] px-2 py-1.5 text-xs text-white"
                />
                <button
                  type="submit"
                  className="flex-1 rounded bg-teal-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-teal-500"
                >
                  Suppress
                </button>
              </div>
            </form>
          )}

          <div className="max-h-48 space-y-2 overflow-y-auto">
            {maintenanceWindows.length === 0 ? (
              <p className="text-xs text-slate-500">No active or past maintenance windows.</p>
            ) : (
              maintenanceWindows.map((mw) => (
                <div
                  key={mw.id}
                  className="flex items-center justify-between rounded-lg border border-slate-800 bg-[#080d1a] px-3 py-2 text-xs"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-semibold text-white">{mw.service}</span>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                          mw.is_active ? 'bg-amber-500/20 text-amber-300' : 'bg-slate-800 text-slate-400'
                        }`}
                      >
                        {mw.is_active ? 'ACTIVE SUPPRESSION' : 'EXPIRED'}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-400">
                      {mw.reason} · until {new Date(mw.ends_at).toLocaleTimeString()}
                    </div>
                  </div>
                  {canMutate && (
                    <button
                      onClick={() => onDeleteMaintenance(mw.id)}
                      className="text-slate-500 hover:text-rose-400"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

function Field({
  label,
  val,
  onChange,
  step = '1',
  disabled,
}: {
  label: string
  val: number
  onChange: (v: number) => void
  step?: string
  disabled: boolean
}) {
  return (
    <div>
      <label className="mb-1 block text-[11px] text-slate-400">{label}</label>
      <input
        type="number"
        step={step}
        value={val}
        disabled={disabled}
        onChange={(e) => onChange(Number(e.target.value))}
        className="w-full rounded-lg border border-slate-700 bg-[#080d1a] px-2.5 py-1.5 font-mono text-xs text-white"
      />
    </div>
  )
}
