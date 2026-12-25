from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.db.models import DeploymentEvent, Incident, LogEntry, MetricPoint
from app.services.ml_engine import ml_engine
from app.services.rag_rca import generate_and_persist_rca
from app.services.telemetry_adapters import ANOMALY_PROBABILITY_GAUGE, INGESTED_LOGS_TOTAL, INGESTED_METRICS_TOTAL

SCENARIO_CONFIGS = {
    "memory_leak": {
        "log_level": "ERROR",
        "logs": [
            "GC pause exceeded 1850ms; heap usage at 91.4% (tenured generation)",
            "java.lang.OutOfMemoryError: Java heap space in CacheEntryBuffer.append",
            "Pod memory approaching cgroup limit (1.92Gi / 2.00Gi); OOMKill risk elevated",
        ],
        "deploy_summary": "Enabled unbounded in-memory session cache for checkout promo codes",
        "metrics_curve": lambda step: {
            "cpu_pct": 58.0 + step * 3.5 + random.uniform(-1, 2),
            "memory_pct": 66.0 + step * 5.2 + random.uniform(-0.5, 1.5),
            "latency_p95_ms": 190.0 + step * 95.0,
            "error_rate_pct": 0.4 + max(0, step - 1) * 1.4,
            "request_rps": 410.0 - step * 18.0,
            "db_connections_pct": 44.0 + step * 3.0,
            "queue_depth": 8.0 + step * 4.5,
        },
    },
    "db_pool_exhaustion": {
        "log_level": "CRITICAL",
        "logs": [
            "HikariPool-1 - Connection is not available, request timed out after 3000ms",
            "FATAL: remaining connection slots are reserved for non-replication superuser connections",
            "Upstream HTTP 503 on POST /api/v2/checkout: database pool exhausted (100/100 active)",
        ],
        "deploy_summary": "Increased worker concurrency from 16 to 64 without raising PgBouncer pool_size",
        "metrics_curve": lambda step: {
            "cpu_pct": 49.0 + step * 4.0,
            "memory_pct": 61.0 + step * 2.0,
            "latency_p95_ms": 240.0 + step * 165.0,
            "error_rate_pct": 1.2 + step * 2.6,
            "request_rps": 390.0 - step * 25.0,
            "db_connections_pct": min(99.5, 72.0 + step * 6.0),
            "queue_depth": 18.0 + step * 14.0,
        },
    },
    "bad_canary_deploy": {
        "log_level": "ERROR",
        "logs": [
            "NullPointerException in TokenVerifier.validateClaims (canary build v2.18.4)",
            "HTTP 500 surge detected immediately after canary rollout at 25% traffic weight",
            "Circuit breaker OPEN for downstream identity-provider client",
        ],
        "deploy_summary": "Canary rollout v2.18.4: refactored JWT claim parser with strict null check",
        "metrics_curve": lambda step: {
            "cpu_pct": 52.0 + step * 5.0,
            "memory_pct": 55.0 + step * 1.5,
            "latency_p95_ms": 165.0 + step * 80.0,
            "error_rate_pct": 2.8 + step * 3.2,
            "request_rps": 460.0 - step * 15.0,
            "db_connections_pct": 48.0 + step * 2.0,
            "queue_depth": 10.0 + step * 6.0,
        },
    },
    "latency_spike": {
        "log_level": "WARN",
        "logs": [
            "Upstream TLS handshake latency exceeded 720ms on eu-west-1 egress",
            "Slow query warning: SELECT * FROM orders WHERE customer_id = ? took 1140ms",
            "Request deadline exceeded: context deadline exceeded after 1500ms",
        ],
        "deploy_summary": "Switched recommendation reranker to synchronous remote RPC call",
        "metrics_curve": lambda step: {
            "cpu_pct": 74.0 + step * 4.2,
            "memory_pct": 63.0 + step * 1.2,
            "latency_p95_ms": 340.0 + step * 150.0,
            "error_rate_pct": 0.9 + step * 1.1,
            "request_rps": 350.0 - step * 22.0,
            "db_connections_pct": 62.0 + step * 4.5,
            "queue_depth": 20.0 + step * 10.0,
        },
    },
    "kafka_lag_surge": {
        "log_level": "ERROR",
        "logs": [
            "Consumer group order-fulfillment lag reached 48,200 messages on partition 3",
            "Broker rebalance storm detected: heartbeat timeout after 10000ms",
            "Dead-letter queue write rate spiked to 120 msg/s for OrderPaidEvent",
        ],
        "deploy_summary": "Updated Avro schema v4 without consumer backward-compatibility flag",
        "metrics_curve": lambda step: {
            "cpu_pct": 68.0 + step * 4.8,
            "memory_pct": 70.0 + step * 3.0,
            "latency_p95_ms": 280.0 + step * 110.0,
            "error_rate_pct": 1.5 + step * 1.9,
            "request_rps": 300.0 - step * 20.0,
            "db_connections_pct": 54.0 + step * 2.5,
            "queue_depth": 45.0 + step * 32.0,
        },
    },
}


