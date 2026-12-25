from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_roles
from app.db.models import (
    AlertRule,
    AnomalyEvent,
    AuditLog,
    DeploymentEvent,
    Incident,
    LogEntry,
    MaintenanceWindow,
    MetricPoint,
    Notification,
    Runbook,
    ServiceEdge,
    User,
)
from app.db.session import get_db
from app.schemas import (
    AlertCorrelationReport,
    AlertRuleOut,
    AlertRuleUpsert,
    AnomalyEventOut,
    BlastRadiusSummary,
    CopilotAskRequest,
    CopilotAskResponse,
    DraftRunbookOut,
    FeatureContribution,
    HybridMatchOut,
    IncidentCreate,
    IncidentOut,
    IncidentUpdate,
    InvestigationRunOut,
    MaintenanceWindowCreate,
    MaintenanceWindowOut,
    MultimodalAnalyzeResponse,
    NotificationOut,
    PostmortemExport,
    RagStatusOut,
    RunbookCreate,
    RunbookOut,
    ServiceEdgeCreate,
    ServiceEdgeOut,
    StructuredRCAReport,
)
from app.services.alert_correlation import correlate_active_incidents
from app.services.copilot import answer_sre_question
from app.services.gemini_client import get_ai_status, test_gemini_connection
from app.services.investigator_agent import get_latest_investigation, run_investigator_agent
from app.services.ml_engine import ml_engine
from app.services.multimodal_analyzer import analyze_multimodal_artifact, list_recent_multimodal_analyses
from app.services.notifications import build_incident_postmortem
from app.services.rag_rca import generate_and_persist_rca
from app.services.runbook_drafter import draft_runbook_from_incident
from app.services.telemetry_adapters import ACTIVE_INCIDENTS_GAUGE
from app.services.topology import compute_blast_radius
from app.services.vector_rag import (
    get_rag_status,
    hybrid_search_knowledge,
    index_runbook_embedding,
    record_incident_memory,
    reindex_all_knowledge,
)

router = APIRouter(tags=["ML Anomaly, RCA, Incidents & Reports"])


def _serialize_incident(inc: Incident) -> IncidentOut:
    rca = None
    if inc.rca_report_json and inc.rca_report_json != "{}":
        try:
            rca = StructuredRCAReport.model_validate_json(inc.rca_report_json)
        except Exception:
            rca = None
    return IncidentOut(
        id=inc.id,
        title=inc.title,
        service=inc.service,
        severity=inc.severity,
        status=inc.status,
        summary=inc.summary,
        predicted=inc.predicted,
        anomaly_score=inc.anomaly_score,
        started_at=inc.started_at,
        resolved_at=inc.resolved_at,
        assigned_to=inc.assigned_to,
        rca_report=rca,
    )


