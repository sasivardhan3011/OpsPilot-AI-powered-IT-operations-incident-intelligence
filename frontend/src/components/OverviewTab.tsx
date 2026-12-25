import { useState } from 'react'
import {
  Activity,
  AlertTriangle,
  Clock,
  Flame,
  Play,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
} from 'lucide-react'
import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { DashboardSummary, Incident, MetricPoint, NotificationItem, UserRole } from '../types'

interface Props {
  summary: DashboardSummary
  selectedService: string
  onSelectService: (svc: string) => void
  metrics: MetricPoint[]
  incidents: Incident[]
  notifications: NotificationItem[]
  userRole: UserRole
  onInjectScenario: (service: string, scenario: string) => Promise<void>
  onEmitTick: () => Promise<void>
  onOpenIncident: (incidentId: number) => void
}

const SCENARIOS = [
  { id: 'db_pool_exhaustion', label: 'DB Connection Pool Exhaustion' },
  { id: 'memory_leak', label: 'JVM / Node Heap Memory Leak' },
  { id: 'bad_canary_deploy', label: 'Faulty Canary Deployment' },
  { id: 'latency_spike', label: 'Upstream RPC Tail Latency' },
  { id: 'kafka_lag_surge', label: 'Kafka Consumer Lag Surge' },
]

