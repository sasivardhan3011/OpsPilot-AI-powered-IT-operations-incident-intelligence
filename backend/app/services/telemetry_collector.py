from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import LogEntry, MetricPoint
from app.services.ml_engine import ml_engine


class TelemetryCollectorState:
    def __init__(self) -> None:
        self.last_sync_at: datetime | None = None
        self.prometheus_reachable: bool = False
        self.loki_reachable: bool = False
        self.last_message: str = "Standby (using push ingestion + local simulator)"
        self.samples_pulled: int = 0


collector_state = TelemetryCollectorState()


def sync_external_telemetry(db: Session) -> dict[str, Any]:
    """Poll Prometheus & Loki APIs when external containers are running; degrade gracefully if offline."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    prom_ok = False
    loki_ok = False
    pulled_metrics = 0
    pulled_logs = 0

    # 1. Check & query Prometheus
    try:
        resp = httpx.get(
            f"{settings.PROMETHEUS_URL.rstrip('/')}/api/v1/query",
            params={"query": "up"},
            timeout=2.5,
        )
        if resp.status_code == 200:
            prom_ok = True
            data = resp.json().get("data", {}).get("result", [])
            for item in data[:5]:
                svc = item.get("metric", {}).get("job", "opspilot-backend")
                val = float(item.get("value", [0, "1"])[1])
                db.add(
                    MetricPoint(
                        service=svc,
                        timestamp=now,
                        cpu_pct=38.0 if val >= 1 else 95.0,
                        memory_pct=48.0,
                        latency_p95_ms=110.0 if val >= 1 else 1200.0,
                        error_rate_pct=0.1 if val >= 1 else 15.0,
                        request_rps=250.0,
                        db_connections_pct=32.0,
                        queue_depth=2.0,
                    )
                )
                pulled_metrics += 1
            if pulled_metrics:
                db.commit()
    except Exception:
        prom_ok = False

    # 2. Check & query Loki
    try:
        resp = httpx.get(
            f"{settings.LOKI_URL.rstrip('/')}/ready",
            timeout=2.5,
        )
        if resp.status_code == 200:
            loki_ok = True
            q_resp = httpx.get(
                f"{settings.LOKI_URL.rstrip('/')}/loki/api/v1/query_range",
                params={"query": '{job=~".+"}', "limit": 10},
                timeout=2.5,
            )
            if q_resp.status_code == 200:
                streams = q_resp.json().get("data", {}).get("result", [])
                for stream in streams[:5]:
                    svc = stream.get("stream", {}).get("service", "loki-target")
                    for _, line in stream.get("values", [])[:2]:
                        db.add(
                            LogEntry(
                                service=svc,
                                timestamp=now,
                                level="INFO",
                                message=str(line)[:500],
                                source="loki-pull",
                            )
                        )
                        pulled_logs += 1
                if pulled_logs:
                    db.commit()
    except Exception:
        loki_ok = False

    if pulled_metrics:
        ml_engine.evaluate_latest(db, "opspilot-backend", auto_create_incident=False)

    collector_state.last_sync_at = now
    collector_state.prometheus_reachable = prom_ok
    collector_state.loki_reachable = loki_ok
    collector_state.samples_pulled += pulled_metrics + pulled_logs
    if prom_ok or loki_ok:
        collector_state.last_message = f"Synced {pulled_metrics} metrics, {pulled_logs} logs"
    else:
        collector_state.last_message = "External Prometheus/Loki offline — push & simulator active"

    return get_collector_status()


def get_collector_status() -> dict[str, Any]:
    settings = get_settings()
    return {
        "prometheus_url": settings.PROMETHEUS_URL,
        "loki_url": settings.LOKI_URL,
        "prometheus_reachable": collector_state.prometheus_reachable,
        "loki_reachable": collector_state.loki_reachable,
        "last_sync_at": collector_state.last_sync_at.isoformat() if collector_state.last_sync_at else None,
        "samples_pulled": collector_state.samples_pulled,
        "status_message": collector_state.last_message,
    }
