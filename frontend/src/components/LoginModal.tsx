import { useState } from 'react'
import { Lock, Shield } from 'lucide-react'

interface Props {
  onLogin: (email: string, password: string) => Promise<void>
}

const DEMO_ACCOUNTS = [
  { label: 'Admin', email: 'admin@opspilot.ai', pass: 'Admin123!' },
  { label: 'Lead SRE', email: 'sre@opspilot.ai', pass: 'SrePass123!' },
  { label: 'Viewer', email: 'viewer@opspilot.ai', pass: 'Viewer123!' },
]

export function LoginModal({ onLogin }: Props) {
  const [email, setEmail] = useState('sre@opspilot.ai')
  const [password, setPassword] = useState('SrePass123!')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      await onLogin(email, password)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#060913] px-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-[#0d1424] p-7 shadow-2xl">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-purple-600 shadow-lg">
            <Shield className="h-5 w-5 text-white" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-white">OpsPilot</h1>
            <p className="text-xs text-slate-400">AI-Powered IT Operations &amp; Incident Intelligence</p>
          </div>
        </div>

        <form onSubmit={submit} className="mt-6 space-y-4">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">Work Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-[#070b15] px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">Password</label>
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-[#070b15] px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-indigo-600 to-purple-600 py-2.5 text-sm font-semibold text-white transition hover:brightness-110 disabled:opacity-50"
          >
            <Lock className="h-4 w-4" />
            {loading ? 'Signing in...' : 'Sign In with JWT + RBAC'}
          </button>
        </form>

        <div className="mt-6 border-t border-slate-800 pt-4">
          <div className="mb-2 text-[11px] font-medium uppercase tracking-wider text-slate-400">
            Quick-Fill RBAC Demo Accounts
          </div>
          <div className="grid grid-cols-3 gap-2">
            {DEMO_ACCOUNTS.map((acc) => (
              <button
                key={acc.email}
                type="button"
                onClick={() => {
                  setEmail(acc.email)
                  setPassword(acc.pass)
                }}
                className="rounded-lg border border-slate-700/80 bg-[#080d1a] px-2 py-1.5 text-xs font-medium text-slate-200 transition hover:border-indigo-500/60"
              >
                {acc.label}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
