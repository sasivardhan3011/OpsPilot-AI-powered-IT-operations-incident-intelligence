from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db.models import AnomalyEvent, DeploymentEvent, Incident, LogEntry, MetricPoint
from app.schemas import CopilotAskResponse, CopilotCitation
from app.services.gemini_client import generate_text, is_gemini_configured
from app.services.rag_rca import retrieve_relevant_runbooks
from app.services.topology import compute_blast_radius


def _infer_service_from_question(db: Session, question: str, explicit_service: str | None) -> str | None:
    if explicit_service:
        return explicit_service
    services = [r[0] for r in db.query(MetricPoint.service).distinct().all()]
    q_lower = question.lower()
    for svc in services:
        if svc.lower() in q_lower:
            return svc
    return None


def answer_sre_question(db: Session, question: str, service: str | None = None) -> CopilotAskResponse:
    target_service = _infer_service_from_question(db, question, service)
    citations: list[CopilotCitation] = []
    suggested_actions: list[str] = []

    # 1. Gather live DB context
    inc_q = db.query(Incident)
    log_q = db.query(LogEntry)
    dep_q = db.query(DeploymentEvent)
    anom_q = db.query(AnomalyEvent)
    met_q = db.query(MetricPoint)

    if target_service:
        inc_q = inc_q.filter(Incident.service == target_service)
        log_q = log_q.filter(LogEntry.service == target_service)
        dep_q = dep_q.filter(DeploymentEvent.service == target_service)
        anom_q = anom_q.filter(AnomalyEvent.service == target_service)
        met_q = met_q.filter(MetricPoint.service == target_service)

    active_incidents = inc_q.filter(Incident.status.in_(["open", "investigating"])).order_by(Incident.started_at.desc()).limit(3).all()
    error_logs = log_q.filter(LogEntry.level.in_(["ERROR", "CRITICAL", "WARN"])).order_by(LogEntry.timestamp.desc()).limit(5).all()
    recent_deploys = dep_q.order_by(DeploymentEvent.timestamp.desc()).limit(3).all()
    latest_anomaly = anom_q.order_by(AnomalyEvent.timestamp.desc(), AnomalyEvent.id.desc()).first()
    latest_metric = met_q.order_by(MetricPoint.timestamp.desc()).first()

    rag_runbooks = retrieve_relevant_runbooks(db, question, target_service or "global", top_k=2)

    if latest_metric:
        citations.append(
            CopilotCitation(
                type="metric",
                label=f"{latest_metric.service} latest snapshot",
                detail=(
                    f"CPU {latest_metric.cpu_pct:.1f}% | Mem {latest_metric.memory_pct:.1f}% | "
                    f"p95 {latest_metric.latency_p95_ms:.0f}ms | Err {latest_metric.error_rate_pct:.2f}% | "
                    f"DB Pool {latest_metric.db_connections_pct:.1f}%"
                ),
            )
        )
    for inc in active_incidents[:2]:
        citations.append(
            CopilotCitation(
                type="incident",
                label=f"Incident #{inc.id} ({inc.severity})",
                detail=f"{inc.title} — {inc.summary[:120]}",
            )
        )
    for log in error_logs[:2]:
        citations.append(
            CopilotCitation(
                type="log",
                label=f"[{log.level}] {log.service}",
                detail=f"{log.message[:140]} (trace={log.trace_id[:10] or 'n/a'})",
            )
        )
    for dep in recent_deploys[:2]:
        citations.append(
            CopilotCitation(
                type="deployment",
                label=f"Deploy {dep.service} {dep.version}",
                detail=f"{dep.summary} (sha {dep.commit_sha[:7]} by {dep.author})",
            )
        )
    for rb, score in rag_runbooks:
        citations.append(
            CopilotCitation(
                type="runbook",
                label=f"Runbook #{rb.id} (sim {int(score * 100)}%)",
                detail=f"{rb.title}: {rb.root_cause_pattern[:120]}",
            )
        )
        if rb.rollback_command:
            suggested_actions.append(rb.rollback_command)

    blast_info = compute_blast_radius(db, target_service) if target_service else None

    # 2. Try Google Gemini LLM if GEMINI_API_KEY is configured
    if is_gemini_configured():
        prompt_ctx = {
            "question": question,
            "target_service": target_service,
            "blast_radius": blast_info.model_dump() if blast_info else None,
            "latest_anomaly_prob": latest_anomaly.predicted_incident_prob if latest_anomaly else None,
            "citations": [c.model_dump() for c in citations],
        }
        llm_answer = generate_text(
            (
                "You are OpsPilot Copilot, an expert SRE assistant. Answer concisely and accurately "
                "using ONLY the provided live telemetry, logs, deployments, blast radius, and runbooks. "
                "If relevant, mention specific metric values, trace IDs, or rollback commands."
            ),
            json.dumps(prompt_ctx),
            temperature=0.2,
            timeout=15.0,
        )
        if llm_answer:
            return CopilotAskResponse(
                answer=llm_answer,
                mode="llm_copilot",
                citations=citations,
                suggested_actions=suggested_actions[:3],
                generated_at=datetime.now(timezone.utc),
            )

    # 3. Deterministic SQL + RAG synthesis fallback
    parts: list[str] = []
    scope_label = f"`{target_service}`" if target_service else "all monitored services"
    if latest_metric and latest_anomaly:
        parts.append(
            f"**Telemetry & ML State ({scope_label}):** Latest snapshot shows CPU at "
            f"{latest_metric.cpu_pct:.1f}%, Memory {latest_metric.memory_pct:.1f}%, p95 latency "
            f"{latest_metric.latency_p95_ms:.0f}ms, error rate {latest_metric.error_rate_pct:.2f}%, "
            f"and Isolation Forest predicted incident risk at {int(latest_anomaly.predicted_incident_prob * 100)}%."
        )
    if active_incidents:
        parts.append(
            f"**Active Incidents ({len(active_incidents)}):** Top issue is `{active_incidents[0].title}` "
            f"(severity `{active_incidents[0].severity}`, status `{active_incidents[0].status}`)."
        )
    else:
        parts.append(f"**Active Incidents:** No open or investigating incidents currently for {scope_label}.")

    if recent_deploys:
        d = recent_deploys[0]
        parts.append(f"**Recent Change:** `{d.service}` deployed `{d.version}` ({d.commit_sha[:7]}) — *{d.summary}*.")

    if error_logs:
        parts.append(f"**Top Error Signal:** `[{error_logs[0].level}] {error_logs[0].message}`")

    if blast_info and blast_info.impacted_services:
        parts.append(
            f"**Blast Radius ({blast_info.risk_level.upper()}):** Degradation on `{blast_info.service}` "
            f"impacts upstream callers: {', '.join(blast_info.impacted_services)}."
        )

    if rag_runbooks:
        rb, _ = rag_runbooks[0]
        parts.append(f"**Matched Runbook ({rb.title}):** {rb.root_cause_pattern}")

    if not suggested_actions and target_service:
        suggested_actions.append(f"kubectl rollout status deployment/{target_service} -n prod")

    return CopilotAskResponse(
        answer="\n\n".join(parts),
        mode="rag_sql_copilot",
        citations=citations,
        suggested_actions=suggested_actions[:3],
        generated_at=datetime.now(timezone.utc),
    )
