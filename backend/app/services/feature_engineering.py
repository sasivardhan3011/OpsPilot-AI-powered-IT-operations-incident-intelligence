from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Sequence

import numpy as np
from sqlalchemy.orm import Session

from app.db.models import DeploymentEvent, LogEntry, MetricPoint

FEATURE_NAMES = [
    "cpu_pct",
    "memory_pct",
    "latency_p95_ms",
    "error_rate_pct",
    "request_rps",
    "db_connections_pct",
    "queue_depth",
]


def extract_metric_matrix(points: Sequence[MetricPoint]) -> np.ndarray:
    if not points:
        return np.empty((0, len(FEATURE_NAMES)), dtype=float)
    rows = [
        [
            float(p.cpu_pct),
            float(p.memory_pct),
            float(p.latency_p95_ms),
            float(p.error_rate_pct),
            float(p.request_rps),
            float(p.db_connections_pct),
            float(p.queue_depth),
        ]
        for p in points
    ]
    return np.array(rows, dtype=float)


def compute_statistical_signals(
    points: Sequence[MetricPoint],
    thresholds_override: dict[str, float] | None = None,
) -> dict:
    """Compute rolling baseline stats, z-scores, EWMA deviation, and linear degradation slopes."""
    matrix = extract_metric_matrix(points)
    if matrix.shape[0] < 3:
        return {
            "z_score_max": 0.0,
            "ewma_deviation": 0.0,
            "top_features": [],
            "time_to_breach_min": None,
            "slope_risk": 0.0,
        }

    latest = matrix[-1]
    baseline = matrix[:-1]
    means = np.mean(baseline, axis=0)
    stds = np.maximum(np.std(baseline, axis=0), np.array([2.5, 2.5, 15.0, 0.35, 10.0, 3.0, 2.0]))
    z_scores = np.abs((latest - means) / stds)

    # EWMA deviation on normalized features
    alpha = 0.3
    ewma = baseline[0].copy()
    for row in baseline[1:]:
        ewma = alpha * row + (1.0 - alpha) * ewma
    ewma_dev = float(np.mean(np.abs(latest - ewma) / stds))

    total_z = float(np.sum(z_scores)) + 1e-6
    contributions = []
    for idx, name in enumerate(FEATURE_NAMES):
        contributions.append(
            {
                "feature": name,
                "value": round(float(latest[idx]), 2),
                "baseline_mean": round(float(means[idx]), 2),
                "z_score": round(float(z_scores[idx]), 2),
                "contribution_pct": round(float(z_scores[idx] / total_z * 100.0), 1),
            }
        )
    contributions.sort(key=lambda x: x["z_score"], reverse=True)

    # Predictive time-to-breach across saturation metrics (CPU > 92%, Memory > 92%, DB Conn > 92%, Latency > 800ms)
    window = matrix[-min(10, matrix.shape[0]):]
    x = np.arange(window.shape[0], dtype=float)
    ov = thresholds_override or {}
    thresholds = {
        "cpu_pct": (0, ov.get("cpu_threshold_pct", 92.0)),
        "memory_pct": (1, ov.get("memory_threshold_pct", 92.0)),
        "latency_p95_ms": (2, ov.get("latency_threshold_ms", 850.0)),
        "db_connections_pct": (5, ov.get("db_connections_threshold_pct", 92.0)),
    }
    eta_candidates: list[float] = []
    slope_risk = 0.0
    for _, (col_idx, limit) in thresholds.items():
        y = window[:, col_idx]
        if len(y) >= 3:
            slope = float(np.polyfit(x, y, 1)[0])
            current_val = float(y[-1])
            if current_val >= limit:
                eta_candidates.append(0.0)
                slope_risk = max(slope_risk, 1.0)
            elif slope > 0.4:
                # Each sample step corresponds to ~1 minute of telemetry cadence
                steps_to_limit = (limit - current_val) / slope
                if 0.0 <= steps_to_limit <= 60.0:
                    eta_candidates.append(round(steps_to_limit, 1))
                    slope_risk = max(slope_risk, min(1.0, (60.0 - steps_to_limit) / 60.0))

    return {
        "z_score_max": round(float(np.max(z_scores)), 3),
        "ewma_deviation": round(ewma_dev, 3),
        "top_features": contributions[:4],
        "time_to_breach_min": min(eta_candidates) if eta_candidates else None,
        "slope_risk": round(slope_risk, 3),
    }


def correlate_service_context(db: Session, service: str, lookback_minutes: int = 90) -> dict:
    """Aggregate recent error logs and deployment events for correlation."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=lookback_minutes)

    recent_logs = (
        db.query(LogEntry)
        .filter(LogEntry.service == service, LogEntry.timestamp >= cutoff)
        .order_by(LogEntry.timestamp.desc())
        .limit(40)
        .all()
    )
    error_logs = [log for log in recent_logs if log.level in ("ERROR", "CRITICAL")]

    recent_deployments = (
        db.query(DeploymentEvent)
        .filter(DeploymentEvent.service == service, DeploymentEvent.timestamp >= cutoff)
        .order_by(DeploymentEvent.timestamp.desc())
        .limit(5)
        .all()
    )

    return {
        "log_total": len(recent_logs),
        "error_log_count": len(error_logs),
        "error_log_ratio": round(len(error_logs) / max(1, len(recent_logs)), 3),
        "latest_deployment": recent_deployments[0] if recent_deployments else None,
        "recent_deployments": recent_deployments,
        "error_logs": error_logs[:10],
    }
