import { useState } from 'react'
import {
  CheckCircle2,
  Database,
  ImageUp,
  Layers,
  RefreshCw,
  Search,
  Sparkles,
  Terminal,
  Zap,
} from 'lucide-react'
import type {
  AiStatus,
  AiTestResult,
  AlertCorrelationReport,
  HybridMatch,
  MultimodalAnalysis,
  RagStatus,
  UserRole,
} from '../types'

interface Props {
  aiStatus: AiStatus | null
  ragStatus: RagStatus | null
  correlations: AlertCorrelationReport | null
  analyses: MultimodalAnalysis[]
  userRole: UserRole
  onTestGemini: () => Promise<AiTestResult>
  onReindexRag: () => Promise<void>
  onSearchRag: (q: string) => Promise<HybridMatch[]>
  onAnalyzeMultimodal: (rawText: string, file?: File | null) => Promise<MultimodalAnalysis>
  onOpenIncident: (id: number) => void
}

export function AiStudioTab({
  aiStatus,
  ragStatus,
  correlations,
  analyses,
  userRole,
  onTestGemini,
  onReindexRag,
  onSearchRag,
  onAnalyzeMultimodal,
  onOpenIncident,
}: Props) {
  const canMutate = userRole === 'admin' || userRole === 'sre'
  const [testResult, setTestResult] = useState<AiTestResult | null>(null)
  const [testing, setTesting] = useState(false)
  const [reindexing, setReindexing] = useState(false)

  const [rawText, setRawText] = useState('')
  const [imageFile, setImageFile] = useState<File | null>(null)
  const [analyzing, setAnalyzing] = useState(false)
  const [latestResult, setLatestResult] = useState<MultimodalAnalysis | null>(null)
  const [mmError, setMmError] = useState('')

  const [ragQuery, setRagQuery] = useState('HikariPool connection timeout')
  const [ragMatches, setRagMatches] = useState<HybridMatch[]>([])
  const [searching, setSearching] = useState(false)

  const handleTest = async () => {
    setTesting(true)
    try {
      const res = await onTestGemini()
      setTestResult(res)
    } catch (err) {
      setTestResult({
        ok: false,
        provider: 'google_gemini',
        model: aiStatus?.model || 'gemini-3.5-flash-lite',
        latency_ms: null,
        detail: err instanceof Error ? err.message : 'Test request failed',
      })
    } finally {
      setTesting(false)
    }
  }

  const handleReindex = async () => {
    setReindexing(true)
    try {
      await onReindexRag()
    } catch (err) {
      setMmError(err instanceof Error ? err.message : 'Reindex failed')
    } finally {
      setReindexing(false)
    }
  }

  const handleAnalyze = async (e: React.FormEvent) => {
    e.preventDefault()
    setMmError('')
    if (!rawText.trim() && !imageFile) {
      setMmError('Paste a stack trace/log snippet or upload a screenshot image.')
      return
    }
    setAnalyzing(true)
    try {
      const res = await onAnalyzeMultimodal(rawText, imageFile)
      setLatestResult(res)
      setRawText('')
      setImageFile(null)
    } catch (err) {
      setMmError(err instanceof Error ? err.message : 'Analysis failed')
    } finally {
      setAnalyzing(false)
    }
  }

  const handleRagSearch = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!ragQuery.trim()) return
    setSearching(true)
    try {
      const res = await onSearchRag(ragQuery)
      setRagMatches(res)
    } catch (err) {
      setMmError(err instanceof Error ? err.message : 'RAG search failed')
    } finally {
      setSearching(false)
    }
  }

  const activeDiagnosis = latestResult || analyses[0] || null

  return (
    <div className="space-y-5">
      {/* 1. Gemini API & Vector RAG Diagnostics Header */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-purple-500/30 bg-gradient-to-br from-[#16132e] to-[#0d1424] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-purple-400" />
                <h3 className="text-sm font-semibold text-white">Google Gemini Engine Status</h3>
              </div>
              <p className="mt-0.5 text-[11px] text-slate-400">
                Add <span className="font-mono text-slate-200">GEMINI_API_KEY</span> to{' '}
                <span className="font-mono text-slate-200">.env</span> (never commit keys to git) and restart backend.
              </p>
            </div>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                aiStatus?.configured
                  ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                  : 'border-amber-500/40 bg-amber-500/15 text-amber-300'
              }`}
            >
              {aiStatus?.configured ? 'GEMINI LIVE' : 'OFFLINE FALLBACK'}
            </span>
          </div>

          <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
            <div className="rounded-lg border border-slate-800 bg-[#080d1a] p-2.5">
              <div className="text-[10px] text-slate-400">Reasoning Model</div>
              <div className="font-mono font-semibold text-purple-200">
                {aiStatus?.model || 'gemini-3.8-flash'}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#080d1a] p-2.5">
              <div className="text-[10px] text-slate-400">Embedding Model</div>
              <div className="font-mono font-semibold text-indigo-200">
                {aiStatus?.embedding_model || 'gemini-embedding-001'}
              </div>
            </div>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            {canMutate && (
              <button
                onClick={handleTest}
                disabled={testing}
                className="inline-flex items-center gap-1.5 rounded-lg bg-purple-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-purple-500 disabled:opacity-50"
              >
                <Zap className="h-3.5 w-3.5" />
                {testing ? 'Testing...' : 'Test Gemini Connection'}
              </button>
            )}
            {testResult && (
              <span
                className={`text-xs ${testResult.ok ? 'text-emerald-300' : 'text-amber-300'}`}
              >
                {testResult.detail}
                {testResult.latency_ms !== null ? ` (${testResult.latency_ms}ms)` : ''}
              </span>
            )}
          </div>
        </div>

        {/* Vector RAG Status */}
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 flex flex-col justify-between">
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Database className="h-4 w-4 text-teal-400" />
                <h3 className="text-sm font-semibold text-white">Hybrid Semantic Vector RAG &amp; Memory</h3>
              </div>
              <span
                className={`rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase ${
                  ragStatus?.semantic_active
                    ? 'border-teal-500/40 bg-teal-500/15 text-teal-300'
                    : 'border-slate-700 bg-slate-800 text-slate-300'
                }`}
              >
                {ragStatus?.semantic_active ? 'VECTOR + TF-IDF' : 'TF-IDF READY'}
              </span>
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
              <div className="rounded-lg border border-slate-800 bg-[#080d1a] p-2.5">
                <div className="text-[10px] text-slate-400">Runbooks Embedded</div>
                <div className="font-mono text-sm font-bold text-white">
                  {ragStatus?.runbooks_embedded ?? 0} / {ragStatus?.runbooks_total ?? 0}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-[#080d1a] p-2.5">
                <div className="text-[10px] text-slate-400">Resolved Incident Memory</div>
                <div className="font-mono text-sm font-bold text-white">
                  {ragStatus?.incident_memories_embedded ?? 0} / {ragStatus?.incident_memories_total ?? 0}
                </div>
              </div>
            </div>
          </div>
          {canMutate && (
            <button
              onClick={handleReindex}
              disabled={reindexing}
              className="mt-3 inline-flex w-fit items-center gap-1.5 rounded-lg bg-teal-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-500 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${reindexing ? 'animate-spin' : ''}`} />
              {reindexing ? 'Reindexing...' : 'Reindex Vector RAG & Incident Memory'}
            </button>
          )}
        </div>
      </div>

      {/* 2. Multimodal Screenshot / Error Log Analyzer */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <form
          onSubmit={handleAnalyze}
          className="lg:col-span-6 space-y-3 rounded-xl border border-slate-800 bg-[#0d1424] p-4"
        >
          <div className="flex items-center gap-2">
            <ImageUp className="h-4 w-4 text-indigo-400" />
            <div>
              <h3 className="text-sm font-semibold text-white">Multimodal Error &amp; Screenshot Analyzer</h3>
              <p className="text-[11px] text-slate-400">
                Upload a Grafana/K8s/terminal screenshot (PNG/JPEG/WebP) or paste stack traces for Gemini triage.
              </p>
            </div>
          </div>

          <label className="flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed border-slate-700 bg-[#080d1a] px-4 py-4 text-center transition hover:border-indigo-500">
            <ImageUp className="h-5 w-5 text-indigo-400" />
            <span className="mt-1 text-xs text-slate-200">
              {imageFile ? `Selected: ${imageFile.name}` : 'Click to attach screenshot (optional, max 8 MB)'}
            </span>
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp"
              className="hidden"
              onChange={(e) => setImageFile(e.target.files?.[0] || null)}
            />
          </label>

          <textarea
            rows={4}
            value={rawText}
            onChange={(e) => setRawText(e.target.value)}
            placeholder="Paste stack trace, kubectl describe pod output, or error logs..."
            className="w-full rounded-lg border border-slate-700 bg-[#080d1a] p-3 font-mono text-xs text-white placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none"
          />

          {mmError && (
            <div className="rounded border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs text-rose-300">
              {mmError}
            </div>
          )}

          {canMutate ? (
            <button
              type="submit"
              disabled={analyzing}
              className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-indigo-600 to-purple-600 py-2 text-xs font-semibold text-white hover:brightness-110 disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {analyzing ? 'Analyzing with Gemini...' : 'Analyze Error Artifact'}
            </button>
          ) : (
            <p className="text-[11px] text-slate-400">Read-only viewer role cannot run multimodal triage.</p>
          )}
        </form>

        <div className="lg:col-span-6 rounded-xl border border-slate-800 bg-[#0d1424] p-4">
          <h3 className="mb-3 text-sm font-semibold text-white">Latest Multimodal Diagnosis</h3>
          {!activeDiagnosis ? (
            <p className="text-xs text-slate-400">
              No analyses run yet. Upload a screenshot or paste a stack trace on the left.
            </p>
          ) : (
            <div className="space-y-3 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded bg-indigo-500/20 px-2 py-0.5 font-mono text-indigo-300">
                  {activeDiagnosis.detected_service}
                </span>
                <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-200">
                  {activeDiagnosis.error_category}
                </span>
                <span className="rounded bg-rose-500/20 px-2 py-0.5 uppercase font-bold text-rose-300">
                  {activeDiagnosis.severity}
                </span>
                <span className="rounded bg-purple-500/20 px-2 py-0.5 text-purple-200">
                  {activeDiagnosis.mode} · {Math.round(activeDiagnosis.confidence * 100)}%
                </span>
              </div>
              <p className="rounded-lg border border-slate-800 bg-[#080d1a] p-3 text-slate-200">
                {activeDiagnosis.root_cause_hypothesis}
              </p>
              <div>
                <div className="mb-1 text-[11px] font-semibold text-slate-400">Key Signals</div>
                <ul className="space-y-1 text-slate-300">
                  {activeDiagnosis.key_signals.map((sig, i) => (
                    <li key={i} className="flex items-center gap-1.5">
                      <CheckCircle2 className="h-3.5 w-3.5 text-teal-400 shrink-0" />
                      {sig}
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <div className="mb-1 text-[11px] font-semibold text-slate-400">Recommended Commands</div>
                <div className="space-y-1">
                  {activeDiagnosis.recommended_commands.map((cmd, i) => (
                    <div
                      key={i}
                      className="flex items-center gap-1.5 rounded bg-[#060a14] px-2.5 py-1.5 font-mono text-[11px] text-teal-300"
                    >
                      <Terminal className="h-3 w-3 shrink-0" />
                      <span className="truncate">{cmd}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* 3. Smart Alert Correlation & Hybrid RAG Search */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Layers className="h-4 w-4 text-amber-400" />
              <div>
                <h3 className="text-sm font-semibold text-white">Smart Alert Correlation Clusters</h3>
                <p className="text-[11px] text-slate-400">
                  Groups cascading failures across dependent services to reduce alert fatigue.
                </p>
              </div>
            </div>
            {correlations && (
              <span className="rounded bg-amber-500/20 px-2 py-0.5 text-[11px] font-semibold text-amber-300">
                Noise cut: {correlations.noise_reduction_pct}%
              </span>
            )}
          </div>
          <div className="space-y-2.5">
            {!correlations || correlations.clusters.length === 0 ? (
              <p className="text-xs text-slate-400">No active incidents to correlate.</p>
            ) : (
              correlations.clusters.map((clu) => (
                <div key={clu.cluster_id} className="rounded-lg border border-slate-800 bg-[#080d1a] p-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono font-semibold text-white">
                      {clu.cluster_id} · Root: <span className="text-amber-300">{clu.root_service}</span>
                    </span>
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                      {clu.alert_count} alert(s) · {clu.analysis_mode}
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-300">{clu.summary}</p>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {clu.incident_ids.map((id) => (
                      <button
                        key={id}
                        onClick={() => onOpenIncident(id)}
                        className="rounded border border-indigo-500/40 bg-indigo-500/10 px-2 py-0.5 font-mono text-[10px] text-indigo-300 hover:bg-indigo-500/20"
                      >
                        Open Incident #{id}
                      </button>
                    ))}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Hybrid Semantic Search */}
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4">
          <div className="mb-3 flex items-center gap-2">
            <Search className="h-4 w-4 text-teal-400" />
            <div>
              <h3 className="text-sm font-semibold text-white">Hybrid Semantic RAG Search</h3>
              <p className="text-[11px] text-slate-400">
                Query both Runbooks &amp; Resolved Incident Memory with combined vector + TF-IDF scoring.
              </p>
            </div>
          </div>
          <form onSubmit={handleRagSearch} className="mb-3 flex gap-2">
            <input
              value={ragQuery}
              onChange={(e) => setRagQuery(e.target.value)}
              placeholder="Search symptoms, errors, or past incidents..."
              className="flex-1 rounded-lg border border-slate-700 bg-[#080d1a] px-3 py-1.5 text-xs text-white"
            />
            <button
              type="submit"
              disabled={searching}
              className="rounded-lg bg-teal-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-500"
            >
              {searching ? 'Searching...' : 'Search'}
            </button>
          </form>
          <div className="max-h-56 space-y-2 overflow-y-auto">
            {ragMatches.length === 0 ? (
              <p className="text-xs text-slate-500">Run a query above to inspect semantic + lexical matches.</p>
            ) : (
              ragMatches.map((m) => (
                <div key={`${m.source}-${m.source_id}`} className="rounded-lg border border-slate-800 bg-[#080d1a] p-2.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-white">
                      [{m.source === 'runbook' ? 'RUNBOOK' : 'MEMORY'}] {m.title}
                    </span>
                    <span className="font-mono text-[10px] text-teal-300">
                      {(m.score * 100).toFixed(0)}% (sem {m.semantic_score.toFixed(2)} · lex {m.lexical_score.toFixed(2)})
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-400">{m.summary}</p>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
