import { useEffect, useState } from 'react'
import {
  BookPlus,
  Bot,
  CheckCircle2,
  ClipboardCopy,
  Download,
  FileSearch,
  GitCommit,
  Sparkles,
  Terminal,
  Wrench,
} from 'lucide-react'
import type { DraftRunbook, Incident, InvestigationRun, Runbook, UserRole } from '../types'

interface Props {
  incidents: Incident[]
  selectedIncidentId: number | null
  onSelectIncident: (id: number) => void
  userRole: UserRole
  onUpdateStatus: (id: number, status: string) => Promise<void>
  onRunRca: (id: number) => Promise<void>
  onDownloadPostmortem: (id: number) => Promise<void>
  onInvestigate: (id: number) => Promise<InvestigationRun>
  onLoadInvestigation: (id: number) => Promise<InvestigationRun | null>
  onDraftRunbook: (id: number) => Promise<DraftRunbook>
  onApproveRunbookDraft: (body: Omit<Runbook, 'id' | 'updated_at'>) => Promise<void>
}

export function IncidentsRcaTab({
  incidents,
  selectedIncidentId,
  onSelectIncident,
  userRole,
  onUpdateStatus,
  onRunRca,
  onDownloadPostmortem,
  onInvestigate,
  onLoadInvestigation,
  onDraftRunbook,
  onApproveRunbookDraft,
}: Props) {
  const [busyAction, setBusyAction] = useState<string | null>(null)
  const [actionError, setActionError] = useState('')
  const [copiedCmd, setCopiedCmd] = useState<string | null>(null)
  const [investigation, setInvestigation] = useState<InvestigationRun | null>(null)
  const [draftRb, setDraftRb] = useState<DraftRunbook | null>(null)
  const canMutate = userRole === 'admin' || userRole === 'sre'
  const busy = busyAction !== null

  const active = incidents.find((i) => i.id === selectedIncidentId) || incidents[0] || null

  useEffect(() => {
    setDraftRb(null)
    setActionError('')
    if (!active) {
      setInvestigation(null)
      return
    }
    onLoadInvestigation(active.id)
      .then(setInvestigation)
      .catch(() => setInvestigation(null))
  }, [active?.id, onLoadInvestigation])

  const copyCommand = (cmd: string) => {
    const finish = () => {
      setCopiedCmd(cmd)
      setTimeout(() => setCopiedCmd(null), 1800)
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(cmd).then(finish).catch(() => {
        const ta = document.createElement('textarea')
        ta.value = cmd
        ta.style.position = 'fixed'
        ta.style.opacity = '0'
        document.body.appendChild(ta)
        ta.select()
        document.execCommand('copy')
        document.body.removeChild(ta)
        finish()
      })
    } else {
      const ta = document.createElement('textarea')
      ta.value = cmd
      ta.style.position = 'fixed'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      document.execCommand('copy')
      document.body.removeChild(ta)
      finish()
    }
  }

  const runAction = async (key: string, fn: () => Promise<void>) => {
    setBusyAction(key)
    setActionError('')
    try {
      await fn()
    } catch (err) {
      setActionError(err instanceof Error ? err.message : `Action '${key}' failed`)
    } finally {
      setBusyAction(null)
    }
  }

  const handleInvestigate = () =>
    active &&
    runAction('agent', async () => {
      const res = await onInvestigate(active.id)
      setInvestigation(res)
    })

  const handleDraftRunbook = () =>
    active &&
    runAction('draft', async () => {
      const res = await onDraftRunbook(active.id)
      setDraftRb(res)
    })

  const handleApproveDraft = () =>
    draftRb &&
    runAction('approve', async () => {
      await onApproveRunbookDraft({
        title: draftRb.title,
        service: draftRb.service,
        category: draftRb.category,
        symptoms: draftRb.symptoms,
        root_cause_pattern: draftRb.root_cause_pattern,
        remediation_steps: draftRb.remediation_steps,
        rollback_command: draftRb.rollback_command,
        tags: draftRb.tags,
      })
      setDraftRb(null)
    })

  const handleRca = () => active && runAction('rca', () => onRunRca(active.id))

  const handleStatus = (status: string) => active && runAction(status, () => onUpdateStatus(active.id, status))

  const handlePostmortem = () => active && runAction('postmortem', () => onDownloadPostmortem(active.id))

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
      {/* Left Incident List */}
      <div className="lg:col-span-4 space-y-2.5">
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-3">
          <h3 className="text-sm font-semibold text-white">Incidents Queue ({incidents.length})</h3>
          <p className="text-[11px] text-slate-400">Select an incident to inspect AI Root Cause Analysis</p>
        </div>
        <div className="max-h-[700px] space-y-2 overflow-y-auto pr-1">
          {incidents.map((inc) => {
            const isSelected = active?.id === inc.id
            return (
              <button
                key={inc.id}
                onClick={() => onSelectIncident(inc.id)}
                className={`w-full rounded-xl border p-3.5 text-left transition ${
                  isSelected
                    ? 'border-indigo-500 bg-indigo-500/10'
                    : 'border-slate-800 bg-[#0d1424] hover:border-slate-700'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[11px] text-indigo-300">#{inc.id} · {inc.service}</span>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                      inc.status === 'resolved'
                        ? 'bg-emerald-500/20 text-emerald-300'
                        : inc.severity === 'critical'
                          ? 'bg-rose-500/20 text-rose-300'
                          : 'bg-amber-500/20 text-amber-300'
                    }`}
                  >
                    {inc.status}
                  </span>
                </div>
                <div className="mt-1 text-xs font-semibold text-white">{inc.title}</div>
                <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-400">
                  <span>{inc.predicted ? 'Predictive Alert' : 'Reactive Alert'}</span>
                  <span>ML Score: {(inc.anomaly_score * 100).toFixed(0)}%</span>
                </div>
              </button>
            )
          })}
        </div>
      </div>

      {/* Right RCA Investigation Panel */}
      <div className="lg:col-span-8">
        {!active ? (
          <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-8 text-center text-sm text-slate-400">
            No incidents recorded yet.
          </div>
        ) : (
          <div className="space-y-4 rounded-xl border border-slate-800 bg-[#0d1424] p-5">
            {/* Header */}
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded bg-indigo-500/20 px-2 py-0.5 font-mono text-xs text-indigo-300">
                    {active.service}
                  </span>
                  <span className="rounded bg-slate-800 px-2 py-0.5 text-xs uppercase text-slate-200">
                    {active.severity}
                  </span>
                  {active.predicted && (
                    <span className="rounded bg-amber-500/20 px-2 py-0.5 text-xs font-medium text-amber-300">
                      Predicted Pre-Breach
                    </span>
                  )}
                </div>
                <h2 className="mt-2 text-lg font-bold text-white">{active.title}</h2>
                <p className="mt-1 text-xs text-slate-400">{active.summary}</p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={handlePostmortem}
                  disabled={busy}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-slate-700 disabled:opacity-50"
                >
                  <Download className="h-3.5 w-3.5" />
                  {busyAction === 'postmortem' ? 'Exporting...' : 'Postmortem (.md)'}
                </button>
                {canMutate && (
                  <>
                    <button
                      type="button"
                      onClick={handleInvestigate}
                      disabled={busy}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-indigo-500 disabled:opacity-50"
                    >
                      <Bot className="h-3.5 w-3.5" />
                      {busyAction === 'agent' ? 'Investigating...' : 'Run Agent'}
                    </button>
                    <button
                      type="button"
                      onClick={handleDraftRunbook}
                      disabled={busy}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/10 px-3 py-1.5 text-xs font-medium text-indigo-200 hover:bg-indigo-500/20 disabled:opacity-50"
                    >
                      <BookPlus className="h-3.5 w-3.5" />
                      {busyAction === 'draft' ? 'Drafting...' : 'Draft Runbook'}
                    </button>
                    <button
                      type="button"
                      onClick={handleRca}
                      disabled={busy}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-purple-600 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-purple-500 disabled:opacity-50"
                    >
                      <Sparkles className="h-3.5 w-3.5" />
                      {busyAction === 'rca' ? 'Analyzing...' : active.rca_report ? 'Re-run AI RCA' : 'Run AI RCA'}
                    </button>
                    {active.status !== 'mitigated' && active.status !== 'resolved' && (
                      <button
                        type="button"
                        onClick={() => handleStatus('mitigated')}
                        disabled={busy}
                        className="rounded-lg border border-teal-600/50 bg-teal-500/10 px-3 py-1.5 text-xs font-medium text-teal-300 hover:bg-teal-500/20 disabled:opacity-50"
                      >
                        {busyAction === 'mitigated' ? 'Updating...' : 'Mark Mitigated'}
                      </button>
                    )}
                    {active.status !== 'resolved' && (
                      <button
                        type="button"
                        onClick={() => handleStatus('resolved')}
                        disabled={busy}
                        className="inline-flex items-center gap-1 rounded-lg border border-emerald-600/50 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-300 hover:bg-emerald-500/20 disabled:opacity-50"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        {busyAction === 'resolved' ? 'Resolving...' : 'Resolve'}
                      </button>
                    )}
                  </>
                )}
              </div>
            </div>
            {actionError && (
              <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                {actionError}
              </div>
            )}

            {/* Structured RCA Content */}
            {active.rca_report ? (
              <div className="space-y-4">
                <div className="rounded-xl border border-purple-500/30 bg-gradient-to-br from-[#191633] to-[#12192e] p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-purple-300">
                      <Sparkles className="h-4 w-4" />
                      Evidence-Based Root Cause ({active.rca_report.analysis_mode})
                    </span>
                    <span className="rounded-full bg-purple-500/20 px-2.5 py-0.5 text-xs font-bold text-purple-200">
                      Confidence: {Math.round(active.rca_report.confidence * 100)}%
                    </span>
                  </div>
                  <p className="mt-2 text-sm font-medium text-white">{active.rca_report.root_cause}</p>
                  <p className="mt-1.5 text-xs text-slate-300">{active.rca_report.executive_summary}</p>
                </div>

                {/* Contributing Factors & Correlated Deployments */}
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <div className="rounded-lg border border-slate-800 bg-[#080d1a] p-3.5">
                    <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-200">
                      <FileSearch className="h-3.5 w-3.5 text-indigo-400" />
                      Contributing Factors
                    </h4>
                    <ul className="space-y-1.5 text-xs text-slate-300">
                      {active.rca_report.contributing_factors.map((f, idx) => (
                        <li key={idx} className="flex items-start gap-2">
                          <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                          <span>{f}</span>
                        </li>
                      ))}
                    </ul>
                  </div>

                  <div className="rounded-lg border border-slate-800 bg-[#080d1a] p-3.5">
                    <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-200">
                      <GitCommit className="h-3.5 w-3.5 text-amber-400" />
                      Correlated Deployments
                    </h4>
                    {active.rca_report.correlated_deployments.length === 0 ? (
                      <p className="text-xs text-slate-400">No deployments within lookback window.</p>
                    ) : (
                      <ul className="space-y-1.5 text-xs text-slate-300">
                        {active.rca_report.correlated_deployments.map((d, idx) => (
                          <li key={idx} className="font-mono text-[11px] text-amber-200/90">
                            {d}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>

                {/* Evidence Citations */}
                <div className="rounded-lg border border-slate-800 bg-[#080d1a] p-3.5">
                  <h4 className="mb-2.5 text-xs font-semibold text-slate-200">
                    Telemetry & RAG Evidence Citations
                  </h4>
                  <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                    {active.rca_report.evidence_citations.map((ev, idx) => (
                      <div key={idx} className="rounded border border-slate-800/80 bg-[#0d1424] p-2.5">
                        <div className="flex items-center justify-between">
                          <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] uppercase text-indigo-300">
                            {ev.source_type} · {ev.reference_id}
                          </span>
                          <span className="text-[10px] text-slate-400">
                            rel {(ev.relevance_score * 100).toFixed(0)}%
                          </span>
                        </div>
                        <p className="mt-1.5 text-[11px] text-slate-300">{ev.summary}</p>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Recommended Fixes + Rollback */}
                <div className="rounded-lg border border-teal-500/30 bg-[#08161a] p-4">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <h4 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-teal-300">
                      <Wrench className="h-4 w-4" />
                      Recommended Remediation Plan
                    </h4>
                    <button
                      onClick={() => copyCommand(active.rca_report!.rollback_command)}
                      className="inline-flex items-center gap-1.5 rounded border border-rose-500/40 bg-rose-500/10 px-2.5 py-1 font-mono text-[11px] text-rose-200 hover:bg-rose-500/20"
                    >
                      <Terminal className="h-3 w-3" />
                      {copiedCmd === active.rca_report.rollback_command ? 'Copied Rollback!' : 'Copy Rollback Command'}
                    </button>
                  </div>
                  <div className="space-y-2">
                    {active.rca_report.recommended_fixes.map((fix) => (
                      <div
                        key={fix.step}
                        className="flex flex-col justify-between gap-2 rounded-lg border border-slate-800 bg-[#0b1322] p-3 md:flex-row md:items-center"
                      >
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="flex h-5 w-5 items-center justify-center rounded-full bg-teal-500/20 text-[11px] font-bold text-teal-300">
                              {fix.step}
                            </span>
                            <span className="text-xs font-semibold text-white">{fix.title}</span>
                            <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase text-slate-300">
                              risk: {fix.risk_level}
                            </span>
                          </div>
                          <p className="mt-1 font-mono text-[11px] text-teal-200/90">{fix.command_or_action}</p>
                          <p className="mt-0.5 text-[11px] text-slate-400">Impact: {fix.expected_impact}</p>
                        </div>
                        <button
                          onClick={() => copyCommand(fix.command_or_action)}
                          className="inline-flex shrink-0 items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] text-slate-200 hover:bg-slate-700"
                        >
                          <ClipboardCopy className="h-3 w-3" />
                          {copiedCmd === fix.command_or_action ? 'Copied' : 'Copy'}
                        </button>
                      </div>
                    ))}
                  </div>
                  <div className="mt-3 border-t border-slate-800 pt-2.5">
                    <span className="text-[11px] font-semibold text-slate-300">Post-Fix Verification:</span>
                    <ul className="mt-1 space-y-1 text-[11px] text-slate-400">
                      {active.rca_report.verification_steps.map((v, idx) => (
                        <li key={idx}>• {v}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              </div>
            ) : (
              <div className="rounded-lg border border-slate-800 bg-[#080d1a] p-6 text-center">
                <p className="text-xs text-slate-400">
                  No RCA generated for this incident yet. Click &ldquo;Run AI RCA&rdquo; to execute RAG retrieval &amp; evidence correlation.
                </p>
              </div>
            )}

            {/* Multi-Step AI Investigator Agent Timeline */}
            {investigation && (
              <div className="rounded-xl border border-indigo-500/30 bg-[#091021] p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Bot className="h-4 w-4 text-indigo-400" />
                    <h4 className="text-xs font-semibold uppercase tracking-wider text-indigo-300">
                      Autonomous Investigator Trace ({investigation.mode})
                    </h4>
                  </div>
                  <span className="font-mono text-[11px] text-slate-400">
                    {investigation.steps.length} tool steps · {investigation.total_duration_ms}ms · conf{' '}
                    {Math.round(investigation.confidence * 100)}%
                  </span>
                </div>
                <div className="rounded-lg border border-indigo-500/20 bg-[#0c152d] p-3 text-xs text-slate-100">
                  <span className="font-semibold text-indigo-300">Verdict: </span>
                  {investigation.final_verdict}
                </div>
                <div className="space-y-2">
                  {investigation.steps.map((st) => (
                    <div
                      key={st.step}
                      className="flex items-start gap-2.5 rounded-lg border border-slate-800/80 bg-[#070b15] p-2.5 text-xs"
                    >
                      <span
                        className={`mt-1 h-2 w-2 shrink-0 rounded-full ${
                          st.status === 'critical'
                            ? 'bg-rose-400'
                            : st.status === 'warning'
                              ? 'bg-amber-400'
                              : 'bg-emerald-400'
                        }`}
                      />
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-[11px] font-semibold text-white">
                            {st.step}. {st.tool_name}
                          </span>
                          <span className="font-mono text-[10px] text-slate-500">{st.duration_ms}ms</span>
                        </div>
                        <p className="mt-0.5 text-[11px] text-slate-400">{st.thought}</p>
                        <p className="mt-0.5 font-mono text-[11px] text-slate-200 break-words">{st.observation}</p>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* AI Auto-Runbook Draft Approval Card */}
            {draftRb && (
              <div className="rounded-xl border border-teal-500/40 bg-[#08171c] p-4 space-y-2.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-teal-300">
                    <BookPlus className="h-4 w-4" />
                    AI-Drafted Runbook ({draftRb.mode})
                  </span>
                  <div className="flex gap-2">
                    <button
                      onClick={() => setDraftRb(null)}
                      className="rounded border border-slate-700 px-2.5 py-1 text-[11px] text-slate-300 hover:bg-slate-800"
                    >
                      Dismiss
                    </button>
                    <button
                      onClick={handleApproveDraft}
                      disabled={busy}
                      className="rounded bg-teal-600 px-3 py-1 text-[11px] font-semibold text-white hover:bg-teal-500"
                    >
                      Approve &amp; Index into RAG
                    </button>
                  </div>
                </div>
                <div className="font-semibold text-white">{draftRb.title}</div>
                <div className="text-[11px] text-slate-300">
                  <span className="text-slate-400">Symptoms:</span> {draftRb.symptoms}
                </div>
                <div className="text-[11px] text-slate-300">
                  <span className="text-slate-400">Root Cause Pattern:</span> {draftRb.root_cause_pattern}
                </div>
                <ol className="list-decimal pl-4 space-y-0.5 text-[11px] text-teal-200">
                  {draftRb.remediation_steps.map((s, idx) => (
                    <li key={idx}>{s}</li>
                  ))}
                </ol>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
