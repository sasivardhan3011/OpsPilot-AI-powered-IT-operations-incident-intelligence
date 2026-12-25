import { useState } from 'react'
import { GitBranch, Search, Terminal } from 'lucide-react'
import type { DeploymentEvent, LogEntry } from '../types'

interface Props {
  logs: LogEntry[]
  deployments: DeploymentEvent[]
  services: string[]
  onFilterLogs: (params: { service?: string; level?: string; search?: string }) => Promise<void>
}

export function LogsExplorerTab({ logs, deployments, services, onFilterLogs }: Props) {
  const [service, setService] = useState('')
  const [level, setLevel] = useState('')
  const [search, setSearch] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const applyFilter = async (nextSvc = service, nextLvl = level, nextSearch = search) => {
    setBusy(true)
    setError('')
    try {
      await onFilterLogs({
        service: nextSvc || undefined,
        level: nextLvl || undefined,
        search: nextSearch.trim() || undefined,
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to filter logs')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
      {/* Logs Explorer */}
      <div className="xl:col-span-8 space-y-3 rounded-xl border border-slate-800 bg-[#0d1424] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Terminal className="h-4 w-4 text-teal-400" />
            <h3 className="text-sm font-semibold text-white">Loki & OpenTelemetry Log Stream</h3>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={service}
              onChange={(e) => {
                setService(e.target.value)
                applyFilter(e.target.value, level, search)
              }}
              className="rounded-lg border border-slate-700 bg-[#080d1a] px-2.5 py-1.5 text-xs text-white"
            >
              <option value="">All services</option>
              {services.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            <select
              value={level}
              onChange={(e) => {
                setLevel(e.target.value)
                applyFilter(service, e.target.value, search)
              }}
              className="rounded-lg border border-slate-700 bg-[#080d1a] px-2.5 py-1.5 text-xs text-white"
            >
              <option value="">All levels</option>
              <option value="CRITICAL">CRITICAL</option>
              <option value="ERROR">ERROR</option>
              <option value="WARN">WARN</option>
              <option value="INFO">INFO</option>
            </select>
            <div className="relative flex items-center gap-1.5">
              <div className="relative">
                <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && applyFilter(service, level, search)}
                  placeholder="Search logs..."
                  className="rounded-lg border border-slate-700 bg-[#080d1a] py-1.5 pl-8 pr-3 text-xs text-white placeholder:text-slate-500"
                />
              </div>
              <button
                type="button"
                disabled={busy}
                onClick={() => applyFilter(service, level, search)}
                className="rounded-lg bg-teal-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-teal-500 disabled:opacity-50"
              >
                {busy ? '...' : 'Filter'}
              </button>
              {(service || level || search) && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setService('')
                    setLevel('')
                    setSearch('')
                    applyFilter('', '', '')
                  }}
                  className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-700"
                >
                  Clear
                </button>
              )}
            </div>
          </div>
        </div>
        {error && (
          <div className="rounded border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs text-rose-300">
            {error}
          </div>
        )}

        <div className="max-h-[540px] space-y-1.5 overflow-y-auto rounded-lg border border-slate-800/80 bg-[#060a14] p-3 font-mono text-[11px]">
          {logs.map((log) => {
            const levelStyle =
              log.level === 'CRITICAL'
                ? 'bg-rose-500/20 text-rose-300'
                : log.level === 'ERROR'
                  ? 'bg-red-500/15 text-red-300'
                  : log.level === 'WARN'
                    ? 'bg-amber-500/15 text-amber-300'
                    : 'bg-slate-800 text-slate-300'
            return (
              <div
                key={log.id}
                className="flex flex-wrap items-start gap-2 rounded border border-slate-900 bg-[#0a101f] px-2.5 py-1.5 hover:border-slate-700"
              >
                <span className="text-slate-500">
                  {new Date(log.timestamp).toLocaleTimeString()}
                </span>
                <span className={`rounded px-1.5 py-0.2 font-bold ${levelStyle}`}>{log.level}</span>
                <span className="text-indigo-300">{log.service}</span>
                <span className="rounded bg-slate-800/80 px-1 text-[10px] text-slate-400">
                  {log.source}
                </span>
                {log.trace_id && (
                  <span className="text-[10px] text-teal-400/80">trace={log.trace_id.slice(0, 10)}</span>
                )}
                <span className="flex-1 text-slate-200">{log.message}</span>
              </div>
            )
          })}
        </div>
      </div>

      {/* Deployment Events Timeline */}
      <div className="xl:col-span-4 rounded-xl border border-slate-800 bg-[#0d1424] p-4">
        <div className="mb-3 flex items-center gap-2">
          <GitBranch className="h-4 w-4 text-amber-400" />
          <h3 className="text-sm font-semibold text-white">CI/CD Deployment Events</h3>
        </div>
        <div className="space-y-2.5 max-h-[540px] overflow-y-auto pr-1">
          {deployments.map((dep) => (
            <div key={dep.id} className="rounded-lg border border-slate-800 bg-[#080d1a] p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-xs font-semibold text-white">
                  {dep.service} · {dep.version}
                </span>
                <span
                  className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                    dep.status === 'canary'
                      ? 'bg-amber-500/20 text-amber-300'
                      : 'bg-emerald-500/15 text-emerald-300'
                  }`}
                >
                  {dep.status}
                </span>
              </div>
              <p className="mt-1 text-xs text-slate-300">{dep.summary}</p>
              <div className="mt-2 flex items-center justify-between font-mono text-[10px] text-slate-500">
                <span>sha: {dep.commit_sha.slice(0, 7)} · {dep.author}</span>
                <span>{new Date(dep.timestamp).toLocaleTimeString()}</span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
