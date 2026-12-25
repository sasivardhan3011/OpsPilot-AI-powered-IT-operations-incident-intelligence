import { useState } from 'react'
import { BrainCircuit, RefreshCw } from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { AnomalyEvent, UserRole } from '../types'

interface Props {
  anomalies: AnomalyEvent[]
  services: string[]
  selectedService: string
  onSelectService: (svc: string) => void
  userRole: UserRole
  onRetrain: (svc: string) => Promise<void>
}

export function AnomaliesTab({
  anomalies,
  services,
  selectedService,
  onSelectService,
  userRole,
  onRetrain,
}: Props) {
  const [training, setTraining] = useState(false)
  const [trainError, setTrainError] = useState('')
  const canMutate = userRole === 'admin' || userRole === 'sre'

  const filtered = anomalies.filter((a) => !selectedService || a.service === selectedService)
  const latest = filtered[0]

  const chartData = [...filtered]
    .slice(0, 15)
    .reverse()
    .map((a) => ({
      time: new Date(a.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      isolation: Math.round(a.isolation_score * 100),
      prob: Math.round(a.predicted_incident_prob * 100),
      zMax: a.z_score_max,
    }))

  const handleRetrain = async () => {
    if (!selectedService) return
    setTraining(true)
    setTrainError('')
    try {
      await onRetrain(selectedService)
    } catch (err) {
      setTrainError(err instanceof Error ? err.message : 'Retraining failed')
    } finally {
      setTraining(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-[#0d1424] p-4">
        <div className="flex items-center gap-2.5">
          <BrainCircuit className="h-5 w-5 text-indigo-400" />
          <div>
            <h3 className="text-sm font-semibold text-white">
              Isolation Forest & Statistical Anomaly Detection
            </h3>
            <p className="text-xs text-slate-400">
              Scikit-learn IsolationForest combined with rolling Z-score, EWMA control limits, and linear SLO breach prediction
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={selectedService}
            onChange={(e) => onSelectService(e.target.value)}
            className="rounded-lg border border-slate-700 bg-[#080d1a] px-3 py-1.5 text-xs text-white"
          >
            {services.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          {canMutate && (
            <button
              type="button"
              onClick={handleRetrain}
              disabled={training}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${training ? 'animate-spin' : ''}`} />
              {training ? 'Retraining...' : 'Retrain Isolation Forest'}
            </button>
          )}
        </div>
      </div>
      {trainError && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
          {trainError}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2 rounded-xl border border-slate-800 bg-[#0d1424] p-4">
          <h4 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-300">
            Anomaly Intensity & Predicted Incident Probability (%)
          </h4>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="time" stroke="#64748b" tick={{ fontSize: 10 }} />
                <YAxis domain={[0, 100]} stroke="#64748b" tick={{ fontSize: 10 }} />
                <Tooltip contentStyle={{ backgroundColor: '#0b1120', borderColor: '#334155', fontSize: 12 }} />
                <Bar dataKey="isolation" name="Isolation Forest Score %" fill="#6366f1" radius={[4, 4, 0, 0]} />
                <Bar dataKey="prob" name="Predicted Incident Prob %" fill="#f59e0b" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Top Feature Attribution */}
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4">
          <h4 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-300">
            Latest Feature Attribution ({selectedService})
          </h4>
          {latest ? (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-2 rounded-lg border border-slate-800 bg-[#080d1a] p-2.5 text-xs">
                <div>
                  <span className="text-slate-400">Max Z-Score</span>
                  <div className="font-mono text-sm font-bold text-white">{latest.z_score_max}σ</div>
                </div>
                <div>
                  <span className="text-slate-400">EWMA Drift</span>
                  <div className="font-mono text-sm font-bold text-white">{latest.ewma_deviation}</div>
                </div>
              </div>
              {latest.top_features.map((f) => (
                <div key={f.feature} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-mono text-slate-200">{f.feature}</span>
                    <span className="text-[11px] text-slate-400">
                      {f.value} (base {f.baseline_mean}) · {f.z_score}σ
                    </span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-purple-500"
                      style={{ width: `${Math.min(100, f.contribution_pct)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-slate-400">No anomaly evaluations recorded for this service.</p>
          )}
        </div>
      </div>

      {/* Anomaly Events Table */}
      <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4">
        <h4 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-300">
          Recent Anomaly Evaluations
        </h4>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="py-2 pr-3">Time</th>
                <th className="py-2 px-2">Service</th>
                <th className="py-2 px-2">Isolation Score</th>
                <th className="py-2 px-2">Z-Score Max</th>
                <th className="py-2 px-2">Predicted Prob</th>
                <th className="py-2 px-2">Flagged</th>
                <th className="py-2 pl-2">Top Driver</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {filtered.slice(0, 15).map((a) => (
                <tr key={a.id} className="hover:bg-slate-800/30">
                  <td className="py-2 pr-3 font-mono text-slate-400">
                    {new Date(a.timestamp).toLocaleTimeString()}
                  </td>
                  <td className="py-2 px-2 font-mono text-white">{a.service}</td>
                  <td className="py-2 px-2 font-mono text-indigo-300">{a.isolation_score.toFixed(2)}</td>
                  <td className="py-2 px-2 font-mono text-slate-200">{a.z_score_max.toFixed(2)}σ</td>
                  <td className="py-2 px-2 font-mono text-amber-300">
                    {Math.round(a.predicted_incident_prob * 100)}%
                  </td>
                  <td className="py-2 px-2">
                    <span
                      className={`rounded px-2 py-0.5 text-[10px] font-bold uppercase ${
                        a.is_anomaly ? 'bg-rose-500/20 text-rose-300' : 'bg-emerald-500/15 text-emerald-300'
                      }`}
                    >
                      {a.is_anomaly ? a.severity : 'normal'}
                    </span>
                  </td>
                  <td className="py-2 pl-2 font-mono text-[11px] text-slate-300">
                    {a.top_features[0]?.feature || '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
