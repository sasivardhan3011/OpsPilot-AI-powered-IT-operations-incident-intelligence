from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_roles
from app.db.models import AuditLog, DeploymentEvent, LogEntry, MetricPoint, User
from app.db.session import get_db
from app.schemas import (
    DeploymentIngest,
    DeploymentOut,
    LogIngest,
    LogOut,
    MetricIngest,
    MetricOut,
    ScenarioInjectRequest,
)
from app.services.ml_engine import ml_engine
from app.services.simulator import emit_live_tick, inject_scenario
from app.services.telemetry_adapters import (
    ANOMALY_PROBABILITY_GAUGE,
    INGESTED_LOGS_TOTAL,
    INGESTED_METRICS_TOTAL,
    parse_loki_push_payload,
    parse_otlp_logs_payload,
)
from app.services.telemetry_collector import get_collector_status, sync_external_telemetry

router = APIRouter(prefix="/telemetry", tags=["Telemetry & Data Ingestion"])


@router.get("/services")
def list_services(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.query(MetricPoint.service).distinct().all()
    return sorted([r[0] for r in rows])


@router.get("/metrics", response_model=list[MetricOut])
def get_metrics(
    service: str | None = None,
    limit: int = Query(default=60, ge=1, le=500),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(MetricPoint)
    if service:
        q = q.filter(MetricPoint.service == service)
    rows = q.order_by(MetricPoint.timestamp.desc()).limit(limit).all()
    return list(reversed(rows))


@router.post("/metrics", response_model=MetricOut, status_code=status.HTTP_201_CREATED)
def ingest_metric(
    payload: MetricIngest,
    _: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    pt = MetricPoint(
        service=payload.service,
        timestamp=payload.timestamp or datetime.now(timezone.utc),
        cpu_pct=payload.cpu_pct,
        memory_pct=payload.memory_pct,
        latency_p95_ms=payload.latency_p95_ms,
        error_rate_pct=payload.error_rate_pct,
        request_rps=payload.request_rps,
        db_connections_pct=payload.db_connections_pct,
        queue_depth=payload.queue_depth,
    )
    db.add(pt)
    db.commit()
    db.refresh(pt)
    INGESTED_METRICS_TOTAL.labels(service=pt.service).inc()
    ev = ml_engine.evaluate_latest(db, pt.service, auto_create_incident=True)
    if ev:
        ANOMALY_PROBABILITY_GAUGE.labels(service=pt.service).set(ev.predicted_incident_prob)
    return pt


@router.get("/logs", response_model=list[LogOut])
def get_logs(
    service: str | None = None,
    level: str | None = None,
    search: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(LogEntry)
    if service:
        q = q.filter(LogEntry.service == service)
    if level:
        q = q.filter(LogEntry.level == level.upper())
    if search:
        q = q.filter(LogEntry.message.ilike(f"%{search}%"))
    rows = q.order_by(LogEntry.timestamp.desc()).limit(limit).all()
    return [
        LogOut(
            id=r.id,
            service=r.service,
            timestamp=r.timestamp,
            level=r.level,
            message=r.message,
            trace_id=r.trace_id,
            span_id=r.span_id,
            source=r.source,
            attributes=json.loads(r.attributes_json or "{}"),
        )
        for r in rows
    ]


@router.post("/logs", response_model=LogOut, status_code=status.HTTP_201_CREATED)
def ingest_log(
    payload: LogIngest,
    _: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    row = LogEntry(
        service=payload.service,
        timestamp=payload.timestamp or datetime.now(timezone.utc),
        level=payload.level,
        message=payload.message,
        trace_id=payload.trace_id,
        span_id=payload.span_id,
        source=payload.source,
        attributes_json=json.dumps(payload.attributes),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    INGESTED_LOGS_TOTAL.labels(service=row.service, level=row.level).inc()
    return LogOut(
        id=row.id,
        service=row.service,
        timestamp=row.timestamp,
        level=row.level,
        message=row.message,
        trace_id=row.trace_id,
        span_id=row.span_id,
        source=row.source,
        attributes=payload.attributes,
    )


@router.post("/logs/otlp", status_code=status.HTTP_202_ACCEPTED)
def ingest_otlp_logs(
    payload: dict[str, Any],
    _: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    parsed = parse_otlp_logs_payload(payload)
    for item in parsed:
        db.add(
            LogEntry(
                service=item.service,
                timestamp=item.timestamp or datetime.now(timezone.utc),
                level=item.level,
                message=item.message,
                trace_id=item.trace_id,
                span_id=item.span_id,
                source="otel",
                attributes_json=json.dumps(item.attributes),
            )
        )
        INGESTED_LOGS_TOTAL.labels(service=item.service, level=item.level).inc()
    db.commit()
    return {"ingested": len(parsed), "protocol": "otlp/json"}


@router.post("/logs/loki", status_code=status.HTTP_202_ACCEPTED)
def ingest_loki_logs(
    payload: dict[str, Any],
    _: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    parsed = parse_loki_push_payload(payload)
    for item in parsed:
        db.add(
            LogEntry(
                service=item.service,
                timestamp=item.timestamp or datetime.now(timezone.utc),
                level=item.level,
                message=item.message,
                trace_id=item.trace_id,
                span_id=item.span_id,
                source="loki",
                attributes_json=json.dumps(item.attributes),
            )
        )
        INGESTED_LOGS_TOTAL.labels(service=item.service, level=item.level).inc()
    db.commit()
    return {"ingested": len(parsed), "protocol": "loki/push"}


@router.get("/deployments", response_model=list[DeploymentOut])
def list_deployments(
    service: str | None = None,
    limit: int = Query(default=30, ge=1, le=200),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(DeploymentEvent)
    if service:
        q = q.filter(DeploymentEvent.service == service)
    return q.order_by(DeploymentEvent.timestamp.desc()).limit(limit).all()


@router.post("/deployments", response_model=DeploymentOut, status_code=status.HTTP_201_CREATED)
def ingest_deployment(
    payload: DeploymentIngest,
    _: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    dep = DeploymentEvent(
        service=payload.service,
        version=payload.version,
        commit_sha=payload.commit_sha,
        author=payload.author,
        environment=payload.environment,
        status=payload.status,
        summary=payload.summary,
        timestamp=payload.timestamp or datetime.now(timezone.utc),
    )
    db.add(dep)
    db.commit()
    db.refresh(dep)
    return dep


@router.post("/simulate/inject")
def simulate_failure_scenario(
    payload: ScenarioInjectRequest,
    current_user: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    result = inject_scenario(db, payload.service, payload.scenario, payload.trigger_rca)
    db.add(
        AuditLog(
            user_email=current_user.email,
            role=current_user.role,
            action="simulator.inject",
            resource=payload.service,
            details=f"scenario={payload.scenario}",
        )
    )
    db.commit()
    return result


@router.post("/simulate/tick")
def simulate_live_tick(
    _: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    return {"ticks": emit_live_tick(db)}


@router.get("/collector/status")
def collector_status(_: User = Depends(get_current_user)):
    return get_collector_status()


@router.post("/collector/sync")
def collector_sync(
    _: User = Depends(require_roles("admin", "sre")),
    db: Session = Depends(get_db),
):
    return sync_external_telemetry(db)