export function OverviewTab({
  summary,
  selectedService,
  onSelectService,
  metrics,
  incidents,
  notifications,
  userRole,
  onInjectScenario,
  onEmitTick,
  onOpenIncident,
}: Props) {
  const [scenario, setScenario] = useState('db_pool_exhaustion')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const canMutate = userRole === 'admin' || userRole === 'sre'

  const chartData = metrics.map((m) => ({
    time: new Date(m.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    cpu: m.cpu_pct,
    memory: m.memory_pct,
    dbPool: m.db_connections_pct,
    latency: m.latency_p95_ms,
    errorRate: m.error_rate_pct,
  }))

  const handleInject = async () => {
    setBusy(true)
    setError('')
    try {
      await onInjectScenario(selectedService, scenario)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Simulation failed')
    } finally {
      setBusy(false)
    }
  }

  const handleTick = async () => {
    setBusy(true)
    setError('')
    try {
      await onEmitTick()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Live tick failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-5">
      {/* KPI Row */}
      <div className="grid grid-cols-2 gap-3.5 md:grid-cols-4">
        <KpiCard
          title="Active Incidents"
          value={String(summary.kpis.active_incidents)}
          sub={`${summary.kpis.total_incidents} total tracked`}
          icon={ShieldAlert}
          accent="text-rose-400"
        />
        <KpiCard
          title="Predicted Early Warnings"
          value={String(summary.kpis.predicted_incidents)}
          sub="Caught before SLO breach"
          icon={TrendingUp}
          accent="text-amber-400"
        />
        <KpiCard
          title="Mean Time to Resolve"
          value={`${summary.kpis.mttr_minutes || 14.2} min`}
          sub="AI-assisted RAG RCA"
          icon={Clock}
          accent="text-teal-400"
        />
        <KpiCard
          title="ML Anomalies Flagged"
          value={String(summary.kpis.anomalies_flagged)}
          sub={`${summary.kpis.error_logs} error logs correlated`}
          icon={Activity}
          accent="text-indigo-400"
        />
      </div>

      {/* Service Health + Fault Simulator Controls */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="xl:col-span-2 rounded-xl border border-slate-800 bg-[#0d1424] p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-white">Service Health & Predictive Risk Matrix</h3>
              <p className="text-xs text-slate-400">
                Click any microservice to inspect its live Prometheus time-series & Isolation Forest risk
              </p>
            </div>
            {canMutate && (
              <button
                onClick={handleTick}
                disabled={busy}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/70 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-slate-700 disabled:opacity-50"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${busy ? 'animate-spin' : ''}`} />
                Emit Live Telemetry Tick
              </button>
            )}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-2 pr-3 font-medium">Service</th>
                  <th className="py-2 px-2 font-medium">CPU / Mem</th>
                  <th className="py-2 px-2 font-medium">p95 Latency</th>
                  <th className="py-2 px-2 font-medium">Error %</th>
                  <th className="py-2 px-2 font-medium">ML Risk</th>
                  <th className="py-2 pl-2 font-medium">Breach ETA</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {summary.service_health.map((svc) => {
                  const selected = svc.service === selectedService
                  const badgeColor =
                    svc.status === 'critical'
                      ? 'bg-rose-500/20 text-rose-300 border-rose-500/40'
                      : svc.status === 'high'
                        ? 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                        : svc.status === 'medium'
                          ? 'bg-yellow-500/15 text-yellow-300 border-yellow-500/30'
                          : 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'

                  return (
                    <tr
                      key={svc.service}
                      onClick={() => onSelectService(svc.service)}
                      className={`cursor-pointer transition ${
                        selected ? 'bg-indigo-500/10' : 'hover:bg-slate-800/40'
                      }`}
                    >
                      <td className="py-2.5 pr-3 font-mono font-semibold text-white">
                        <span className="inline-flex items-center gap-2">
                          <span
                            className={`h-2 w-2 rounded-full ${
                              svc.status === 'critical'
                                ? 'bg-rose-400 animate-ping'
                                : svc.status === 'high'
                                  ? 'bg-amber-400'
                                  : 'bg-emerald-400'
                            }`}
                          />
                          {svc.service}
                        </span>
                      </td>
                      <td className="py-2.5 px-2 text-slate-300">
                        {svc.cpu_pct.toFixed(0)}% / {svc.memory_pct.toFixed(0)}%
                      </td>
                      <td className="py-2.5 px-2 font-mono text-slate-200">{svc.latency_p95_ms.toFixed(0)} ms</td>
                      <td className="py-2.5 px-2 font-mono text-slate-200">{svc.error_rate_pct.toFixed(2)}%</td>
                      <td className="py-2.5 px-2">
                        <span className={`inline-flex rounded-md border px-2 py-0.5 text-[11px] font-semibold ${badgeColor}`}>
                          {Math.round(svc.predicted_incident_prob * 100)}% ({svc.status})
                        </span>
                      </td>
                      <td className="py-2.5 pl-2 font-mono text-slate-300">
                        {svc.time_to_breach_min !== null ? `${svc.time_to_breach_min.toFixed(1)}m` : '—'}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>

        {/* Fault & Failure Simulator */}
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-2">
              <Flame className="h-4 w-4 text-amber-400" />
              <h3 className="text-sm font-semibold text-white">Incident & Fault Simulator</h3>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Inject correlated deployment + metric drift + OTel error logs to watch Isolation Forest & AI RAG RCA run live.
            </p>
            <div className="mt-4 space-y-3">
              <div>
                <label className="mb-1 block text-[11px] font-medium uppercase tracking-wide text-slate-400">
                  Target Service
                </label>
                <select
                  value={selectedService}
                  onChange={(e) => onSelectService(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-[#080d1a] px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
                >
                  {summary.service_health.map((s) => (
                    <option key={s.service} value={s.service}>
                      {s.service}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-[11px] font-medium uppercase tracking-wide text-slate-400">
                  Failure Pattern
                </label>
                <select
                  value={scenario}
                  onChange={(e) => setScenario(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-[#080d1a] px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
                >
                  {SCENARIOS.map((sc) => (
                    <option key={sc.id} value={sc.id}>
                      {sc.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          <div className="mt-4 space-y-2">
            {error && (
              <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-2.5 py-1.5 text-[11px] text-rose-300">
                {error}
              </div>
            )}
            {canMutate ? (
              <button
                type="button"
                onClick={handleInject}
                disabled={busy}
                className="flex w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-indigo-600 to-purple-600 px-4 py-2.5 text-xs font-semibold text-white shadow-md transition hover:brightness-110 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                {busy ? 'Injecting & Running AI RCA...' : 'Inject Failure & Trigger AI RCA'}
              </button>
            ) : (
              <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-2.5 text-[11px] text-slate-400">
                Viewer role is read-only. Sign in as <span className="text-slate-200">SRE</span> or{' '}
                <span className="text-slate-200">Admin</span> to trigger fault simulations.
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Time-Series Charts (Recharts) */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white">
              Resource Saturation — <span className="font-mono text-indigo-400">{selectedService}</span>
            </h3>
            <span className="text-[11px] text-slate-400">CPU · Memory · DB Pool (%)</span>
          </div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={chartData}>
                <defs>
                  <linearGradient id="cpuGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#6366f1" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#6366f1" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="memGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#14b8a6" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#14b8a6" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="time" stroke="#64748b" tick={{ fontSize: 10 }} />
                <YAxis domain={[0, 100]} stroke="#64748b" tick={{ fontSize: 10 }} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#0b1120', borderColor: '#334155', fontSize: 12 }}
                />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Area type="monotone" dataKey="cpu" name="CPU %" stroke="#818cf8" fill="url(#cpuGrad)" strokeWidth={2} />
                <Area type="monotone" dataKey="memory" name="Memory %" stroke="#2dd4bf" fill="url(#memGrad)" strokeWidth={2} />
                <Area type="monotone" dataKey="dbPool" name="DB Pool %" stroke="#f59e0b" fillOpacity={0} strokeWidth={2} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white">
              Latency & Error Rate — <span className="font-mono text-indigo-400">{selectedService}</span>
            </h3>
            <span className="text-[11px] text-slate-400">p95 (ms) vs Error Rate (%)</span>
          </div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="time" stroke="#64748b" tick={{ fontSize: 10 }} />
                <YAxis yAxisId="left" stroke="#64748b" tick={{ fontSize: 10 }} />
                <YAxis yAxisId="right" orientation="right" stroke="#f43f5e" tick={{ fontSize: 10 }} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#0b1120', borderColor: '#334155', fontSize: 12 }}
                />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Line
                  yAxisId="left"
                  type="monotone"
                  dataKey="latency"
                  name="p95 Latency (ms)"
                  stroke="#a855f7"
                  strokeWidth={2}
                  dot={false}
                />
                <Line
                  yAxisId="right"
                  type="monotone"
                  dataKey="errorRate"
                  name="Error Rate (%)"
                  stroke="#f43f5e"
                  strokeWidth={2}
                  dot={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Bottom Feed: Active Incidents + Notifications */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4">
          <h3 className="mb-3 text-sm font-semibold text-white">Active & Predicted Incidents</h3>
          <div className="space-y-2.5">
            {incidents.slice(0, 4).map((inc) => (
              <button
                key={inc.id}
                onClick={() => onOpenIncident(inc.id)}
                className="w-full rounded-lg border border-slate-800 bg-[#080d1a] p-3 text-left transition hover:border-indigo-500/50"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-white">{inc.title}</span>
                  <span
                    className={`rounded px-2 py-0.5 text-[10px] font-bold uppercase ${
                      inc.severity === 'critical'
                        ? 'bg-rose-500/20 text-rose-300'
                        : inc.severity === 'high'
                          ? 'bg-amber-500/20 text-amber-300'
                          : 'bg-sky-500/20 text-sky-300'
                    }`}
                  >
                    {inc.severity} · {inc.status}
                  </span>
                </div>
                <p className="mt-1 line-clamp-2 text-[11px] text-slate-400">{inc.summary}</p>
              </button>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4">
          <h3 className="mb-3 text-sm font-semibold text-white">Recent Alert Dispatch Stream</h3>
          <div className="space-y-2.5">
            {notifications.slice(0, 5).map((n) => (
              <div key={n.id} className="rounded-lg border border-slate-800/80 bg-[#080d1a] p-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-200">
                    <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
                    {n.title}
                  </span>
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] uppercase text-slate-300">
                    {n.channel}
                  </span>
                </div>
                <p className="mt-1 line-clamp-1 text-[11px] text-slate-400">{n.message}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

function KpiCard({
  title,
  value,
  sub,
  icon: Icon,
  accent,
}: {
  title: string
  value: string
  sub: string
  icon: typeof Activity
  accent: string
}) {
  return (
    <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-slate-400">{title}</span>
        <Icon className={`h-4 w-4 ${accent}`} />
      </div>
      <div className="mt-2 text-2xl font-bold tracking-tight text-white">{value}</div>
      <div className="mt-0.5 text-[11px] text-slate-400">{sub}</div>
    </div>
  )
}
