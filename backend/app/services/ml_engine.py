from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from sqlalchemy.orm import Session

from app.db.models import AlertRule, AnomalyEvent, Incident, MaintenanceWindow, MetricPoint
from app.services.feature_engineering import (
    compute_statistical_signals,
    correlate_service_context,
    extract_metric_matrix,
)
from app.services.notifications import dispatch_notification


class AnomalyDetectionEngine:
    """Hybrid ML (Isolation Forest) + Statistical (Z-score / EWMA / Trend) engine."""

    def __init__(self) -> None:
        self.models: dict[str, tuple[StandardScaler, IsolationForest]] = {}
        self.last_trained_at: dict[str, datetime] = {}

    def train_for_service(self, db: Session, service: str, contamination: float | None = None) -> dict:
        if contamination is None:
            rule = db.query(AlertRule).filter(AlertRule.service == service).first()
            contamination = rule.ml_contamination if rule else 0.08
        points = (
            db.query(MetricPoint)
            .filter(MetricPoint.service == service)
            .order_by(MetricPoint.timestamp.asc())
            .limit(500)
            .all()
        )
        matrix = extract_metric_matrix(points)
        if matrix.shape[0] < 12:
            return {"service": service, "trained": False, "samples": int(matrix.shape[0])}

        # Use lower-variance historical slice when available so anomalies stand out cleanly
        error_col = matrix[:, 3]
        healthy_mask = error_col < max(2.5, float(np.percentile(error_col, 85)))
        train_matrix = matrix[healthy_mask] if np.sum(healthy_mask) >= 12 else matrix

        scaler = StandardScaler()
        scaled = scaler.fit_transform(train_matrix)
        iso_forest = IsolationForest(
            n_estimators=120,
            contamination=contamination,
            random_state=42,
        )
        iso_forest.fit(scaled)

        self.models[service] = (scaler, iso_forest)
        self.last_trained_at[service] = datetime.now(timezone.utc)
        return {
            "service": service,
            "trained": True,
            "samples": int(train_matrix.shape[0]),
            "trained_at": self.last_trained_at[service].isoformat(),
        }

    def evaluate_latest(
        self,
        db: Session,
        service: str,
        auto_create_incident: bool = True,
    ) -> AnomalyEvent | None:
        points = (
            db.query(MetricPoint)
            .filter(MetricPoint.service == service)
            .order_by(MetricPoint.timestamp.asc())
            .all()
        )
        if len(points) < 6:
            return None

        rule = db.query(AlertRule).filter(AlertRule.service == service).first()
        thresholds_override = (
            {
                "cpu_threshold_pct": rule.cpu_threshold_pct,
                "memory_threshold_pct": rule.memory_threshold_pct,
                "latency_threshold_ms": rule.latency_threshold_ms,
                "db_connections_threshold_pct": rule.db_connections_threshold_pct,
            }
            if rule
            else None
        )

        recent_window = points[-min(80, len(points)):]
        if service not in self.models:
            self.train_for_service(db, service)

        stat_signals = compute_statistical_signals(recent_window, thresholds_override=thresholds_override)
        latest_point = recent_window[-1]
        latest_vec = extract_metric_matrix([latest_point])

        isolation_norm = 0.0
        iso_flagged = False
        if service in self.models:
            scaler, model = self.models[service]
            scaled_pt = scaler.transform(latest_vec)
            # decision_function > 0 means inlier; < 0 means outlier
            raw_decision = float(model.decision_function(scaled_pt)[0])
            pred = int(model.predict(scaled_pt)[0])
            iso_flagged = pred == -1
            # Map raw_decision into [0, 1] anomaly intensity
            isolation_norm = float(np.clip(0.5 - raw_decision * 1.8, 0.0, 1.0))

        z_max = stat_signals["z_score_max"]
        ewma_dev = stat_signals["ewma_deviation"]
        slope_risk = stat_signals["slope_risk"]
        context = correlate_service_context(db, service)

        # Combine ML score + statistical deviation + log error ratio + deployment proximity
        deploy_boost = 0.08 if context["latest_deployment"] is not None else 0.0
        log_boost = min(0.2, context["error_log_ratio"] * 0.45)

        predicted_prob = float(
            np.clip(
                0.38 * isolation_norm
                + 0.28 * min(1.0, z_max / 4.5)
                + 0.14 * min(1.0, ewma_dev / 3.0)
                + 0.20 * slope_risk
                + deploy_boost
                + log_boost,
                0.02,
                0.99,
            )
        )

        err_limit = rule.error_rate_threshold_pct if rule else 4.0
        lat_limit = rule.latency_threshold_ms if rule else 650.0
        is_anomaly = bool(
            (iso_flagged and z_max >= 2.1)
            or z_max >= 3.0
            or predicted_prob >= 0.62
            or latest_point.error_rate_pct >= err_limit
            or latest_point.latency_p95_ms >= lat_limit
        )

        if predicted_prob >= 0.82 or latest_point.error_rate_pct >= 8.0:
            severity = "critical"
        elif is_anomaly and predicted_prob >= 0.62:
            severity = "high"
        elif predicted_prob >= 0.44:
            severity = "medium"
        else:
            severity = "normal"

        correlated_dep_id = context["latest_deployment"].id if context["latest_deployment"] else None
        event = AnomalyEvent(
            service=service,
            timestamp=latest_point.timestamp,
            isolation_score=round(isolation_norm, 3),
            z_score_max=round(z_max, 2),
            ewma_deviation=round(ewma_dev, 2),
            is_anomaly=is_anomaly,
            predicted_incident_prob=round(predicted_prob, 3),
            time_to_breach_min=stat_signals["time_to_breach_min"],
            severity=severity,
            top_features_json=json.dumps(stat_signals["top_features"]),
            correlated_deployment_id=correlated_dep_id,
        )
        db.add(event)
        db.commit()
        db.refresh(event)

        if auto_create_incident and is_anomaly and severity in ("high", "critical"):
            if rule and not rule.enabled:
                return event
            if self._is_in_maintenance(db, service):
                return event
            self._ensure_incident_for_anomaly(db, event, stat_signals["top_features"], context)

        return event

    def _is_in_maintenance(self, db: Session, service: str) -> bool:
        now = datetime.now(timezone.utc)
        windows = (
            db.query(MaintenanceWindow)
            .filter(MaintenanceWindow.service.in_([service, "*"]))
            .all()
        )
        for w in windows:
            starts = w.starts_at if w.starts_at.tzinfo else w.starts_at.replace(tzinfo=timezone.utc)
            ends = w.ends_at if w.ends_at.tzinfo else w.ends_at.replace(tzinfo=timezone.utc)
            if starts <= now <= ends:
                return True
        return False

    def _ensure_incident_for_anomaly(
        self,
        db: Session,
        event: AnomalyEvent,
        top_features: list[dict],
        context: dict,
    ) -> None:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=30)
        existing = (
            db.query(Incident)
            .filter(
                Incident.service == event.service,
                Incident.status.in_(["open", "investigating"]),
                Incident.started_at >= cutoff,
            )
            .first()
        )
        if existing:
            existing.anomaly_score = max(existing.anomaly_score, event.predicted_incident_prob)
            db.commit()
            return

        lead_feature = top_features[0]["feature"] if top_features else "multi-metric drift"
        is_predictive = event.time_to_breach_min is not None and event.time_to_breach_min > 0
        prefix = "Predicted Saturation" if is_predictive else "Anomalous Behavior"
        title = f"[{event.service}] {prefix}: {lead_feature} spike"
        summary = (
            f"ML Isolation Forest (score {event.isolation_score:.2f}) and statistical z-score "
            f"({event.z_score_max:.1f}σ) detected abnormal drift on {event.service}. "
            f"Predicted incident probability: {int(event.predicted_incident_prob * 100)}%."
        )
        if event.time_to_breach_min is not None and event.time_to_breach_min > 0:
            summary += f" Estimated time to SLO breach: {event.time_to_breach_min:.1f} min."

        incident = Incident(
            title=title,
            service=event.service,
            severity=event.severity if event.severity in ("critical", "high", "medium", "low") else "high",
            status="open",
            summary=summary,
            predicted=is_predictive,
            anomaly_score=event.predicted_incident_prob,
            assigned_to="sre-oncall@opspilot.ai",
        )
        db.add(incident)
        db.commit()
        db.refresh(incident)

        dispatch_notification(
            db,
            incident_id=incident.id,
            service=event.service,
            channel="slack" if event.severity == "high" else "pagerduty",
            severity=incident.severity,
            title=f"{'PREEMPTIVE ALERT' if is_predictive else 'INCIDENT TRIGGERED'}: {incident.title}",
            message=incident.summary,
        )


ml_engine = AnomalyDetectionEngine()