# --- ML Anomaly & Prediction ---
@router.get("/anomalies", response_model=list[AnomalyEventOut])
def list_anomalies(
    service: str | None = None,
    only_anomalies: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(AnomalyEvent)
    if service:
        q = q.filter(AnomalyEvent.service == service)
    if only_anomalies:
        q = q.filter(AnomalyEvent.is_anomaly.is_(True))
    rows = q.order_by(AnomalyEvent.timestamp.desc(), AnomalyEvent.id.desc()).limit(limit).all()
    return [
        AnomalyEventOut(
            id=r.id,
            service=r.service,
            timestamp=r.timestamp,
            isolation_score=r.isolation_score,
            z_score_max=r.z_score_max,
            ewma_deviation=r.ewma_deviation,
            is_anomaly=r.is_anomaly,
            predicted_incident_prob=r.predicted_incident_prob,
            time_to_breach_min=r.time_to_breach_min,
            severity=r.severity,
            top_features=[FeatureContribution(**f) for f in json.loads(r.top_features_json or "[]")],
            correlated_deployment_id=r.correlated_deployment_id,
        )
        for r in rows
    ]


@router.post("/anomalies/train/{service}")
def retrain_service_model(
    service: str,
    current_user: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    train_res = ml_engine.train_for_service(db, service)
    latest_eval = ml_engine.evaluate_latest(db, service, auto_create_incident=False)
    db.add(
        AuditLog(
            user_email=current_user.email,
            role=current_user.role,
            action="ml.retrain",
            resource=service,
            details=json.dumps(train_res),
        )
    )
    db.commit()
    return {
        "training": train_res,
        "latest_evaluation": {
            "isolation_score": latest_eval.isolation_score if latest_eval else None,
            "predicted_incident_prob": latest_eval.predicted_incident_prob if latest_eval else None,
        },
    }


# --- Incidents & AI RCA ---
@router.get("/incidents", response_model=list[IncidentOut])
def list_incidents(
    status_filter: str | None = Query(default=None, alias="status"),
    service: str | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Incident)
    if status_filter:
        q = q.filter(Incident.status == status_filter)
    if service:
        q = q.filter(Incident.service == service)
    rows = q.order_by(Incident.started_at.desc(), Incident.id.desc()).all()
    return [_serialize_incident(r) for r in rows]


@router.post("/incidents", response_model=IncidentOut, status_code=status.HTTP_201_CREATED)
def create_incident(
    payload: IncidentCreate,
    current_user: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    inc = Incident(
        title=payload.title,
        service=payload.service,
        severity=payload.severity,
        status="open",
        summary=payload.summary,
        predicted=payload.predicted,
        anomaly_score=payload.anomaly_score,
        assigned_to=payload.assigned_to,
    )
    db.add(inc)
    db.commit()
    db.refresh(inc)
    db.add(
        Notification(
            incident_id=inc.id,
            channel="slack",
            severity=inc.severity,
            title=f"INCIDENT CREATED: {inc.title}",
            message=inc.summary,
            status="sent",
        )
    )
    db.add(
        AuditLog(
            user_email=current_user.email,
            role=current_user.role,
            action="incident.created",
            resource=f"incident:{inc.id}",
            details=inc.title,
        )
    )
    db.commit()
    return _serialize_incident(inc)


@router.get("/incidents/{incident_id}", response_model=IncidentOut)
def get_incident(
    incident_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inc = db.query(Incident).filter(Incident.id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    return _serialize_incident(inc)


@router.patch("/incidents/{incident_id}", response_model=IncidentOut)
def update_incident(
    incident_id: int,
    payload: IncidentUpdate,
    current_user: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    inc = db.query(Incident).filter(Incident.id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    if payload.status:
        inc.status = payload.status
        if payload.status == "resolved" and inc.resolved_at is None:
            inc.resolved_at = datetime.now(timezone.utc)
            db.add(
                Notification(
                    incident_id=inc.id,
                    channel="slack",
                    severity="low",
                    title=f"RESOLVED: {inc.title}",
                    message=f"Marked resolved by {current_user.email}",
                    status="sent",
                )
            )
    if payload.severity:
        inc.severity = payload.severity
    if payload.assigned_to:
        inc.assigned_to = payload.assigned_to

    db.add(
        AuditLog(
            user_email=current_user.email,
            role=current_user.role,
            action="incident.updated",
            resource=f"incident:{inc.id}",
            details=f"status={inc.status}, severity={inc.severity}",
        )
    )
    db.commit()
    db.refresh(inc)
    if inc.status == "resolved":
        record_incident_memory(db, inc)
    return _serialize_incident(inc)


@router.post("/incidents/{incident_id}/rca", response_model=StructuredRCAReport)
def run_incident_rca(
    incident_id: int,
    current_user: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    inc = db.query(Incident).filter(Incident.id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    report = generate_and_persist_rca(db, inc)
    db.add(
        AuditLog(
            user_email=current_user.email,
            role=current_user.role,
            action="rca.generated",
            resource=f"incident:{inc.id}",
            details=f"mode={report.analysis_mode}, confidence={report.confidence}",
        )
    )
    db.commit()
    return report


# --- Runbooks (RAG Knowledge Base) ---
@router.get("/runbooks", response_model=list[RunbookOut])
def list_runbooks(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.query(Runbook).order_by(Runbook.id.asc()).all()
    return [
        RunbookOut(
            id=r.id,
            title=r.title,
            service=r.service,
            category=r.category,
            symptoms=r.symptoms,
            root_cause_pattern=r.root_cause_pattern,
            remediation_steps=json.loads(r.remediation_steps_json or "[]"),
            rollback_command=r.rollback_command,
            tags=r.tags,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


@router.post("/runbooks", response_model=RunbookOut, status_code=status.HTTP_201_CREATED)
def create_runbook(
    payload: RunbookCreate,
    current_user: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    rb = Runbook(
        title=payload.title,
        service=payload.service,
        category=payload.category,
        symptoms=payload.symptoms,
        root_cause_pattern=payload.root_cause_pattern,
        remediation_steps_json=json.dumps(payload.remediation_steps),
        rollback_command=payload.rollback_command,
        tags=payload.tags,
    )
    db.add(rb)
    db.add(
        AuditLog(
            user_email=current_user.email,
            role=current_user.role,
            action="runbook.created",
            resource=payload.service,
            details=payload.title,
        )
    )
    db.commit()
    db.refresh(rb)
    index_runbook_embedding(db, rb)
    return RunbookOut(
        id=rb.id,
        title=rb.title,
        service=rb.service,
        category=rb.category,
        symptoms=rb.symptoms,
        root_cause_pattern=rb.root_cause_pattern,
        remediation_steps=payload.remediation_steps,
        rollback_command=rb.rollback_command,
        tags=rb.tags,
        updated_at=rb.updated_at,
    )


# --- Notifications, Reports & Audit ---
@router.get("/notifications", response_model=list[NotificationOut])
def list_notifications(
    limit: int = Query(default=40, ge=1, le=200),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(Notification).order_by(Notification.created_at.desc()).limit(limit).all()


@router.get("/audit")
def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    _: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    return db.query(AuditLog).order_by(AuditLog.timestamp.desc()).limit(limit).all()


@router.get("/reports/summary")
def dashboard_summary(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    total_incidents = db.query(Incident).count()
    active_incidents = db.query(Incident).filter(Incident.status.in_(["open", "investigating"])).count()
    predicted_incidents = db.query(Incident).filter(Incident.predicted.is_(True)).count()
    resolved_incidents = db.query(Incident).filter(Incident.status == "resolved").all()

    ACTIVE_INCIDENTS_GAUGE.set(active_incidents)

    mttr_minutes = 0.0
    if resolved_incidents:
        durations = [
            (inc.resolved_at - inc.started_at).total_seconds() / 60.0
            for inc in resolved_incidents
            if inc.resolved_at and inc.started_at
        ]
        if durations:
            mttr_minutes = round(sum(durations) / len(durations), 1)

    services = [r[0] for r in db.query(MetricPoint.service).distinct().all()]
    service_health = []
    for svc in sorted(services):
        latest_m = (
            db.query(MetricPoint)
            .filter(MetricPoint.service == svc)
            .order_by(MetricPoint.timestamp.desc())
            .first()
        )
        latest_a = (
            db.query(AnomalyEvent)
            .filter(AnomalyEvent.service == svc)
            .order_by(AnomalyEvent.timestamp.desc(), AnomalyEvent.id.desc())
            .first()
        )
        service_health.append(
            {
                "service": svc,
                "cpu_pct": latest_m.cpu_pct if latest_m else 0.0,
                "memory_pct": latest_m.memory_pct if latest_m else 0.0,
                "latency_p95_ms": latest_m.latency_p95_ms if latest_m else 0.0,
                "error_rate_pct": latest_m.error_rate_pct if latest_m else 0.0,
                "db_connections_pct": latest_m.db_connections_pct if latest_m else 0.0,
                "isolation_score": latest_a.isolation_score if latest_a else 0.0,
                "predicted_incident_prob": latest_a.predicted_incident_prob if latest_a else 0.0,
                "time_to_breach_min": latest_a.time_to_breach_min if latest_a else None,
                "status": latest_a.severity if latest_a else "normal",
            }
        )

    return {
        "kpis": {
            "active_incidents": active_incidents,
            "total_incidents": total_incidents,
            "predicted_incidents": predicted_incidents,
            "mttr_minutes": mttr_minutes,
            "total_metrics": db.query(MetricPoint).count(),
            "total_logs": db.query(LogEntry).count(),
            "error_logs": db.query(LogEntry).filter(LogEntry.level.in_(["ERROR", "CRITICAL"])).count(),
            "deployments_24h": db.query(DeploymentEvent).count(),
            "runbooks_indexed": db.query(Runbook).count(),
            "anomalies_flagged": db.query(AnomalyEvent).filter(AnomalyEvent.is_anomaly.is_(True)).count(),
        },
        "pipeline": {
            "ingestion": "active (Prometheus + OTel + Loki + Deployments)",
            "processing": "active (Rolling Z-Score + EWMA + Slope)",
            "ml_engine": "active (Scikit-learn IsolationForest)",
            "ai_rca": "active (RAG TF-IDF + Structured Output)",
            "notifications": "active (PagerDuty + Slack + Dashboard)",
        },
        "service_health": service_health,
    }


# --- Postmortem Export ---
@router.get("/incidents/{incident_id}/postmortem", response_model=PostmortemExport)
def export_postmortem(
    incident_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inc = db.query(Incident).filter(Incident.id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    return build_incident_postmortem(db, inc)


# --- Service Topology & Blast Radius ---
@router.get("/topology", response_model=list[ServiceEdgeOut])
def list_topology(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(ServiceEdge).order_by(ServiceEdge.id.asc()).all()


@router.post("/topology", response_model=ServiceEdgeOut, status_code=status.HTTP_201_CREATED)
def add_topology_edge(
    payload: ServiceEdgeCreate,
    current_user: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    edge = ServiceEdge(
        source_service=payload.source_service,
        target_service=payload.target_service,
        protocol=payload.protocol,
        criticality=payload.criticality,
    )
    db.add(edge)
    db.add(
        AuditLog(
            user_email=current_user.email,
            role=current_user.role,
            action="topology.edge_added",
            resource=f"{payload.source_service}->{payload.target_service}",
            details=f"protocol={payload.protocol}, criticality={payload.criticality}",
        )
    )
    db.commit()
    db.refresh(edge)
    return edge


@router.delete("/topology/{edge_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_topology_edge(
    edge_id: int,
    _: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    edge = db.query(ServiceEdge).filter(ServiceEdge.id == edge_id).first()
    if not edge:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Edge not found")
    db.delete(edge)
    db.commit()


@router.get("/topology/blast-radius/{service}", response_model=BlastRadiusSummary)
def get_blast_radius(
    service: str,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return compute_blast_radius(db, service)


# --- Configurable SLO Alert Rules & Maintenance Windows ---
@router.get("/rules", response_model=list[AlertRuleOut])
def list_alert_rules(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(AlertRule).order_by(AlertRule.service.asc()).all()


@router.put("/rules", response_model=AlertRuleOut)
def upsert_alert_rule(
    payload: AlertRuleUpsert,
    current_user: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    rule = db.query(AlertRule).filter(AlertRule.service == payload.service).first()
    if not rule:
        rule = AlertRule(service=payload.service)
        db.add(rule)
    rule.cpu_threshold_pct = payload.cpu_threshold_pct
    rule.memory_threshold_pct = payload.memory_threshold_pct
    rule.latency_threshold_ms = payload.latency_threshold_ms
    rule.error_rate_threshold_pct = payload.error_rate_threshold_pct
    rule.db_connections_threshold_pct = payload.db_connections_threshold_pct
    rule.ml_contamination = payload.ml_contamination
    rule.webhook_url = payload.webhook_url
    rule.enabled = payload.enabled
    rule.updated_at = datetime.now(timezone.utc)
    db.add(
        AuditLog(
            user_email=current_user.email,
            role=current_user.role,
            action="rule.updated",
            resource=payload.service,
            details=f"latency={payload.latency_threshold_ms}ms, contamination={payload.ml_contamination}",
        )
    )
    db.commit()
    db.refresh(rule)
    # Re-train ML model with updated contamination sensitivity
    ml_engine.train_for_service(db, payload.service, contamination=payload.ml_contamination)
    return rule


@router.get("/maintenance-windows", response_model=list[MaintenanceWindowOut])
def list_maintenance_windows(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    rows = db.query(MaintenanceWindow).order_by(MaintenanceWindow.ends_at.desc()).all()
    out = []
    for w in rows:
        starts = w.starts_at if w.starts_at.tzinfo else w.starts_at.replace(tzinfo=timezone.utc)
        ends = w.ends_at if w.ends_at.tzinfo else w.ends_at.replace(tzinfo=timezone.utc)
        out.append(
            MaintenanceWindowOut(
                id=w.id,
                service=w.service,
                reason=w.reason,
                created_by=w.created_by,
                starts_at=starts,
                ends_at=ends,
                is_active=(starts <= now <= ends),
            )
        )
    return out


@router.post("/maintenance-windows", response_model=MaintenanceWindowOut, status_code=status.HTTP_201_CREATED)
def create_maintenance_window(
    payload: MaintenanceWindowCreate,
    current_user: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    ends = now + timedelta(minutes=payload.duration_minutes)
    w = MaintenanceWindow(
        service=payload.service,
        reason=payload.reason,
        created_by=current_user.email,
        starts_at=now,
        ends_at=ends,
    )
    db.add(w)
    db.add(
        AuditLog(
            user_email=current_user.email,
            role=current_user.role,
            action="maintenance.created",
            resource=payload.service,
            details=f"{payload.duration_minutes}m: {payload.reason}",
        )
    )
    db.commit()
    db.refresh(w)
    return MaintenanceWindowOut(
        id=w.id,
        service=w.service,
        reason=w.reason,
        created_by=w.created_by,
        starts_at=now,
        ends_at=ends,
        is_active=True,
    )


@router.delete("/maintenance-windows/{window_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_maintenance_window(
    window_id: int,
    _: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    w = db.query(MaintenanceWindow).filter(MaintenanceWindow.id == window_id).first()
    if not w:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Maintenance window not found")
    db.delete(w)
    db.commit()


# --- Ask OpsPilot Copilot ---
@router.post("/copilot/ask", response_model=CopilotAskResponse)
def copilot_ask(
    payload: CopilotAskRequest,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return answer_sre_question(db, payload.question, payload.service)


# --- Gemini AI Provider Status & Health Check ---
@router.get("/ai/status")
def ai_status(_: User = Depends(get_current_user)):
    return get_ai_status()


@router.post("/ai/test")
def ai_test_connection(_: User = Depends(require_roles("admin", "sre"))):
    return test_gemini_connection()


# --- Multi-Step Autonomous AI Incident Investigator Agent ---
@router.post("/incidents/{incident_id}/investigate", response_model=InvestigationRunOut)
def investigate_incident(
    incident_id: int,
    current_user: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    inc = db.query(Incident).filter(Incident.id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    run = run_investigator_agent(db, inc)
    db.add(
        AuditLog(
            user_email=current_user.email,
            role=current_user.role,
            action="agent.investigate",
            resource=f"incident:{inc.id}",
            details=f"mode={run.mode}, confidence={run.confidence}, steps={len(run.steps)}",
        )
    )
    db.commit()
    return run


@router.get("/incidents/{incident_id}/investigation", response_model=InvestigationRunOut | None)
def get_incident_investigation(
    incident_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_latest_investigation(db, incident_id)


# --- AI Auto-Runbook Generator ---
@router.post("/incidents/{incident_id}/draft-runbook", response_model=DraftRunbookOut)
def draft_runbook(
    incident_id: int,
    _: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    inc = db.query(Incident).filter(Incident.id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    return draft_runbook_from_incident(db, inc)


# --- Hybrid Semantic Vector RAG & Incident Memory ---
@router.get("/rag/status", response_model=RagStatusOut)
def rag_status(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return get_rag_status(db)


@router.post("/rag/reindex")
def rag_reindex(
    current_user: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    res = reindex_all_knowledge(db)
    db.add(
        AuditLog(
            user_email=current_user.email,
            role=current_user.role,
            action="rag.reindex",
            resource="knowledge_base",
            details=f"rb_emb={res['runbooks_embedded']}, mem_emb={res['incident_memories_embedded']}",
        )
    )
    db.commit()
    return res


@router.get("/rag/search", response_model=list[HybridMatchOut])
def rag_search(
    q: str = Query(min_length=2),
    service: str | None = None,
    limit: int = Query(default=5, ge=1, le=20),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return hybrid_search_knowledge(db, q, service=service, top_k=limit)


# --- Smart Alert Correlation & Cascading Incident Deduplication ---
@router.get("/alerts/correlations", response_model=AlertCorrelationReport)
def get_alert_correlations(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return correlate_active_incidents(db)


# --- Multimodal Screenshot & Raw Stack Trace Analyzer ---
@router.post("/ai/analyze-multimodal", response_model=MultimodalAnalyzeResponse)
async def analyze_multimodal(
    raw_text: str = Form(default=""),
    image: UploadFile | None = File(default=None),
    current_user: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    image_bytes: bytes | None = None
    image_mime: str | None = None
    filename = ""
    if image is not None and image.filename:
        filename = image.filename
        image_mime = image.content_type or "image/png"
        image_bytes = await image.read()
        if len(image_bytes) > 8 * 1024 * 1024:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Image exceeds 8 MB limit",
            )
    if not raw_text.strip() and not image_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide a screenshot image or error log text to analyze",
        )
    result = analyze_multimodal_artifact(
        db,
        raw_text=raw_text,
        image_bytes=image_bytes,
        image_mime_type=image_mime,
        filename=filename,
        created_by=current_user.email,
    )
    db.add(
        AuditLog(
            user_email=current_user.email,
            role=current_user.role,
            action="ai.multimodal_analyze",
            resource=result.detected_service,
            details=f"mode={result.mode}, category={result.error_category}",
        )
    )
    db.commit()
    return result


@router.get("/ai/analyses", response_model=list[MultimodalAnalyzeResponse])
def list_multimodal_history(
    limit: int = Query(default=10, ge=1, le=50),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list_recent_multimodal_analyses(db, limit=limit)
