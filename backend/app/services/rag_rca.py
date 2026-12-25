from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy.orm import Session

from app.db.models import AnomalyEvent, DeploymentEvent, Incident, LogEntry, MetricPoint, Runbook
from app.schemas import (
    EvidenceCitation,
    RemediationAction,
    StructuredRCAReport,
)
from app.services.gemini_client import generate_structured_json, is_gemini_configured
from app.services.topology import compute_blast_radius


def retrieve_relevant_runbooks(
    db: Session,
    query_text: str,
    service: str,
    top_k: int = 3,
) -> list[tuple[Runbook, float]]:
    """Retrieve the most relevant SRE runbooks using TF-IDF cosine similarity + service boost."""
    runbooks = db.query(Runbook).all()
    if not runbooks:
        return []

    corpus = [
        f"{rb.service} {rb.category} {rb.title} {rb.symptoms} {rb.root_cause_pattern} {rb.tags}"
        for rb in runbooks
    ]
    vectorizer = TfidfVectorizer(stop_words="english")
    matrix = vectorizer.fit_transform(corpus + [query_text])
    sims = cosine_similarity(matrix[-1], matrix[:-1]).flatten()

    scored: list[tuple[Runbook, float]] = []
    for idx, rb in enumerate(runbooks):
        score = float(sims[idx])
        if rb.service == service:
            score += 0.25
        elif rb.service == "global":
            score += 0.08
        scored.append((rb, round(min(0.99, score), 3)))

    scored.sort(key=lambda item: item[1], reverse=True)
    return scored[:top_k]


def gather_incident_evidence(db: Session, incident: Incident) -> dict[str, Any]:
    window_start = incident.started_at - timedelta(minutes=45)
    metrics = (
        db.query(MetricPoint)
        .filter(MetricPoint.service == incident.service, MetricPoint.timestamp >= window_start)
        .order_by(MetricPoint.timestamp.desc())
        .limit(15)
        .all()
    )
    logs = (
        db.query(LogEntry)
        .filter(
            LogEntry.service == incident.service,
            LogEntry.timestamp >= window_start,
            LogEntry.level.in_(["ERROR", "CRITICAL", "WARN"]),
        )
        .order_by(LogEntry.timestamp.desc())
        .limit(15)
        .all()
    )
    deployments = (
        db.query(DeploymentEvent)
        .filter(
            DeploymentEvent.service == incident.service,
            DeploymentEvent.timestamp >= incident.started_at - timedelta(hours=3),
        )
        .order_by(DeploymentEvent.timestamp.desc())
        .limit(5)
        .all()
    )
    anomalies = (
        db.query(AnomalyEvent)
        .filter(AnomalyEvent.service == incident.service, AnomalyEvent.timestamp >= window_start)
        .order_by(AnomalyEvent.timestamp.desc())
        .limit(5)
        .all()
    )

    return {
        "metrics": metrics,
        "logs": logs,
        "deployments": deployments,
        "anomalies": anomalies,
    }


def _build_evidence_citations(
    evidence: dict[str, Any],
    retrieved_runbooks: list[tuple[Runbook, float]],
) -> list[EvidenceCitation]:
    citations: list[EvidenceCitation] = []

    if evidence["metrics"]:
        latest_m = evidence["metrics"][0]
        citations.append(
            EvidenceCitation(
                source_type="metric",
                reference_id=f"metric-{latest_m.id}",
                summary=(
                    f"cpu={latest_m.cpu_pct:.1f}%, mem={latest_m.memory_pct:.1f}%, "
                    f"p95={latest_m.latency_p95_ms:.0f}ms, err={latest_m.error_rate_pct:.2f}%, "
                    f"db_pool={latest_m.db_connections_pct:.1f}%"
                ),
                relevance_score=0.94,
            )
        )

    for log in evidence["logs"][:2]:
        citations.append(
            EvidenceCitation(
                source_type="log",
                reference_id=f"log-{log.id} ({log.trace_id or 'no-trace'})",
                summary=f"[{log.level}] {log.message[:180]}",
                relevance_score=0.91 if log.level in ("ERROR", "CRITICAL") else 0.78,
            )
        )

    for dep in evidence["deployments"][:1]:
        citations.append(
            EvidenceCitation(
                source_type="deployment",
                reference_id=f"deploy-{dep.version} ({dep.commit_sha[:7]})",
                summary=f"{dep.environment} deploy by {dep.author}: {dep.summary}",
                relevance_score=0.88,
            )
        )

    for rb, score in retrieved_runbooks[:2]:
        citations.append(
            EvidenceCitation(
                source_type="runbook",
                reference_id=f"runbook-{rb.id}",
                summary=f"{rb.title} — {rb.root_cause_pattern[:140]}",
                relevance_score=max(0.55, score),
            )
        )

    return citations


