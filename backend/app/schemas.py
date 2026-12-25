from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


# --- Auth & RBAC ---
class LoginRequest(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class UserCreateRequest(BaseModel):
    email: str
    full_name: str
    password: str = Field(min_length=6)
    role: Literal["admin", "sre", "viewer"] = "viewer"


class UserRoleUpdate(BaseModel):
    role: Literal["admin", "sre", "viewer"]
    is_active: bool | None = None


# --- Telemetry Ingestion ---
class MetricIngest(BaseModel):
    service: str
    timestamp: datetime | None = None
    cpu_pct: float = Field(ge=0, le=100)
    memory_pct: float = Field(ge=0, le=100)
    latency_p95_ms: float = Field(ge=0)
    error_rate_pct: float = Field(ge=0, le=100)
    request_rps: float = Field(ge=0, default=100.0)
    db_connections_pct: float = Field(ge=0, le=100, default=35.0)
    queue_depth: float = Field(ge=0, default=4.0)


class MetricOut(MetricIngest):
    id: int
    timestamp: datetime

    model_config = {"from_attributes": True}


class LogIngest(BaseModel):
    service: str
    timestamp: datetime | None = None
    level: Literal["INFO", "WARN", "ERROR", "CRITICAL"] = "INFO"
    message: str
    trace_id: str = ""
    span_id: str = ""
    source: str = "otel"
    attributes: dict[str, Any] = Field(default_factory=dict)


class LogOut(BaseModel):
    id: int
    service: str
    timestamp: datetime
    level: str
    message: str
    trace_id: str
    span_id: str
    source: str
    attributes: dict[str, Any] = Field(default_factory=dict)


class DeploymentIngest(BaseModel):
    service: str
    version: str
    commit_sha: str
    author: str
    environment: str = "production"
    status: str = "succeeded"
    summary: str = ""
    timestamp: datetime | None = None


class DeploymentOut(DeploymentIngest):
    id: int
    timestamp: datetime

    model_config = {"from_attributes": True}


# --- ML Anomaly Detection & Forecasting ---
class FeatureContribution(BaseModel):
    feature: str
    value: float
    baseline_mean: float
    z_score: float
    contribution_pct: float


class AnomalyEventOut(BaseModel):
    id: int
    service: str
    timestamp: datetime
    isolation_score: float
    z_score_max: float
    ewma_deviation: float
    is_anomaly: bool
    predicted_incident_prob: float
    time_to_breach_min: float | None
    severity: str
    top_features: list[FeatureContribution]
    correlated_deployment_id: int | None


# --- AI Investigation & Structured RCA ---
class EvidenceCitation(BaseModel):
    source_type: Literal["metric", "log", "deployment", "runbook"]
    reference_id: str
    summary: str
    relevance_score: float


class RemediationAction(BaseModel):
    step: int
    title: str
    command_or_action: str
    risk_level: Literal["low", "medium", "high"]
    expected_impact: str


class StructuredRCAReport(BaseModel):
    incident_id: int
    service: str
    root_cause: str
    confidence: float = Field(ge=0.0, le=1.0)
    analysis_mode: Literal["llm_rag", "deterministic_rag"]
    executive_summary: str
    contributing_factors: list[str]
    correlated_deployments: list[str]
    evidence_citations: list[EvidenceCitation]
    recommended_fixes: list[RemediationAction]
    verification_steps: list[str]
    rollback_command: str
    generated_at: datetime


# --- Incidents ---
class IncidentCreate(BaseModel):
    title: str
    service: str
    severity: Literal["critical", "high", "medium", "low"] = "high"
    summary: str
    predicted: bool = False
    anomaly_score: float = 0.0
    assigned_to: str = "sre-oncall"


class IncidentUpdate(BaseModel):
    status: Literal["open", "investigating", "mitigated", "resolved"] | None = None
    severity: Literal["critical", "high", "medium", "low"] | None = None
    assigned_to: str | None = None


class IncidentOut(BaseModel):
    id: int
    title: str
    service: str
    severity: str
    status: str
    summary: str
    predicted: bool
    anomaly_score: float
    started_at: datetime
    resolved_at: datetime | None
    assigned_to: str
    rca_report: StructuredRCAReport | None = None


# --- Runbooks ---
class RunbookCreate(BaseModel):
    title: str
    service: str
    category: str
    symptoms: str
    root_cause_pattern: str
    remediation_steps: list[str]
    rollback_command: str = ""
    tags: str = ""


class RunbookOut(RunbookCreate):
    id: int
    updated_at: datetime


# --- Simulator ---
class ScenarioInjectRequest(BaseModel):
    service: str = "checkout-api"
    scenario: Literal[
        "memory_leak",
        "db_pool_exhaustion",
        "bad_canary_deploy",
        "latency_spike",
        "kafka_lag_surge",
    ]
    trigger_rca: bool = True


# --- Notifications & Reports ---
class NotificationOut(BaseModel):
    id: int
    incident_id: int | None
    channel: str
    severity: str
    title: str
    message: str
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Service Topology & Blast Radius ---
class ServiceEdgeCreate(BaseModel):
    source_service: str
    target_service: str
    protocol: str = "http"
    criticality: Literal["critical", "high", "medium"] = "high"


class ServiceEdgeOut(ServiceEdgeCreate):
    id: int

    model_config = {"from_attributes": True}


class BlastRadiusSummary(BaseModel):
    service: str
    upstream_callers: list[str]
    downstream_dependencies: list[str]
    impacted_services: list[str]
    risk_level: Literal["low", "medium", "high", "critical"]


# --- Alert Rules & Maintenance Windows ---
class AlertRuleUpsert(BaseModel):
    service: str
    cpu_threshold_pct: float = Field(ge=10, le=100, default=92.0)
    memory_threshold_pct: float = Field(ge=10, le=100, default=92.0)
    latency_threshold_ms: float = Field(ge=50, le=10000, default=850.0)
    error_rate_threshold_pct: float = Field(ge=0.1, le=100, default=4.0)
    db_connections_threshold_pct: float = Field(ge=10, le=100, default=92.0)
    ml_contamination: float = Field(ge=0.01, le=0.4, default=0.08)
    webhook_url: str = ""
    enabled: bool = True


class AlertRuleOut(AlertRuleUpsert):
    id: int
    updated_at: datetime

    model_config = {"from_attributes": True}


class MaintenanceWindowCreate(BaseModel):
    service: str = "*"
    reason: str
    duration_minutes: int = Field(ge=5, le=1440, default=60)


class MaintenanceWindowOut(BaseModel):
    id: int
    service: str
    reason: str
    created_by: str
    starts_at: datetime
    ends_at: datetime
    is_active: bool = False


# --- Copilot Chat & Postmortem ---
class CopilotAskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    service: str | None = None


class CopilotCitation(BaseModel):
    type: str
    label: str
    detail: str


class CopilotAskResponse(BaseModel):
    answer: str
    mode: Literal["llm_copilot", "rag_sql_copilot"]
    citations: list[CopilotCitation]
    suggested_actions: list[str]
    generated_at: datetime


class PostmortemExport(BaseModel):
    incident_id: int
    filename: str
    markdown: str
    generated_at: datetime


# --- Advanced Gemini AI Features ---
class InvestigationStep(BaseModel):
    step: int
    tool_name: str
    thought: str
    observation: str
    status: Literal["ok", "warning", "critical"]
    duration_ms: float


class InvestigationRunOut(BaseModel):
    id: int
    incident_id: int
    mode: str
    final_verdict: str
    confidence: float
    steps: list[InvestigationStep]
    total_duration_ms: float
    created_at: datetime


class HybridMatchOut(BaseModel):
    source: Literal["runbook", "incident_memory"]
    source_id: int
    title: str
    service: str
    summary: str
    score: float
    semantic_score: float
    lexical_score: float


class RagStatusOut(BaseModel):
    runbooks_total: int
    runbooks_embedded: int
    incident_memories_total: int
    incident_memories_embedded: int
    embedding_model: str
    semantic_active: bool


class MultimodalAnalyzeResponse(BaseModel):
    id: int
    mode: str
    detected_service: str
    error_category: str
    severity: Literal["critical", "high", "medium", "low"]
    root_cause_hypothesis: str
    key_signals: list[str]
    recommended_commands: list[str]
    confidence: float
    created_at: datetime


class CorrelatedCluster(BaseModel):
    cluster_id: str
    root_service: str
    severity: Literal["critical", "high", "medium", "low"]
    incident_ids: list[int]
    services_involved: list[str]
    alert_count: int
    noise_reduction_pct: float
    summary: str
    analysis_mode: Literal["gemini_live", "deterministic_graph"]


class AlertCorrelationReport(BaseModel):
    total_active_incidents: int
    cluster_count: int
    noise_reduction_pct: float
    clusters: list[CorrelatedCluster]
    generated_at: datetime


class DraftRunbookOut(BaseModel):
    incident_id: int
    mode: Literal["gemini_live", "deterministic_draft"]
    title: str
    service: str
    category: str
    symptoms: str
    root_cause_pattern: str
    remediation_steps: list[str]
    rollback_command: str
    tags: str
