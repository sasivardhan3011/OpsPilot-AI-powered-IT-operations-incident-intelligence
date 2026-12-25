import type { BlastRadiusSummary, ServiceEdge, ServiceHealth } from '../types'

interface Props {
  edges: ServiceEdge[]
  serviceHealth: ServiceHealth[]
  selectedService: string
  onSelectService: (svc: string) => void
  blastRadius: BlastRadiusSummary | null
}

const NODE_POSITIONS: Record<string, { x: number; y: number }> = {
  'auth-gateway': { x: 95, y: 120 },
  'checkout-api': { x: 280, y: 120 },
  'recommendation-ml': { x: 475, y: 55 },
  'order-worker': { x: 475, y: 185 },
  'postgres-primary': { x: 640, y: 120 },
}

export function ServiceTopologyCard({
  edges,
  serviceHealth,
  selectedService,
  onSelectService,
  blastRadius,
}: Props) {
  const healthMap = new Map(serviceHealth.map((s) => [s.service, s]))
  const allServices = Array.from(
    new Set([
      ...serviceHealth.map((s) => s.service),
      ...edges.flatMap((e) => [e.source_service, e.target_service]),
    ]),
  )

  const getPos = (svc: string, idx: number) => {
    if (NODE_POSITIONS[svc]) return NODE_POSITIONS[svc]
    return { x: 140 + (idx % 4) * 150, y: 245 }
  }

  const impactedSet = new Set(blastRadius?.impacted_services || [])

  return (
    <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-white">Service Dependency Graph &amp; Blast Radius</h3>
          <p className="text-xs text-slate-400">
            Click any node to inspect upstream callers &amp; downstream blast radius
          </p>
        </div>
        {blastRadius && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="font-mono text-indigo-300">{blastRadius.service}</span>
            <span
              className={`rounded px-2 py-0.5 text-[10px] font-bold uppercase ${
                blastRadius.risk_level === 'critical'
                  ? 'bg-rose-500/20 text-rose-300'
                  : blastRadius.risk_level === 'high'
                    ? 'bg-amber-500/20 text-amber-300'
                    : 'bg-emerald-500/15 text-emerald-300'
              }`}
            >
              Blast Risk: {blastRadius.risk_level}
            </span>
          </div>
        )}
      </div>

      <div className="overflow-x-auto rounded-lg border border-slate-800/80 bg-[#070b15] p-2">
        <svg viewBox="0 0 740 250" className="h-56 w-full min-w-[600px]">
          <defs>
            <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#475569" />
            </marker>
            <marker id="arrow-hot" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#f59e0b" />
            </marker>
          </defs>

          {edges.map((edge) => {
            const p1 = getPos(edge.source_service, allServices.indexOf(edge.source_service))
            const p2 = getPos(edge.target_service, allServices.indexOf(edge.target_service))
            const isHot =
              edge.target_service === selectedService ||
              edge.source_service === selectedService ||
              impactedSet.has(edge.source_service)
            const midX = (p1.x + p2.x) / 2
            const midY = (p1.y + p2.y) / 2 - 8
            return (
              <g key={edge.id}>
                <line
                  x1={p1.x}
                  y1={p1.y}
                  x2={p2.x}
                  y2={p2.y}
                  stroke={isHot ? '#f59e0b' : '#334155'}
                  strokeWidth={isHot ? 2.2 : 1.5}
                  strokeDasharray={edge.protocol === 'kafka' ? '5 4' : undefined}
                  markerEnd={isHot ? 'url(#arrow-hot)' : 'url(#arrow)'}
                />
                <text x={midX} y={midY} textAnchor="middle" fill="#64748b" fontSize="9" fontFamily="monospace">
                  {edge.protocol}
                </text>
              </g>
            )
          })}

          {allServices.map((svc, idx) => {
            const pos = getPos(svc, idx)
            const h = healthMap.get(svc)
            const isSelected = svc === selectedService
            const isImpacted = impactedSet.has(svc)
            const status = h?.status || 'normal'
            const ringColor =
              status === 'critical'
                ? '#f43f5e'
                : status === 'high'
                  ? '#f59e0b'
                  : isImpacted
                    ? '#fb923c'
                    : '#14b8a6'

            return (
              <g
                key={svc}
                onClick={() => onSelectService(svc)}
                className="cursor-pointer"
              >
                <rect
                  x={pos.x - 66}
                  y={pos.y - 22}
                  width={132}
                  height={44}
                  rx={10}
                  fill={isSelected ? '#1a2344' : '#0d1424'}
                  stroke={isSelected ? '#818cf8' : ringColor}
                  strokeWidth={isSelected ? 2.5 : 1.6}
                />
                <circle cx={pos.x - 52} cy={pos.y - 4} r={4} fill={ringColor} />
                <text x={pos.x - 42} y={pos.y} fill="#f8fafc" fontSize="10.5" fontWeight="600" fontFamily="monospace">
                  {svc}
                </text>
                <text x={pos.x - 42} y={pos.y + 13} fill="#94a3b8" fontSize="9">
                  {h ? `risk ${Math.round(h.predicted_incident_prob * 100)}% · ${h.latency_p95_ms.toFixed(0)}ms` : 'external'}
                </text>
              </g>
            )
          })}
        </svg>
      </div>

      {blastRadius && (
        <div className="mt-3 grid grid-cols-1 gap-2 text-xs md:grid-cols-2">
          <div className="rounded-lg border border-slate-800 bg-[#080d1a] px-3 py-2">
            <span className="text-slate-400">Impacted Upstream Callers: </span>
            <span className="font-mono text-amber-300">
              {blastRadius.impacted_services.length > 0 ? blastRadius.impacted_services.join(', ') : 'None'}
            </span>
          </div>
          <div className="rounded-lg border border-slate-800 bg-[#080d1a] px-3 py-2">
            <span className="text-slate-400">Downstream Dependencies: </span>
            <span className="font-mono text-teal-300">
              {blastRadius.downstream_dependencies.length > 0
                ? blastRadius.downstream_dependencies.join(', ')
                : 'Leaf datastore / terminal'}
            </span>
          </div>
        </div>
      )}
    </div>
  )
}