def _synthesize_deterministic_rca(
    db: Session,
    incident: Incident,
    evidence: dict[str, Any],
    retrieved_runbooks: list[tuple[Runbook, float]],
    citations: list[EvidenceCitation],
) -> StructuredRCAReport:
    blast = compute_blast_radius(db, incident.service)
    top_runbook, top_rb_score = retrieved_runbooks[0] if retrieved_runbooks else (None, 0.5)
    latest_m = evidence["metrics"][0] if evidence["metrics"] else None
    latest_anomaly = evidence["anomalies"][0] if evidence["anomalies"] else None
    top_features = json.loads(latest_anomaly.top_features_json) if latest_anomaly else []

    lead_metric_desc = (
        f"{top_features[0]['feature']} surged to {top_features[0]['value']} "
        f"(baseline {top_features[0]['baseline_mean']}, z={top_features[0]['z_score']}σ)"
        if top_features
        else "anomalous resource and latency telemetry"
    )

    correlated_deployments = [
        f"{d.version} ({d.commit_sha[:7]}) by {d.author} — {d.summary}"
        for d in evidence["deployments"]
    ]

    if top_runbook:
        root_cause = f"{top_runbook.root_cause_pattern} (corroborated by {lead_metric_desc})"
        steps_raw = json.loads(top_runbook.remediation_steps_json)
        remediation_actions = [
            RemediationAction(
                step=i + 1,
                title=f"Runbook Step {i + 1}",
                command_or_action=step,
                risk_level="low" if i == 0 else "medium",
                expected_impact="Stabilizes service SLOs and relieves saturation",
            )
            for i, step in enumerate(steps_raw[:4])
        ]
        rollback_cmd = top_runbook.rollback_command or f"kubectl rollout undo deployment/{incident.service} -n prod"
    else:
        root_cause = f"Multi-dimensional performance regression on {incident.service} driven by {lead_metric_desc}."
        remediation_actions = [
            RemediationAction(
                step=1,
                title="Inspect hot pods & error traces",
                command_or_action=f"kubectl top pods -l app={incident.service} -n prod",
                risk_level="low",
                expected_impact="Confirms saturated replicas",
            ),
            RemediationAction(
                step=2,
                title="Rollback latest deployment if correlated",
                command_or_action=f"kubectl rollout undo deployment/{incident.service} -n prod",
                risk_level="medium",
                expected_impact="Restores prior known-good baseline",
            ),
        ]
        rollback_cmd = f"kubectl rollout undo deployment/{incident.service} -n prod"

    factors = [lead_metric_desc]
    if evidence["logs"]:
        factors.append(f"Error log spike: {len(evidence['logs'])} WARN/ERROR/CRITICAL entries observed.")
    if correlated_deployments:
        factors.append(f"Recent deployment proximity: {correlated_deployments[0]}")
    if latest_m and latest_m.db_connections_pct >= 80:
        factors.append(f"Database connection pool saturation at {latest_m.db_connections_pct:.1f}%.")
    if blast.impacted_services:
        factors.append(
            f"Blast radius ({blast.risk_level}): impacts upstream callers {', '.join(blast.impacted_services)}."
        )

    confidence = round(min(0.96, max(0.62, 0.55 + 0.25 * top_rb_score + (0.12 if correlated_deployments else 0.0))), 2)

    blast_sentence = (
        f" Blast radius impacts: {', '.join(blast.impacted_services)}."
        if blast.impacted_services
        else ""
    )

    return StructuredRCAReport(
        incident_id=incident.id,
        service=incident.service,
        root_cause=root_cause,
        confidence=confidence,
        analysis_mode="deterministic_rag",
        executive_summary=(
            f"OpsPilot correlated {len(evidence['metrics'])} metric windows, {len(evidence['logs'])} error logs, "
            f"and {len(retrieved_runbooks)} RAG runbooks for {incident.service}. "
            f"Primary trigger: {lead_metric_desc}.{blast_sentence}"
        ),
        contributing_factors=factors,
        correlated_deployments=correlated_deployments,
        evidence_citations=citations,
        recommended_fixes=remediation_actions,
        verification_steps=[
            f"Verify {incident.service} p95 latency returns below 250ms for 10 consecutive minutes.",
            "Confirm HTTP 5xx error rate drops below 0.5% in Prometheus and Loki.",
            "Ensure Isolation Forest anomaly score stabilizes below 0.40.",
        ],
        rollback_command=rollback_cmd,
        generated_at=datetime.now(timezone.utc),
    )


