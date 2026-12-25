from __future__ import annotations

from collections import deque
from sqlalchemy.orm import Session

from app.db.models import ServiceEdge
from app.schemas import BlastRadiusSummary


def compute_blast_radius(db: Session, service: str) -> BlastRadiusSummary:
    edges = db.query(ServiceEdge).all()
    upstream_map: dict[str, list[str]] = {}
    downstream_map: dict[str, list[str]] = {}

    for edge in edges:
        downstream_map.setdefault(edge.source_service, []).append(edge.target_service)
        upstream_map.setdefault(edge.target_service, []).append(edge.source_service)

    direct_upstream = sorted(set(upstream_map.get(service, [])))
    direct_downstream = sorted(set(downstream_map.get(service, [])))

    # If a service fails, all upstream callers calling it (transitively) experience blast radius
    visited: set[str] = set()
    queue: deque[str] = deque(direct_upstream)
    while queue:
        curr = queue.popleft()
        if curr in visited or curr == service:
            continue
        visited.add(curr)
        for parent in upstream_map.get(curr, []):
            if parent not in visited:
                queue.append(parent)

    impacted = sorted(visited)
    impact_count = len(impacted) + len(direct_downstream)
    if len(impacted) >= 2 or service == "postgres-primary":
        risk = "critical"
    elif impact_count >= 2:
        risk = "high"
    elif impact_count == 1:
        risk = "medium"
    else:
        risk = "low"

    return BlastRadiusSummary(
        service=service,
        upstream_callers=direct_upstream,
        downstream_dependencies=direct_downstream,
        impacted_services=impacted,
        risk_level=risk,
    )
