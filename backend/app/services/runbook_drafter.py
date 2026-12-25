from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import Incident, LogEntry
from app.schemas import DraftRunbookOut, StructuredRCAReport
from app.services.gemini_client import generate_structured_json, is_gemini_configured

_RUNBOOK_DRAFT_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "title": {"type": "STRING"},
        "category": {"type": "STRING"},
        "symptoms": {"type": "STRING"},
        "root_cause_pattern": {"type": "STRING"},
        "remediation_steps": {"type": "ARRAY", "items": {"type": "STRING"}},
        "rollback_command": {"type": "STRING"},
        "tags": {"type": "STRING"},
    },
    "required": [
        "title",
        "category",
        "symptoms",
        "root_cause_pattern",
        "remediation_steps",
        "rollback_command",
        "tags",
    ],
}


def draft_runbook_from_incident(db: Session, incident: Incident) -> DraftRunbookOut:
    rca: StructuredRCAReport | None = None
    if incident.rca_report_json and incident.rca_report_json != "{}":
        try:
            rca = StructuredRCAReport.model_validate_json(incident.rca_report_json)
        except Exception:
            rca = None

    recent_logs = (
        db.query(LogEntry)
        .filter(LogEntry.service == incident.service, LogEntry.level.in_(["ERROR", "CRITICAL", "WARN"]))
        .order_by(LogEntry.timestamp.desc())
        .limit(4)
        .all()
    )

    if is_gemini_configured():
        ctx = {
            "incident": {
                "id": incident.id,
                "service": incident.service,
                "title": incident.title,
                "summary": incident.summary,
                "severity": incident.severity,
            },
            "rca": rca.model_dump(mode="json") if rca else None,
            "error_logs": [l.message for l in recent_logs],
        }
        parsed = generate_structured_json(
            (
                "You are OpsPilot Runbook Architect. Convert the incident and its evidence into a crisp, "
                "reusable SRE runbook suitable for future RAG retrieval."
            ),
            json.dumps(ctx),
            _RUNBOOK_DRAFT_SCHEMA,
            temperature=0.2,
        )
        if parsed and parsed.get("remediation_steps"):
            return DraftRunbookOut(
                incident_id=incident.id,
                mode="gemini_live",
                title=str(parsed["title"]),
                service=incident.service,
                category=str(parsed.get("category", "reliability")),
                symptoms=str(parsed["symptoms"]),
                root_cause_pattern=str(parsed["root_cause_pattern"]),
                remediation_steps=[str(s) for s in parsed["remediation_steps"][:6]],
                rollback_command=str(parsed["rollback_command"]),
                tags=str(parsed.get("tags", incident.service)),
            )

    # Deterministic fallback draft
    steps = (
        [f"{f.title}: {f.command_or_action}" for f in rca.recommended_fixes[:4]]
        if rca
        else [
            f"Inspect pod health & logs for {incident.service}",
            f"Verify recent deployments for regressions on {incident.service}",
            f"Rollback if error rate stays above SLO threshold",
        ]
    )
    symptoms = (
        "; ".join(l.message[:80] for l in recent_logs[:2])
        if recent_logs
        else incident.summary[:160]
    )
    return DraftRunbookOut(
        incident_id=incident.id,
        mode="deterministic_draft",
        title=f"Mitigation Playbook: {incident.title[:80]}",
        service=incident.service,
        category="incident-derived",
        symptoms=symptoms,
        root_cause_pattern=rca.root_cause if rca else incident.summary,
        remediation_steps=steps,
        rollback_command=rca.rollback_command if rca else f"kubectl rollout undo deployment/{incident.service} -n prod",
        tags=f"{incident.service},auto-draft,{incident.severity}",
    )
