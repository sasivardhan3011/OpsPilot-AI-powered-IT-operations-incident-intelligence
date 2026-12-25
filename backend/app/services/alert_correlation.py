from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db.models import Incident, ServiceEdge
from app.schemas import AlertCorrelationReport, CorrelatedCluster
from app.services.gemini_client import generate_text, is_gemini_configured

_SEVERITY_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1}


def correlate_active_incidents(db: Session) -> AlertCorrelationReport:
    """Group cascading active incidents using service topology + time proximity to cut alert noise."""
    active = (
        db.query(Incident)
        .filter(Incident.status.in_(["open", "investigating"]))
        .order_by(Incident.started_at.asc())
        .all()
    )
    if not active:
        return AlertCorrelationReport(
            total_active_incidents=0,
            cluster_count=0,
            noise_reduction_pct=0.0,
            clusters=[],
            generated_at=datetime.now(timezone.utc),
        )

    edges = db.query(ServiceEdge).all()
    neighbors: dict[str, set[str]] = {}
    downstream_count: dict[str, int] = {}
    upstream_map: dict[str, set[str]] = {}

    for e in edges:
        neighbors.setdefault(e.source_service, set()).add(e.target_service)
        neighbors.setdefault(e.target_service, set()).add(e.source_service)
        upstream_map.setdefault(e.target_service, set()).add(e.source_service)
        downstream_count[e.target_service] = downstream_count.get(e.target_service, 0) + 1

    # Union-Find to cluster incidents linked via service dependency edges within 60 minutes
    parent = list(range(len(active)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[ri] = rj

    for i in range(len(active)):
        for j in range(i + 1, len(active)):
            a, b = active[i], active[j]
            ta = a.started_at if a.started_at.tzinfo else a.started_at.replace(tzinfo=timezone.utc)
            tb = b.started_at if b.started_at.tzinfo else b.started_at.replace(tzinfo=timezone.utc)
            close_in_time = abs((ta - tb).total_seconds()) <= 3600
            same_or_adjacent = a.service == b.service or b.service in neighbors.get(a.service, set())
            if close_in_time and same_or_adjacent:
                union(i, j)

    groups: dict[int, list[Incident]] = {}
    for idx, inc in enumerate(active):
        groups.setdefault(find(idx), []).append(inc)

    clusters: list[CorrelatedCluster] = []
    for c_idx, (_, items) in enumerate(groups.items(), start=1):
        services_set = sorted({it.service for it in items})
        # Probable root service = deepest dependency (most callers) among involved services
        root_service = max(
            services_set,
            key=lambda s: (len(upstream_map.get(s, set()) & set(services_set)), downstream_count.get(s, 0)),
        )
        max_sev = max(items, key=lambda it: _SEVERITY_RANK.get(it.severity, 1)).severity
        if max_sev not in ("critical", "high", "medium", "low"):
            max_sev = "high"

        noise_pct = round(((len(items) - 1) / len(items)) * 100.0, 1) if len(items) > 1 else 0.0
        summary = (
            f"Grouped {len(items)} related alert(s) across {', '.join(services_set)}. "
            f"Probable root origin: {root_service}."
            if len(items) > 1
            else f"Isolated active incident on {root_service}: {items[0].title}"
        )
        analysis_mode = "deterministic_graph"

        if is_gemini_configured() and len(items) > 1:
            llm_summary = generate_text(
                "You are OpsPilot Alert Correlator. Write a crisp 1-2 sentence SRE cluster brief naming the likely root service and cascading effect.",
                json.dumps(
                    {
                        "root_service_candidate": root_service,
                        "incidents": [{"id": x.id, "service": x.service, "title": x.title, "severity": x.severity} for x in items],
                    }
                ),
                temperature=0.1,
            )
            if llm_summary:
                summary = llm_summary
                analysis_mode = "gemini_live"

        clusters.append(
            CorrelatedCluster(
                cluster_id=f"CLU-{c_idx:02d}",
                root_service=root_service,
                severity=max_sev,  # type: ignore[arg-type]
                incident_ids=[it.id for it in items],
                services_involved=services_set,
                alert_count=len(items),
                noise_reduction_pct=noise_pct,
                summary=summary,
                analysis_mode=analysis_mode,  # type: ignore[arg-type]
            )
        )

    clusters.sort(key=lambda c: (-c.alert_count, -_SEVERITY_RANK.get(c.severity, 1)))
    overall_noise = round(((len(active) - len(clusters)) / len(active)) * 100.0, 1) if len(active) > 1 else 0.0

    return AlertCorrelationReport(
        total_active_incidents=len(active),
        cluster_count=len(clusters),
        noise_reduction_pct=overall_noise,
        clusters=clusters,
        generated_at=datetime.now(timezone.utc),
    )
