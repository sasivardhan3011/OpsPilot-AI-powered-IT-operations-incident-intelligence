import { useState } from 'react'
import { Bot, Send, Sparkles, Terminal, X } from 'lucide-react'
import type { CopilotAskResponse } from '../types'

interface Message {
  role: 'user' | 'assistant'
  text: string
  response?: CopilotAskResponse
}

interface Props {
  open: boolean
  onClose: () => void
  selectedService: string
  onAsk: (question: string, service?: string) => Promise<CopilotAskResponse>
}

const QUICK_PROMPTS = [
  'Why is checkout-api alerting right now?',
  'What is the blast radius if postgres-primary degrades?',
  'Summarize recent deployments and error logs',
]

export function CopilotDrawer({ open, onClose, selectedService, onAsk }: Props) {
  const [messages, setMessages] = useState<Message[]>([
    {
      role: 'assistant',
      text: 'Ask me about active incidents, anomaly drivers, recent deployments, blast radius, or matching SRE runbooks.',
    },
  ])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)

  if (!open) return null

  const submitQuestion = async (q: string) => {
    const trimmed = q.trim()
    if (!trimmed || loading) return
    setMessages((prev) => [...prev, { role: 'user', text: trimmed }])
    setInput('')
    setLoading(true)
    try {
      const res = await onAsk(trimmed, selectedService)
      setMessages((prev) => [...prev, { role: 'assistant', text: res.answer, response: res }])
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          text: err instanceof Error ? `Copilot error: ${err.message}` : 'Copilot query failed.',
        },
      ])
    } finally {
      setLoading(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-40 flex justify-end bg-black/60 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="flex h-full w-full max-w-lg flex-col border-l border-slate-800 bg-[#090f1e] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3.5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-purple-600 to-indigo-600">
              <Bot className="h-4 w-4 text-white" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-white">Ask OpsPilot Copilot</h3>
              <p className="text-[11px] text-slate-400">
                Context: <span className="font-mono text-indigo-300">{selectedService}</span> · Live metrics, logs &amp; RAG
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close Copilot"
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex flex-wrap gap-1.5 border-b border-slate-800/80 px-4 py-2.5">
          {QUICK_PROMPTS.map((qp) => (
            <button
              type="button"
              key={qp}
              onClick={() => submitQuestion(qp)}
              className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-[#0d1424] px-2.5 py-1 text-[11px] text-slate-300 hover:border-indigo-500 hover:text-white"
            >
              <Sparkles className="h-3 w-3 text-purple-400" />
              {qp}
            </button>
          ))}
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto p-4">
          {messages.map((m, idx) => (
            <div
              key={idx}
              className={`rounded-xl p-3 text-xs leading-relaxed ${
                m.role === 'user'
                  ? 'ml-8 border border-indigo-500/40 bg-indigo-600/20 text-white'
                  : 'mr-4 border border-slate-800 bg-[#0d1424] text-slate-200'
              }`}
            >
              <div className="whitespace-pre-wrap">{m.text}</div>

              {m.response && m.response.citations.length > 0 && (
                <div className="mt-2.5 space-y-1 border-t border-slate-800 pt-2">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                    Evidence ({m.response.mode})
                  </div>
                  {m.response.citations.slice(0, 4).map((c, cIdx) => (
                    <div key={cIdx} className="rounded bg-[#070b15] px-2 py-1 text-[11px]">
                      <span className="font-mono text-indigo-300">[{c.type}] {c.label}: </span>
                      <span className="text-slate-300">{c.detail}</span>
                    </div>
                  ))}
                </div>
              )}

              {m.response && m.response.suggested_actions.length > 0 && (
                <div className="mt-2 space-y-1">
                  {m.response.suggested_actions.map((cmd, aIdx) => (
                    <div
                      key={aIdx}
                      className="flex items-center gap-1.5 rounded bg-teal-950/50 px-2 py-1 font-mono text-[10px] text-teal-300"
                    >
                      <Terminal className="h-3 w-3 shrink-0" />
                      <span className="truncate">{cmd}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
          {loading && (
            <div className="mr-4 rounded-xl border border-slate-800 bg-[#0d1424] p-3 text-xs text-slate-400">
              Querying telemetry, logs, and RAG runbooks...
            </div>
          )}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault()
            submitQuestion(input)
          }}
          className="flex items-center gap-2 border-t border-slate-800 p-3"
        >
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask OpsPilot about any service, error, or deploy..."
            className="flex-1 rounded-lg border border-slate-700 bg-[#070b15] px-3 py-2 text-xs text-white placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
            Ask
          </button>
        </form>
      </div>
    </div>
  )
}