def inject_scenario(db: Session, service: str, scenario: str, trigger_rca: bool = True) -> dict:
    cfg = SCENARIO_CONFIGS[scenario]
    now = datetime.now(timezone.utc)

    # 1. Record correlated deployment event 8 minutes prior
    deploy = DeploymentEvent(
        service=service,
        version=f"v2.{random.randint(14, 29)}.{random.randint(0, 9)}",
        commit_sha=uuid4().hex[:12],
        author="ci-bot@opspilot.ai",
        environment="production",
        status="canary" if scenario == "bad_canary_deploy" else "succeeded",
        summary=cfg["deploy_summary"],
        timestamp=now - timedelta(minutes=8),
    )
    db.add(deploy)
    db.commit()
    db.refresh(deploy)

    # 2. Inject 5 escalating metric windows
    anomaly = None
    for step in range(5):
        vals = cfg["metrics_curve"](step)
        pt = MetricPoint(
            service=service,
            timestamp=now - timedelta(minutes=(4 - step)),
            cpu_pct=round(min(99.0, vals["cpu_pct"]), 2),
            memory_pct=round(min(99.0, vals["memory_pct"]), 2),
            latency_p95_ms=round(vals["latency_p95_ms"], 1),
            error_rate_pct=round(min(99.0, vals["error_rate_pct"]), 2),
            request_rps=round(max(20.0, vals["request_rps"]), 1),
            db_connections_pct=round(min(99.5, vals["db_connections_pct"]), 2),
            queue_depth=round(vals["queue_depth"], 1),
        )
        db.add(pt)
        INGESTED_METRICS_TOTAL.labels(service=service).inc()
    db.commit()

    # 3. Inject correlated OpenTelemetry / Loki error logs
    trace_base = uuid4().hex[:16]
    for idx, msg in enumerate(cfg["logs"]):
        log = LogEntry(
            service=service,
            timestamp=now - timedelta(seconds=90 - idx * 25),
            level=cfg["log_level"],
            message=msg,
            trace_id=f"{trace_base}{idx:04d}",
            span_id=uuid4().hex[:8],
            source="otel",
            attributes_json=json.dumps({"scenario": scenario, "env": "production"}),
        )
        db.add(log)
        INGESTED_LOGS_TOTAL.labels(service=service, level=cfg["log_level"]).inc()
    db.commit()

    # 4. Run Isolation Forest + statistical detection + forecasting
    anomaly = ml_engine.evaluate_latest(db, service, auto_create_incident=True)
    if anomaly:
        ANOMALY_PROBABILITY_GAUGE.labels(service=service).set(anomaly.predicted_incident_prob)

    # 5. Generate RAG-backed structured RCA on the latest open incident for this service
    incident = (
        db.query(Incident)
        .filter(Incident.service == service, Incident.status.in_(["open", "investigating"]))
        .order_by(Incident.started_at.desc())
        .first()
    )
    rca_report = None
    if trigger_rca and incident:
        rca_report = generate_and_persist_rca(db, incident)

    return {
        "service": service,
        "scenario": scenario,
        "deployment_id": deploy.id,
        "anomaly_id": anomaly.id if anomaly else None,
        "incident_id": incident.id if incident else None,
        "rca_generated": rca_report is not None,
    }


def emit_live_tick(db: Session) -> list[dict]:
    """Emit one normal telemetry tick for all tracked services to simulate live streaming."""
    services_baselines = {
        "checkout-api": (42.0, 54.0, 145.0, 0.25, 420.0, 38.0, 5.0),
        "auth-gateway": (35.0, 46.0, 82.0, 0.15, 680.0, 29.0, 3.0),
        "order-worker": (48.0, 58.0, 210.0, 0.35, 190.0, 44.0, 14.0),
        "postgres-primary": (52.0, 66.0, 38.0, 0.08, 950.0, 55.0, 2.0),
        "recommendation-ml": (61.0, 71.0, 195.0, 0.30, 140.0, 24.0, 6.0),
    }
    now = datetime.now(timezone.utc)
    results = []
    for svc, (cpu, mem, lat, err, rps, dbc, qd) in services_baselines.items():
        pt = MetricPoint(
            service=svc,
            timestamp=now,
            cpu_pct=round(max(5.0, cpu + random.uniform(-4.5, 4.5)), 2),
            memory_pct=round(max(10.0, mem + random.uniform(-2.0, 2.5)), 2),
            latency_p95_ms=round(max(12.0, lat + random.uniform(-18.0, 22.0)), 1),
            error_rate_pct=round(max(0.02, err + random.uniform(-0.1, 0.18)), 2),
            request_rps=round(max(20.0, rps + random.uniform(-25.0, 25.0)), 1),
            db_connections_pct=round(max(10.0, dbc + random.uniform(-3.0, 3.0)), 2),
            queue_depth=round(max(0.0, qd + random.uniform(-2.0, 3.0)), 1),
        )
        db.add(pt)
        INGESTED_METRICS_TOTAL.labels(service=svc).inc()
        db.commit()
        ev = ml_engine.evaluate_latest(db, svc, auto_create_incident=False)
        if ev:
            ANOMALY_PROBABILITY_GAUGE.labels(service=svc).set(ev.predicted_incident_prob)
            results.append(
                {
                    "service": svc,
                    "isolation_score": ev.isolation_score,
                    "predicted_prob": ev.predicted_incident_prob,
                }
            )
    return results
