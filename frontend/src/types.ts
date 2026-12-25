export type UserRole = 'admin' | 'sre' | 'viewer'

export interface User {
  id: number
  email: string
  full_name: string
  role: UserRole
  is_active: boolean
  created_at: string
}

export interface MetricPoint {
  id: number
  service: string
  timestamp: string
  cpu_pct: number
  memory_pct: number
  latency_p95_ms: number
  error_rate_pct: number
  request_rps: number
  db_connections_pct: number
  queue_depth: number
}

export interface LogEntry {
  id: number
  service: string
  timestamp: string
  level: 'INFO' | 'WARN' | 'ERROR' | 'CRITICAL'
  message: string
  trace_id: string
  span_id: string
  source: string
  attributes: Record<string, unknown>
}

export interface DeploymentEvent {
  id: number
  service: string
  version: string
  commit_sha: string
  author: string
  environment: string
  status: string
  summary: string
  timestamp: string
}

export interface FeatureContribution {
  feature: string
  value: number
  baseline_mean: number
  z_score: number
  contribution_pct: number
}

export interface AnomalyEvent {
  id: number
  service: string
  timestamp: string
  isolation_score: number
  z_score_max: number
  ewma_deviation: number
  is_anomaly: boolean
  predicted_incident_prob: number
  time_to_breach_min: number | null
  severity: string
  top_features: FeatureContribution[]
  correlated_deployment_id: number | null
}

export interface EvidenceCitation {
  source_type: 'metric' | 'log' | 'deployment' | 'runbook'
  reference_id: string
  summary: string
  relevance_score: number
}

export interface RemediationAction {
  step: number
  title: string
  command_or_action: string
  risk_level: 'low' | 'medium' | 'high'
  expected_impact: string
}

export interface StructuredRCAReport {
  incident_id: number
  service: string
  root_cause: string
  confidence: number
  analysis_mode: 'llm_rag' | 'deterministic_rag'
  executive_summary: string
  contributing_factors: string[]
  correlated_deployments: string[]
  evidence_citations: EvidenceCitation[]
  recommended_fixes: RemediationAction[]
  verification_steps: string[]
  rollback_command: string
  generated_at: string
}

export interface Incident {
  id: number
  title: string
  service: string
  severity: 'critical' | 'high' | 'medium' | 'low'
  status: 'open' | 'investigating' | 'mitigated' | 'resolved'
  summary: string
  predicted: boolean
  anomaly_score: number
  started_at: string
  resolved_at: string | null
  assigned_to: string
  rca_report: StructuredRCAReport | null
}

export interface Runbook {
  id: number
  title: string
  service: string
  category: string
  symptoms: string
  root_cause_pattern: string
  remediation_steps: string[]
  rollback_command: string
  tags: string
  updated_at: string
}

export interface NotificationItem {
  id: number
  incident_id: number | null
  channel: string
  severity: string
  title: string
  message: string
  status: string
  created_at: string
}

export interface ServiceHealth {
  service: string
  cpu_pct: number
  memory_pct: number
  latency_p95_ms: number
  error_rate_pct: number
  db_connections_pct: number
  isolation_score: number
  predicted_incident_prob: number
  time_to_breach_min: number | null
  status: string
}

export interface DashboardSummary {
  kpis: {
    active_incidents: number
    total_incidents: number
    predicted_incidents: number
    mttr_minutes: number
    total_metrics: number
    total_logs: number
    error_logs: number
    deployments_24h: number
    runbooks_indexed: number
    anomalies_flagged: number
  }
  pipeline: Record<string, string>
  service_health: ServiceHealth[]
}

export interface AuditLogItem {
  id: number
  user_email: string
  role: string
  action: string
  resource: string
  details: string
  timestamp: string
}

export interface ServiceEdge {
  id: number
  source_service: string
  target_service: string
  protocol: string
  criticality: 'critical' | 'high' | 'medium'
}

export interface BlastRadiusSummary {
  service: string
  upstream_callers: string[]
  downstream_dependencies: string[]
  impacted_services: string[]
  risk_level: 'low' | 'medium' | 'high' | 'critical'
}

export interface AlertRule {
  id: number
  service: string
  cpu_threshold_pct: number
  memory_threshold_pct: number
  latency_threshold_ms: number
  error_rate_threshold_pct: number
  db_connections_threshold_pct: number
  ml_contamination: number
  webhook_url: string
  enabled: boolean
  updated_at: string
}

export interface MaintenanceWindow {
  id: number
  service: string
  reason: string
  created_by: string
  starts_at: string
  ends_at: string
  is_active: boolean
}

export interface CopilotCitation {
  type: string
  label: string
  detail: string
}

export interface CopilotAskResponse {
  answer: string
  mode: 'llm_copilot' | 'rag_sql_copilot'
  citations: CopilotCitation[]
  suggested_actions: string[]
  generated_at: string
}

export interface PostmortemExport {
  incident_id: number
  filename: string
  markdown: string
  generated_at: string
}

export interface CollectorStatus {
  prometheus_url: string
  loki_url: string
  prometheus_reachable: boolean
  loki_reachable: boolean
  last_sync_at: string | null
  samples_pulled: number
  status_message: string
}

export interface AiStatus {
  provider: string
  configured: boolean
  mode: 'gemini_live' | 'offline_deterministic_fallback'
  model: string
  embedding_model: string
}

export interface AiTestResult {
  ok: boolean
  provider: string
  model: string
  latency_ms: number | null
  detail: string
}

export interface InvestigationStep {
  step: number
  tool_name: string
  thought: string
  observation: string
  status: 'ok' | 'warning' | 'critical'
  duration_ms: number
}

export interface InvestigationRun {
  id: number
  incident_id: number
  mode: string
  final_verdict: string
  confidence: number
  steps: InvestigationStep[]
  total_duration_ms: number
  created_at: string
}

export interface HybridMatch {
  source: 'runbook' | 'incident_memory'
  source_id: number
  title: string
  service: string
  summary: string
  score: number
  semantic_score: number
  lexical_score: number
}

export interface RagStatus {
  runbooks_total: number
  runbooks_embedded: number
  incident_memories_total: number
  incident_memories_embedded: number
  embedding_model: string
  semantic_active: boolean
}

export interface MultimodalAnalysis {
  id: number
  mode: string
  detected_service: string
  error_category: string
  severity: 'critical' | 'high' | 'medium' | 'low'
  root_cause_hypothesis: string
  key_signals: string[]
  recommended_commands: string[]
  confidence: number
  created_at: string
}

export interface CorrelatedCluster {
  cluster_id: string
  root_service: string
  severity: 'critical' | 'high' | 'medium' | 'low'
  incident_ids: number[]
  services_involved: string[]
  alert_count: number
  noise_reduction_pct: number
  summary: string
  analysis_mode: 'gemini_live' | 'deterministic_graph'
}

export interface AlertCorrelationReport {
  total_active_incidents: number
  cluster_count: number
  noise_reduction_pct: number
  clusters: CorrelatedCluster[]
  generated_at: string
}

export interface DraftRunbook {
  incident_id: number
  mode: 'gemini_live' | 'deterministic_draft'
  title: string
  service: string
  category: string
  symptoms: string
  root_cause_pattern: string
  remediation_steps: string[]
  rollback_command: string
  tags: string
}
