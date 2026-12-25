from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import AnomalyEvent, DeploymentEvent, Incident, InvestigationRun, LogEntry, MetricPoint
from app.schemas import InvestigationRunOut, InvestigationStep
from app.services.gemini_client import generate_structured_json, is_gemini_configured
from app.services.topology import compute_blast_radius
from app.services.vector_rag import hybrid_search_knowledge

_VERDICT_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "final_verdict": {"type": "STRING"},
        "confidence": {"type": "NUMBER"},
    },
    "required": ["final_verdict", "confidence"],
}


def run_investigator_agent(db: Session, incident: Incident) -> InvestigationRunOut:
    """Execute a multi-step autonomous investigation across metrics, logs, deploys, topology, and hybrid RAG."""
    t_total = time.perf_counter()
    steps: list[InvestigationStep] = []
    observations_for_llm: list[dict[str, str]] = []
    window_start = incident.started_at - timedelta(minutes=60)

    # Step 1: Metrics & ML Baseline
    t0 = time.perf_counter()
    latest_m = (
        db.query(MetricPoint)
        .filter(MetricPoint.service == incident.service)
        .order_by(MetricPoint.timestamp.desc())
        .first()
    )
    latest_a = (
        db.query(AnomalyEvent)
        .filter(AnomalyEvent.service == incident.service)
        .order_by(AnomalyEvent.timestamp.desc(), AnomalyEvent.id.desc())
        .first()
    )
    if latest_m:
        m_status = "critical" if (latest_m.error_rate_pct >= 4 or latest_m.db_connections_pct >= 88 or latest_m.memory_pct >= 88) else (
            "warning" if latest_m.latency_p95_ms >= 350 else "ok"
        )
        m_obs = (
            f"cpu={latest_m.cpu_pct:.1f}%, mem={latest_m.memory_pct:.1f}%, "
            f"p95={latest_m.latency_p95_ms:.0f}ms, err={latest_m.error_rate_pct:.2f}%, "
            f"db_pool={latest_m.db_connections_pct:.1f}%, "
            f"ml_risk={int((latest_a.predicted_incident_prob if latest_a else 0) * 100)}%"
        )
        if latest_a and latest_a.time_to_breach_min is not None:
            m_obs += f", breach_eta={latest_a.time_to_breach_min:.1f}m"
    else:
        m_status = "warning"
        m_obs = f"No metric points found for {incident.service}."
    steps.append(
        InvestigationStep(
            step=1,
            tool_name="inspect_metrics_baseline",
            thought=f"Check current saturation metrics, Z-score drift, and ML anomaly probability for {incident.service}.",
            observation=m_obs,
            status=m_status,
            duration_ms=round((time.perf_counter() - t0) * 1000, 1),
        )
    )
    observations_for_llm.append({"tool": "inspect_metrics_baseline", "observation": m_obs})

    # Step 2: Error Log Scan
    t0 = time.perf_counter()
    error_logs = (
        db.query(LogEntry)
        .filter(
            LogEntry.service == incident.service,
            LogEntry.timestamp >= window_start,
            LogEntry.level.in_(["ERROR", "CRITICAL", "WARN"]),
        )
        .order_by(LogEntry.timestamp.desc())
        .limit(8)
        .all()
    )
    if error_logs:
        crit_count = sum(1 for l in error_logs if l.level in ("ERROR", "CRITICAL"))
        l_status = "critical" if crit_count >= 2 else "warning"
        l_obs = (
            f"Found {len(error_logs)} WARN/ERROR/CRITICAL logs ({crit_count} severe). "
            f"Top signal: [{error_logs[0].level}] {error_logs[0].message[:140]}"
        )
    else:
        l_status = "ok"
        l_obs = "No WARN/ERROR/CRITICAL logs observed in the last 60 minutes."
    steps.append(
        InvestigationStep(
            step=2,
            tool_name="scan_error_logs",
            thought="Correlate recent Loki/OpenTelemetry error logs and trace IDs around incident start.",
            observation=l_obs,
            status=l_status,
            duration_ms=round((time.perf_counter() - t0) * 1000, 1),
        )
    )
    observations_for_llm.append({"tool": "scan_error_logs", "observation": l_obs})

    # Step 3: Deployment Change Audit
    t0 = time.perf_counter()
    deps = (
        db.query(DeploymentEvent)
        .filter(
            DeploymentEvent.service == incident.service,
            DeploymentEvent.timestamp >= incident.started_at - timedelta(hours=3),
        )
        .order_by(DeploymentEvent.timestamp.desc())
        .limit(3)
        .all()
    )
    if deps:
        d = deps[0]
        d_status = "warning"
        d_obs = f"Recent release {d.version} ({d.commit_sha[:7]}) by {d.author}: {d.summary}"
    else:
        d_status = "ok"
        d_obs = "No deployment events recorded in the 3h pre-incident window."
    steps.append(
        InvestigationStep(
            step=3,
            tool_name="check_recent_deployments",
            thought="Determine whether a code, config, or canary rollout preceded the anomaly.",
            observation=d_obs,
            status=d_status,
            duration_ms=round((time.perf_counter() - t0) * 1000, 1),
        )
    )
    observations_for_llm.append({"tool": "check_recent_deployments", "observation": d_obs})

    # Step 4: Dependency Blast Radius Analysis
    t0 = time.perf_counter()
    blast = compute_blast_radius(db, incident.service)
    b_status = "critical" if blast.risk_level == "critical" else ("warning" if blast.impacted_services else "ok")
    b_obs = (
        f"Risk={blast.risk_level}. Upstream callers impacted: "
        f"{', '.join(blast.impacted_services) if blast.impacted_services else 'none'}. "
        f"Downstream deps: {', '.join(blast.downstream_dependencies) if blast.downstream_dependencies else 'none'}."
    )
    steps.append(
        InvestigationStep(
            step=4,
            tool_name="analyze_blast_radius",
            thought="Traverse the service dependency graph to estimate cascading impact.",
            observation=b_obs,
            status=b_status,
            duration_ms=round((time.perf_counter() - t0) * 1000, 1),
        )
    )
    observations_for_llm.append({"tool": "analyze_blast_radius", "observation": b_obs})

    # Step 5: Hybrid Semantic Vector RAG + Incident Memory
    t0 = time.perf_counter()
    query = f"{incident.service} {incident.title} {incident.summary} " + " ".join(l.message for l in error_logs[:3])
    matches = hybrid_search_knowledge(db, query, service=incident.service, top_k=3)
    if matches:
        top = matches[0]
        r_status = "ok"
        r_obs = (
            f"Top match [{top.source} #{top.source_id}] (score {int(top.score * 100)}%, "
            f"sem={top.semantic_score:.2f}, lex={top.lexical_score:.2f}): {top.title} — {top.summary[:120]}"
        )
    else:
        r_status = "warning"
        r_obs = "No matching runbooks or prior incident memories found."
    steps.append(
        InvestigationStep(
            step=5,
            tool_name="retrieve_knowledge_base",
            thought="Search SRE runbooks and resolved incident memory using hybrid semantic + lexical RAG.",
            observation=r_obs,
            status=r_status,
            duration_ms=round((time.perf_counter() - t0) * 1000, 1),
        )
    )
    observations_for_llm.append({"tool": "retrieve_knowledge_base", "observation": r_obs})

    # Step 6: Synthesize Final Verdict (Gemini live when configured, deterministic fallback otherwise)
    t0 = time.perf_counter()
    mode = "deterministic_agent"
    final_verdict = (
        f"Root-cause hypothesis for {incident.service}: "
        + (matches[0].summary if matches else incident.summary)
        + (f" Correlated release: {deps[0].version} ({deps[0].summary})." if deps else "")
        + (f" Blast radius impacts: {', '.join(blast.impacted_services)}." if blast.impacted_services else "")
    )
    confidence = round(
        min(
            0.95,
            0.58
            + (0.14 if deps else 0.0)
            + (0.12 if error_logs else 0.0)
            + (0.10 if matches else 0.0),
        ),
        2,
    )

    if is_gemini_configured():
        gemini_out = generate_structured_json(
            (
                "You are OpsPilot's Autonomous Incident Investigator Agent. "
                "Synthesize a concise, evidence-grounded root-cause verdict (2-4 sentences) and "
                "confidence score (0.0 to 1.0) strictly from the tool observations provided."
            ),
            json.dumps(
                {
                    "incident": {"id": incident.id, "service": incident.service, "title": incident.title},
                    "tool_observations": observations_for_llm,
                }
            ),
            _VERDICT_SCHEMA,
            temperature=0.1,
        )
        if gemini_out and gemini_out.get("final_verdict"):
            final_verdict = str(gemini_out["final_verdict"])
            confidence = round(min(1.0, max(0.0, float(gemini_out.get("confidence", confidence)))), 2)
            mode = "gemini_agent"

    steps.append(
        InvestigationStep(
            step=6,
            tool_name="synthesize_verdict",
            thought="Combine all 5 tool observations into an evidence-backed verdict and confidence score.",
            observation=f"Completed via {mode} with confidence {int(confidence * 100)}%.",
            status="ok",
            duration_ms=round((time.perf_counter() - t0) * 1000, 1),
        )
    )

    total_ms = round((time.perf_counter() - t_total) * 1000, 1)
    run = InvestigationRun(
        incident_id=incident.id,
        mode=mode,
        final_verdict=final_verdict,
        confidence=confidence,
        steps_json=json.dumps([s.model_dump() for s in steps]),
        total_duration_ms=total_ms,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    return InvestigationRunOut(
        id=run.id,
        incident_id=run.incident_id,
        mode=run.mode,
        final_verdict=run.final_verdict,
        confidence=run.confidence,
        steps=steps,
        total_duration_ms=run.total_duration_ms,
        created_at=run.created_at,
    )


def get_latest_investigation(db: Session, incident_id: int) -> InvestigationRunOut | None:
    run = (
        db.query(InvestigationRun)
        .filter(InvestigationRun.incident_id == incident_id)
        .order_by(InvestigationRun.created_at.desc(), InvestigationRun.id.desc())
        .first()
    )
    if not run:
        return None
    return InvestigationRunOut(
        id=run.id,
        incident_id=run.incident_id,
        mode=run.mode,
        final_verdict=run.final_verdict,
        confidence=run.confidence,
        steps=[InvestigationStep(**s) for s in json.loads(run.steps_json or "[]")],
        total_duration_ms=run.total_duration_ms,
        created_at=run.created_at,
    )