_RCA_GEMINI_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "root_cause": {"type": "STRING"},
        "confidence": {"type": "NUMBER"},
        "executive_summary": {"type": "STRING"},
        "contributing_factors": {"type": "ARRAY", "items": {"type": "STRING"}},
        "recommended_fixes": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "step": {"type": "INTEGER"},
                    "title": {"type": "STRING"},
                    "command_or_action": {"type": "STRING"},
                    "risk_level": {"type": "STRING", "enum": ["low", "medium", "high"]},
                    "expected_impact": {"type": "STRING"},
                },
                "required": ["step", "title", "command_or_action", "risk_level", "expected_impact"],
            },
        },
        "verification_steps": {"type": "ARRAY", "items": {"type": "STRING"}},
        "rollback_command": {"type": "STRING"},
    },
    "required": [
        "root_cause",
        "confidence",
        "executive_summary",
        "contributing_factors",
        "recommended_fixes",
        "verification_steps",
        "rollback_command",
    ],
}


def _try_llm_structured_rca(
    incident: Incident,
    evidence: dict[str, Any],
    retrieved_runbooks: list[tuple[Runbook, float]],
    citations: list[EvidenceCitation],
) -> StructuredRCAReport | None:
    if not is_gemini_configured():
        return None

    context_payload = {
        "incident": {
            "id": incident.id,
            "title": incident.title,
            "service": incident.service,
            "severity": incident.severity,
            "summary": incident.summary,
        },
        "evidence": [c.model_dump() for c in citations],
        "runbooks": [
            {
                "id": rb.id,
                "title": rb.title,
                "root_cause_pattern": rb.root_cause_pattern,
                "remediation_steps": json.loads(rb.remediation_steps_json),
                "rollback_command": rb.rollback_command,
            }
            for rb, _ in retrieved_runbooks
        ],
    }

    system_prompt = (
        "You are OpsPilot AI, an expert SRE Root Cause Analysis engine. "
        "Analyze ONLY the provided telemetry evidence, error logs, deployments, and retrieved runbooks. "
        "Be precise, concise, and avoid hallucinating facts not present in the evidence. "
        "Keep confidence between 0.0 and 1.0."
    )

    try:
        parsed = generate_structured_json(
            system_prompt,
            json.dumps(context_payload),
            _RCA_GEMINI_SCHEMA,
            temperature=0.1,
            timeout=25.0,
        )
        if not parsed:
            return None

        fixes = [
            RemediationAction(**item)
            for item in parsed.get("recommended_fixes", [])[:5]
        ]
        if not fixes:
            return None

        confidence = float(min(1.0, max(0.0, float(parsed.get("confidence", 0.85)))))
        return StructuredRCAReport(
            incident_id=incident.id,
            service=incident.service,
            root_cause=parsed["root_cause"],
            confidence=confidence,
            analysis_mode="llm_rag",
            executive_summary=parsed["executive_summary"],
            contributing_factors=parsed.get("contributing_factors", []),
            correlated_deployments=[
                f"{d.version} ({d.commit_sha[:7]}) by {d.author}" for d in evidence["deployments"]
            ],
            evidence_citations=citations,
            recommended_fixes=fixes,
            verification_steps=parsed.get("verification_steps", []),
            rollback_command=parsed.get("rollback_command", f"kubectl rollout undo deployment/{incident.service}"),
            generated_at=datetime.now(timezone.utc),
        )
    except Exception:
        return None


def generate_and_persist_rca(db: Session, incident: Incident) -> StructuredRCAReport:
    evidence = gather_incident_evidence(db, incident)
    log_text = " ".join(log.message for log in evidence["logs"][:6])
    query_text = f"{incident.service} {incident.title} {incident.summary} {log_text}"
    retrieved_runbooks = retrieve_relevant_runbooks(db, query_text, incident.service, top_k=3)
    citations = _build_evidence_citations(evidence, retrieved_runbooks)

    report = _try_llm_structured_rca(incident, evidence, retrieved_runbooks, citations)
    if report is None:
        report = _synthesize_deterministic_rca(db, incident, evidence, retrieved_runbooks, citations)

    incident.rca_report_json = report.model_dump_json()
    if incident.status == "open":
        incident.status = "investigating"
    db.commit()
    db.refresh(incident)
    return report
