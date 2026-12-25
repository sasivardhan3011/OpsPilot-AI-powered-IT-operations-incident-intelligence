import { useState } from 'react'
import { BookOpen, Plus, ShieldCheck, Users } from 'lucide-react'
import type { AuditLogItem, Runbook, User, UserRole } from '../types'

interface Props {
  runbooks: Runbook[]
  users: User[]
  auditLogs: AuditLogItem[]
  userRole: UserRole
  onCreateRunbook: (body: Omit<Runbook, 'id' | 'updated_at'>) => Promise<void>
  onUpdateRole: (userId: number, role: UserRole) => Promise<void>
}

export function RunbooksGovernanceTab({
  runbooks,
  users,
  auditLogs,
  userRole,
  onCreateRunbook,
  onUpdateRole,
}: Props) {
  const [showForm, setShowForm] = useState(false)
  const [title, setTitle] = useState('')
  const [service, setService] = useState('checkout-api')
  const [category, setCategory] = useState('reliability')
  const [symptoms, setSymptoms] = useState('')
  const [pattern, setPattern] = useState('')
  const [stepsText, setStepsText] = useState('')
  const [rollback, setRollback] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const canMutate = userRole === 'admin' || userRole === 'sre'
  const isAdmin = userRole === 'admin'

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!title.trim() || !symptoms.trim()) return
    setSaving(true)
    setError('')
    try {
      await onCreateRunbook({
        title,
        service,
        category,
        symptoms,
        root_cause_pattern: pattern,
        remediation_steps: stepsText
          .split('\n')
          .map((s) => s.trim())
          .filter(Boolean),
        rollback_command: rollback,
        tags: `${service},${category}`,
      })
      setTitle('')
      setSymptoms('')
      setPattern('')
      setStepsText('')
      setRollback('')
      setShowForm(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save runbook')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-5">
      {/* RAG Runbooks Knowledge Base */}
      <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-purple-400" />
            <div>
              <h3 className="text-sm font-semibold text-white">RAG Knowledge Base (SRE Runbooks)</h3>
              <p className="text-xs text-slate-400">
                Indexed via Hybrid Vector RAG (Gemini embeddings + TF-IDF) to ground AI Root Cause Analysis
              </p>
            </div>
          </div>
          {canMutate && (
            <button
              type="button"
              onClick={() => setShowForm((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-purple-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-purple-500"
            >
              <Plus className="h-3.5 w-3.5" />
              {showForm ? 'Close Form' : 'Add Runbook'}
            </button>
          )}
        </div>
        {error && (
          <div className="mb-3 rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            {error}
          </div>
        )}

        {showForm && (
          <form onSubmit={handleSubmit} className="mb-4 grid grid-cols-1 gap-3 rounded-lg border border-slate-700 bg-[#080d1a] p-4 md:grid-cols-2">
            <input
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Runbook title"
              className="rounded border border-slate-700 bg-[#0d1424] px-3 py-2 text-xs text-white"
            />
            <div className="flex gap-2">
              <input
                value={service}
                onChange={(e) => setService(e.target.value)}
                placeholder="Service"
                className="w-1/2 rounded border border-slate-700 bg-[#0d1424] px-3 py-2 text-xs text-white"
              />
              <input
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                placeholder="Category"
                className="w-1/2 rounded border border-slate-700 bg-[#0d1424] px-3 py-2 text-xs text-white"
              />
            </div>
            <input
              required
              value={symptoms}
              onChange={(e) => setSymptoms(e.target.value)}
              placeholder="Observable symptoms (metrics/log patterns)"
              className="rounded border border-slate-700 bg-[#0d1424] px-3 py-2 text-xs text-white"
            />
            <input
              required
              value={pattern}
              onChange={(e) => setPattern(e.target.value)}
              placeholder="Root cause pattern"
              className="rounded border border-slate-700 bg-[#0d1424] px-3 py-2 text-xs text-white"
            />
            <textarea
              rows={3}
              value={stepsText}
              onChange={(e) => setStepsText(e.target.value)}
              placeholder="Remediation steps (one per line)"
              className="rounded border border-slate-700 bg-[#0d1424] px-3 py-2 text-xs text-white"
            />
            <div className="flex flex-col justify-between gap-2">
              <input
                value={rollback}
                onChange={(e) => setRollback(e.target.value)}
                placeholder="Rollback command (e.g. kubectl rollout undo ...)"
                className="rounded border border-slate-700 bg-[#0d1424] px-3 py-2 font-mono text-xs text-white"
              />
              <button
                type="submit"
                disabled={saving}
                className="rounded-lg bg-teal-600 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-500 disabled:opacity-50"
              >
                {saving ? 'Saving & Embedding...' : 'Save & Index into RAG'}
              </button>
            </div>
          </form>
        )}

        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {runbooks.map((rb) => (
            <div key={rb.id} className="rounded-lg border border-slate-800 bg-[#080d1a] p-3.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-white">{rb.title}</span>
                <span className="rounded bg-indigo-500/20 px-2 py-0.5 font-mono text-[10px] text-indigo-300">
                  {rb.service} · {rb.category}
                </span>
              </div>
              <p className="mt-1.5 text-[11px] text-slate-400">
                <span className="text-slate-300 font-medium">Symptoms:</span> {rb.symptoms}
              </p>
              <p className="mt-1 text-[11px] text-slate-300">
                <span className="text-purple-300 font-medium">Root Cause:</span> {rb.root_cause_pattern}
              </p>
              {rb.rollback_command && (
                <div className="mt-2 rounded bg-[#0d1424] px-2 py-1 font-mono text-[10px] text-teal-300">
                  $ {rb.rollback_command}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* RBAC & Audit Trail */}
      {canMutate && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4">
            <div className="mb-3 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Users className="h-4 w-4 text-indigo-400" />
                <h3 className="text-sm font-semibold text-white">JWT &amp; RBAC Access Control</h3>
              </div>
              {!isAdmin && (
                <span className="text-[10px] text-amber-300">Admin role required to edit roles</span>
              )}
            </div>
            <div className="space-y-2">
              {users.map((u) => (
                <div
                  key={u.id}
                  className="flex items-center justify-between rounded-lg border border-slate-800 bg-[#080d1a] px-3 py-2"
                >
                  <div>
                    <div className="text-xs font-semibold text-white">{u.full_name}</div>
                    <div className="font-mono text-[11px] text-slate-400">{u.email}</div>
                  </div>
                  <select
                    disabled={!isAdmin}
                    value={u.role}
                    onChange={(e) => onUpdateRole(u.id, e.target.value as UserRole)}
                    className="rounded border border-slate-700 bg-[#0d1424] px-2.5 py-1 text-xs uppercase text-white disabled:opacity-60"
                  >
                    <option value="admin">admin</option>
                    <option value="sre">sre</option>
                    <option value="viewer">viewer</option>
                  </select>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4">
            <div className="mb-3 flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
              <h3 className="text-sm font-semibold text-white">Security &amp; Operations Audit Log</h3>
            </div>
            <div className="max-h-64 space-y-1.5 overflow-y-auto font-mono text-[11px]">
              {auditLogs.map((log) => (
                <div key={log.id} className="rounded border border-slate-800/80 bg-[#080d1a] px-2.5 py-1.5">
                  <div className="flex items-center justify-between text-slate-300">
                    <span className="text-indigo-300">{log.action}</span>
                    <span className="text-[10px] text-slate-500">
                      {new Date(log.timestamp).toLocaleTimeString()}
                    </span>
                  </div>
                  <div className="text-[10px] text-slate-400">
                    {log.user_email} ({log.role}) → {log.resource} · {log.details}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
