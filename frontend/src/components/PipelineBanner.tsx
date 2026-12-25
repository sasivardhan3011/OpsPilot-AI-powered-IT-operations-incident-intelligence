import { ArrowRight, Bell, BrainCircuit, Cpu, Database, Sparkles } from 'lucide-react'
import type { DashboardSummary } from '../types'

type TabId = 'overview' | 'incidents' | 'anomalies' | 'logs' | 'topology' | 'ai' | 'governance'

interface Props {
  summary: DashboardSummary
  activeTab: TabId
  onSelectTab: (tab: TabId) => void
}

export function PipelineBanner({ summary, activeTab, onSelectTab }: Props) {
  const stages = [
    {
      title: 'Application logs + metrics + deployment events',
      subtitle: `${summary.kpis.total_metrics} metrics · ${summary.kpis.total_logs} logs · ${summary.kpis.deployments_24h} deploys`,
      cta: 'Logs & Deploys →',
      icon: Database,
      gradient: 'from-[#1a2742] to-[#1e2f4f] border-[#2e4570]',
      tab: 'logs' as const,
    },
    {
      title: 'Data processing & feature engineering',
      subtitle: 'Rolling Z-score · EWMA · SLO slope',
      cta: 'Topology & SLO →',
      icon: Cpu,
      gradient: 'from-[#1f3b5c] to-[#23456b] border-[#346194]',
      tab: 'topology' as const,
    },
    {
      title: 'ML anomaly detection engine',
      subtitle: `${summary.kpis.anomalies_flagged} Isolation Forest flags`,
      cta: 'ML Engine →',
      icon: BrainCircuit,
      gradient: 'from-[#283363] to-[#2f3b70] border-[#48579e]',
      tab: 'anomalies' as const,
    },
    {
      title: 'AI investigation & RCA engine',
      subtitle: `Gemini + RAG (${summary.kpis.runbooks_indexed} runbooks)`,
      cta: 'AI Studio →',
      icon: Sparkles,
      gradient: 'from-[#3d2d66] to-[#483578] border-[#694fa8]',
      tab: 'ai' as const,
    },
    {
      title: 'OpsPilot dashboard + notifications',
      subtitle: `${summary.kpis.active_incidents} active · ${summary.kpis.predicted_incidents} predicted`,
      cta: 'Incidents & RCA →',
      icon: Bell,
      gradient: 'from-[#1b5258] to-[#21636a] border-[#318992]',
      tab: 'incidents' as const,
    },
  ]

  return (
    <div className="rounded-xl border border-slate-800/80 bg-[#090f1d]/90 p-3.5 shadow-lg">
      <div className="mb-2.5 flex items-center justify-between">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Intelligence Pipeline Telemetry Flow
        </span>
        <span className="inline-flex items-center gap-1.5 text-[11px] text-emerald-400">
          <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />
          All 5 stages streaming
        </span>
      </div>
      <div className="grid grid-cols-1 items-stretch gap-2 lg:grid-cols-5">
        {stages.map((stage, idx) => {
          const Icon = stage.icon
          const isActive = activeTab === stage.tab
          return (
            <div key={stage.title} className="flex items-stretch gap-1.5">
              <button
                type="button"
                onClick={() => onSelectTab(stage.tab)}
                aria-pressed={isActive}
                className={`group flex h-full w-full cursor-pointer flex-col justify-between rounded-lg border bg-gradient-to-br p-2.5 text-left transition hover:brightness-110 active:scale-[0.99] ${stage.gradient} ${
                  isActive ? 'ring-2 ring-white/80 brightness-110' : ''
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <span className="text-xs font-semibold leading-snug text-white">{stage.title}</span>
                  <Icon className="h-4 w-4 shrink-0 text-white/80 transition group-hover:scale-110" />
                </div>
                <div className="mt-2 space-y-1">
                  <div className="text-[11px] text-slate-200/85">{stage.subtitle}</div>
                  <div className="text-[10px] font-semibold uppercase tracking-wide text-white/75 group-hover:text-white">
                    {isActive ? 'Active View' : stage.cta}
                  </div>
                </div>
              </button>
              {idx < stages.length - 1 && (
                <ArrowRight className="hidden h-3.5 w-3.5 shrink-0 self-center text-slate-600 lg:block" />
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
