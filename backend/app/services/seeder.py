from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.models import (
    AlertRule,
    DeploymentEvent,
    Incident,
    LogEntry,
    MetricPoint,
    Notification,
    Runbook,
    ServiceEdge,
    User,
)
from app.services.ml_engine import ml_engine
from app.services.rag_rca import generate_and_persist_rca


def _ensure_topology_and_rules(db: Session) -> None:
    if db.query(ServiceEdge).count() == 0:
        db.add_all(
            [
                ServiceEdge(source_service="auth-gateway", target_service="checkout-api", protocol="http", criticality="critical"),
                ServiceEdge(source_service="checkout-api", target_service="postgres-primary", protocol="tcp/pg", criticality="critical"),
                ServiceEdge(source_service="checkout-api", target_service="order-worker", protocol="kafka", criticality="high"),
                ServiceEdge(source_service="checkout-api", target_service="recommendation-ml", protocol="grpc", criticality="medium"),
                ServiceEdge(source_service="order-worker", target_service="postgres-primary", protocol="tcp/pg", criticality="critical"),
            ]
        )
        db.commit()

    if db.query(AlertRule).count() == 0:
        for svc in ["checkout-api", "auth-gateway", "order-worker", "postgres-primary", "recommendation-ml"]:
            db.add(
                AlertRule(
                    service=svc,
                    cpu_threshold_pct=90.0 if svc == "postgres-primary" else 92.0,
                    memory_threshold_pct=90.0 if svc == "postgres-primary" else 92.0,
                    latency_threshold_ms=250.0 if svc == "postgres-primary" else 850.0,
                    error_rate_threshold_pct=2.0 if svc == "auth-gateway" else 4.0,
                    db_connections_threshold_pct=88.0 if svc == "postgres-primary" else 92.0,
                    ml_contamination=0.08,
                    enabled=True,
                )
            )
        db.commit()


