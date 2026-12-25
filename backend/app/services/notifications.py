from __future__ import annotations

import json
from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import AlertRule, Incident, Notification
from app.schemas import PostmortemExport, StructuredRCAReport
from app.services.topology import compute_blast_radius


def dispatch_notification(
    db: Session,
    *,
    incident_id: int | None,
    service: str,
    channel: str,
    severity: str,
    title: str,
    message: str,
) -> Notification:
    """Persist notification and dispatch outbound webhook if configured."""
    settings = get_settings()
    rule = db.query(AlertRule).filter(AlertRule.service == service).first()
    webhook_url = (rule.webhook_url if rule and rule.webhook_url else "") or settings.ALERT_WEBHOOK_URL

    delivery_status = "sent"
    if webhook_url:
        payload = {
            "text": f"[{severity.upper()}] {title}\n{message}",
            "service": service,
            "severity": severity,
            "incident_id": incident_id,
            "source": "opspilot",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        try:
            resp = httpx.post(webhook_url, json=payload, timeout=4.0)
            delivery_status = "webhook_delivered" if resp.status_code < 400 else f"webhook_http_{resp.status_code}"
        except Exception:
            delivery_status = "webhook_failed_queued_local"

    notif = Notification(
        incident_id=incident_id,
        channel="webhook" if webhook_url else channel,
        severity=severity,
        title=title,
        message=message,
        status=delivery_status,
    )
    db.add(notif)
    db.commit()
    db.refresh(notif)
    return notif


def build_incident_postmortem(db: Session, incident: Incident) -> PostmortemExport:
    blast = compute_blast_radius(db, incident.service)
    rca: StructuredRCAReport | None = None
    if incident.rca_report_json and incident.rca_report_json != "{}":
        try:
            rca = StructuredRCAReport.model_validate_json(incident.rca_report_json)
        except Exception:
            rca = None

    duration_str = "Ongoing"
    if incident.resolved_at and incident.started_at:
        mins = (incident.resolved_at - incident.started_at).total_seconds() / 60.0
        duration_str = f"{mins:.1f} minutes"

    lines = [
        f"# Incident Postmortem #{incident.id}: {incident.title}",
        "",
        f"- **Service:** `{incident.service}`",
        f"- **Severity:** `{incident.severity.upper()}`",
        f"- **Status:** `{incident.status}`",
        f"- **Detection Mode:** `{'Predictive Pre-Breach' if incident.predicted else 'Reactive Anomaly'}`",
        f"- **ML Anomaly Score:** `{round(incident.anomaly_score * 100)}%`",
        f"- **Started At:** `{incident.started_at.isoformat()}`",
        f"- **Resolved At:** `{incident.resolved_at.isoformat() if incident.resolved_at else 'Open'}`",
        f"- **Duration:** `{duration_str}`",
        f"- **Owner:** `{incident.assigned_to}`",
        "",
        "## Summary",
        incident.summary,
        "",
        "## Service Blast Radius",
        f"- **Blast Risk:** `{blast.risk_level.upper()}`",
        f"- **Upstream Callers Impacted:** {', '.join(blast.impacted_services) if blast.impacted_services else 'None'}",
        f"- **Downstream Dependencies:** {', '.join(blast.downstream_dependencies) if blast.downstream_dependencies else 'None'}",
        "",
    ]

    if rca:
        lines.extend(
            [
                f"## AI Root Cause Analysis (`{rca.analysis_mode}`, confidence {int(rca.confidence * 100)}%)",
                f"**Root Cause:** {rca.root_cause}",
                "",
                rca.executive_summary,
                "",
                "### Contributing Factors",
                *[f"- {f}" for f in rca.contributing_factors],
                "",
                "### Evidence Citations",
                *[f"- **[{c.source_type.upper()} · {c.reference_id}]** {c.summary}" for c in rca.evidence_citations],
                "",
                "### Remediation Actions",
                *[
                    f"{fix.step}. **{fix.title}** (`risk: {fix.risk_level}`)\n   ```bash\n   {fix.command_or_action}\n   ```"
                    for fix in rca.recommended_fixes
                ],
                "",
                "### Rollback Command",
                f"```bash\n{rca.rollback_command}\n```",
                "",
                "### Verification Checklist",
                *[f"- [ ] {v}" for v in rca.verification_steps],
            ]
        )

    now = datetime.now(timezone.utc)
    return PostmortemExport(
        incident_id=incident.id,
        filename=f"opspilot-postmortem-inc-{incident.id}-{incident.service}.md",
        markdown="\n".join(lines),
        generated_at=now,
    )