def seed_initial_data(db: Session) -> None:
    _ensure_topology_and_rules(db)
    if db.query(User).count() > 0:
        return

    # 1. Seed RBAC Users
    users = [
        User(
            email="admin@opspilot.ai",
            full_name="Maya Chen (Platform Admin)",
            hashed_password=hash_password("Admin123!"),
            role="admin",
        ),
        User(
            email="sre@opspilot.ai",
            full_name="Liam Patel (Lead SRE)",
            hashed_password=hash_password("SrePass123!"),
            role="sre",
        ),
        User(
            email="viewer@opspilot.ai",
            full_name="Alex Rivera (Observer)",
            hashed_password=hash_password("Viewer123!"),
            role="viewer",
        ),
    ]
    db.add_all(users)
    db.commit()

    # 2. Seed RAG Runbooks
    runbooks = [
        Runbook(
            title="JVM / Node Heap Exhaustion & Memory Leak Mitigation",
            service="checkout-api",
            category="memory",
            symptoms="Steady memory_pct ramp > 85%, GC pause spikes > 1500ms, OutOfMemoryError, OOMKill restarts",
            root_cause_pattern="Unbounded in-memory cache or retained object references after deployment causing GC thrashing and OOMKills.",
            remediation_steps_json=json.dumps([
                "Capture heap histogram and inspect top retained objects via kubectl exec",
                "Cordon and drain affected pods while rolling back recent cache configuration change",
                "Enable bounded LRU eviction cap (max_entries=10000, ttl=300s) in service config",
                "Scale horizontal replica count by +2 temporarily to absorb traffic during drain",
            ]),
            rollback_command="kubectl rollout undo deployment/checkout-api -n prod",
            tags="memory,oom,gc,cache,heap",
        ),
        Runbook(
            title="PostgreSQL & HikariCP Connection Pool Exhaustion",
            service="postgres-primary",
            category="database",
            symptoms="db_connections_pct > 90%, HikariPool connection timeout after 3000ms, 503 downstream errors, latency_p95_ms > 800ms",
            root_cause_pattern="Long-running unindexed queries or worker concurrency spike exhausting max PgBouncer / PostgreSQL connection slots.",
            remediation_steps_json=json.dumps([
                "Terminate idle-in-transaction sessions older than 60s via pg_terminate_backend",
                "Inspect pg_stat_activity for lock contention or missing index sequential scans",
                "Throttle worker concurrency or scale PgBouncer transaction pool max_client_conn",
                "Rollback recent ORM/concurrency configuration change if deployed within 2 hours",
            ]),
            rollback_command="kubectl rollout undo deployment/checkout-api -n prod && kubectl scale deploy/order-worker --replicas=4 -n prod",
            tags="postgres,hikari,db_pool,connections,503,latency",
        ),
        Runbook(
            title="Canary Deployment Regression & Auth 5xx Spike",
            service="auth-gateway",
            category="deployment",
            symptoms="Sudden error_rate_pct > 3% immediately following canary rollout, NullPointerException or JWT validation failures",
            root_cause_pattern="Faulty canary artifact introducing schema/token parsing regression on production traffic slice.",
            remediation_steps_json=json.dumps([
                "Shift canary ingress weight back to 0% on Argo Rollouts / NGINX Ingress",
                "Promote stable baseline ReplicaSet and verify 5xx error rate drop in Prometheus",
                "Attach trace IDs from Loki error stream to regression ticket for author",
            ]),
            rollback_command="kubectl argo rollouts abort auth-gateway -n prod && kubectl argo rollouts undo auth-gateway -n prod",
            tags="canary,deploy,jwt,500,auth,rollback",
        ),
        Runbook(
            title="Kafka Consumer Lag & Broker Rebalance Storm",
            service="order-worker",
            category="messaging",
            symptoms="queue_depth > 80, consumer group lag surge, broker heartbeat timeout, dead-letter queue spike",
            root_cause_pattern="Incompatible event schema or slow downstream sink causing consumer poll interval breach and continuous partition rebalances.",
            remediation_steps_json=json.dumps([
                "Increase max.poll.interval.ms and reduce max.poll.records to stabilize consumer group",
                "Pause schema v4 producer or enable backward-compatible deserialization fallback",
                "Scale order-worker replicas up to match partition count",
            ]),
            rollback_command="kubectl rollout undo deployment/order-worker -n prod",
            tags="kafka,lag,queue,rebalance,dlq",
        ),
        Runbook(
            title="Upstream RPC Tail Latency & Threadpool Saturation",
            service="recommendation-ml",
            category="latency",
            symptoms="latency_p95_ms > 600ms, cpu_pct > 85%, context deadline exceeded warnings, TLS handshake spikes",
            root_cause_pattern="Synchronous blocking RPC calls without circuit breaker or timeout budget causing threadpool exhaustion.",
            remediation_steps_json=json.dumps([
                "Enable adaptive circuit breaker and fallback cached recommendations",
                "Verify upstream connection keep-alive reuse and increase timeout budget cautiously",
                "Scale inference pods horizontally on CPU/latency HPA target",
            ]),
            rollback_command="kubectl rollout undo deployment/recommendation-ml -n prod",
            tags="latency,rpc,timeout,cpu,circuit-breaker",
        ),
    ]
    db.add_all(runbooks)
    db.commit()

    # 3. Seed Historical Baseline Metrics (40 points per service) + Recent Anomaly Ramp on checkout-api & auth-gateway
    now = datetime.now(timezone.utc)
    services_baselines = {
        "checkout-api": (41.0, 53.0, 140.0, 0.22, 420.0, 36.0, 5.0),
        "auth-gateway": (34.0, 45.0, 80.0, 0.14, 690.0, 28.0, 3.0),
        "order-worker": (47.0, 57.0, 205.0, 0.30, 195.0, 42.0, 12.0),
        "postgres-primary": (50.0, 64.0, 36.0, 0.07, 940.0, 54.0, 2.0),
        "recommendation-ml": (58.0, 69.0, 185.0, 0.25, 145.0, 23.0, 6.0),
    }

    random.seed(42)
    for svc, (cpu, mem, lat, err, rps, dbc, qd) in services_baselines.items():
        for i in range(38):
            ts = now - timedelta(minutes=45 - i)
            # Inject gradual realistic buildup in last 6 steps for checkout-api (predicted DB pool/memory drift)
            drift = 0.0
            if svc == "checkout-api" and i >= 32:
                step = i - 31
                drift = step
            db.add(
                MetricPoint(
                    service=svc,
                    timestamp=ts,
                    cpu_pct=round(min(97.0, cpu + drift * 3.8 + random.uniform(-3.0, 3.0)), 2),
                    memory_pct=round(min(96.0, mem + drift * 4.5 + random.uniform(-1.5, 1.8)), 2),
                    latency_p95_ms=round(lat + drift * 88.0 + random.uniform(-14.0, 16.0), 1),
                    error_rate_pct=round(max(0.03, err + drift * 0.95 + random.uniform(-0.08, 0.12)), 2),
                    request_rps=round(max(40.0, rps - drift * 18.0 + random.uniform(-18.0, 18.0)), 1),
                    db_connections_pct=round(min(98.0, dbc + drift * 8.2 + random.uniform(-2.0, 2.0)), 2),
                    queue_depth=round(max(1.0, qd + drift * 6.5 + random.uniform(-1.5, 2.0)), 1),
                )
            )
    db.commit()

    # 4. Seed Deployment Events
    deployments = [
        DeploymentEvent(
            service="checkout-api",
            version="v2.19.3",
            commit_sha="a8f31c90b2e1",
            author="d.kim@opspilot.ai",
            environment="production",
            status="succeeded",
            summary="Added promo-code cache warm-up and increased worker concurrency to 48",
            timestamp=now - timedelta(minutes=24),
        ),
        DeploymentEvent(
            service="auth-gateway",
            version="v2.18.0",
            commit_sha="44d90e12fa77",
            author="s.mendes@opspilot.ai",
            environment="production",
            status="succeeded",
            summary="Rotated JWKS public key cache TTL to 15m",
            timestamp=now - timedelta(hours=4),
        ),
        DeploymentEvent(
            service="order-worker",
            version="v1.42.1",
            commit_sha="9c114b88e503",
            author="m.chen@opspilot.ai",
            environment="production",
            status="succeeded",
            summary="Optimized batch fulfillment retry backoff",
            timestamp=now - timedelta(hours=7),
        ),
    ]
    db.add_all(deployments)
    db.commit()

    # 5. Seed OpenTelemetry / Loki Logs
    sample_logs = [
        ("checkout-api", "INFO", "Completed checkout orchestration in 138ms", "otel"),
        ("checkout-api", "WARN", "HikariPool-1 connection wait time 840ms (> 500ms threshold)", "otel"),
        ("checkout-api", "ERROR", "HikariPool-1 - Connection is not available, request timed out after 3000ms", "otel"),
        ("checkout-api", "ERROR", "GC pause exceeded 1420ms; tenured heap utilization at 82.6%", "loki"),
        ("auth-gateway", "INFO", "JWT signature verified for tenant prod-us-east", "otel"),
        ("order-worker", "INFO", "Committed Kafka offset 884120 on orders.paid", "loki"),
        ("postgres-primary", "WARN", "Active connection count reached 84/100 slots", "loki"),
        ("recommendation-ml", "INFO", "Batch inference served 128 embeddings in 164ms", "otel"),
    ]
    for idx, (svc, lvl, msg, src) in enumerate(sample_logs):
        db.add(
            LogEntry(
                service=svc,
                timestamp=now - timedelta(minutes=12 - idx),
                level=lvl,
                message=msg,
                trace_id=uuid4().hex[:16],
                span_id=uuid4().hex[:8],
                source=src,
                attributes_json=json.dumps({"cluster": "eks-prod-us-east-1", "namespace": "prod"}),
            )
        )
    db.commit()

    # 6. Train Isolation Forest & Evaluate all services
    for svc in services_baselines:
        ml_engine.train_for_service(db, svc)
        ml_engine.evaluate_latest(db, svc, auto_create_incident=False)

    # 7. Create a flagship active Incident with full RAG RCA + one resolved historical incident
    active_incident = Incident(
        title="[checkout-api] Predicted Saturation: db_connections_pct & memory drift",
        service="checkout-api",
        severity="critical",
        status="open",
        summary=(
            "Isolation Forest (0.86) + rolling z-score (4.2σ) detected simultaneous DB connection pool "
            "saturation (86% -> trending to 92% breach in ~3.5 min) and elevated GC pause times following deploy v2.19.3."
        ),
        predicted=True,
        anomaly_score=0.89,
        started_at=now - timedelta(minutes=9),
        assigned_to="sre@opspilot.ai",
    )
    resolved_incident = Incident(
        title="[auth-gateway] Intermittent JWKS refresh latency spike",
        service="auth-gateway",
        severity="medium",
        status="resolved",
        summary="Brief p95 latency increase during identity provider key rotation; resolved after JWKS cache TTL update.",
        predicted=False,
        anomaly_score=0.64,
        started_at=now - timedelta(hours=5),
        resolved_at=now - timedelta(hours=4, minutes=20),
        assigned_to="sre@opspilot.ai",
    )
    db.add_all([active_incident, resolved_incident])
    db.commit()
    db.refresh(active_incident)
    db.refresh(resolved_incident)

    generate_and_persist_rca(db, active_incident)
    # Keep active_incident status as "open" on initial boot so SRE sees an immediate actionable alert
    active_incident.status = "investigating"
    db.commit()

    db.add_all(
        [
            Notification(
                incident_id=active_incident.id,
                channel="pagerduty",
                severity="critical",
                title="PREEMPTIVE ALERT: [checkout-api] Predicted Saturation",
                message=active_incident.summary,
                status="sent",
                created_at=now - timedelta(minutes=8),
            ),
            Notification(
                incident_id=resolved_incident.id,
                channel="slack",
                severity="medium",
                title="RESOLVED: [auth-gateway] Intermittent JWKS refresh latency spike",
                message="SLO recovered after v2.18.0 deployment.",
                status="sent",
                created_at=now - timedelta(hours=4, minutes=20),
            ),
        ]
    )
    db.commit()
