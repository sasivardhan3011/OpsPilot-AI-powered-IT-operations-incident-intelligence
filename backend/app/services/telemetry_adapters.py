from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from prometheus_client import Counter, Gauge, generate_latest, CONTENT_TYPE_LATEST

from app.schemas import LogIngest

INGESTED_METRICS_TOTAL = Counter(
    "opspilot_ingested_metrics_total",
    "Total metric points ingested by OpsPilot",
    ["service"],
)
INGESTED_LOGS_TOTAL = Counter(
    "opspilot_ingested_logs_total",
    "Total logs ingested via OTel/Loki endpoints",
    ["service", "level"],
)
ANOMALY_PROBABILITY_GAUGE = Gauge(
    "opspilot_predicted_incident_probability",
    "Latest ML predicted incident probability per service",
    ["service"],
)
ACTIVE_INCIDENTS_GAUGE = Gauge(
    "opspilot_active_incidents",
    "Current count of open or investigating incidents",
)


def parse_otlp_logs_payload(payload: dict[str, Any]) -> list[LogIngest]:
    """Parse OpenTelemetry OTLP/HTTP JSON log payloads into OpsPilot LogIngest records."""
    parsed: list[LogIngest] = []
    resource_logs = payload.get("resourceLogs", [])
    for rl in resource_logs:
        service_name = "unknown-service"
        for attr in rl.get("resource", {}).get("attributes", []):
            if attr.get("key") == "service.name":
                service_name = attr.get("value", {}).get("stringValue", service_name)
        for sl in rl.get("scopeLogs", []):
            for rec in sl.get("logRecords", []):
                sev = str(rec.get("severityText", "INFO")).upper()
                if sev not in ("INFO", "WARN", "ERROR", "CRITICAL"):
                    sev = "WARN" if "WARN" in sev else ("ERROR" if "ERR" in sev else "INFO")
                body = rec.get("body", {})
                msg = body.get("stringValue") if isinstance(body, dict) else str(body)
                ts_nano = rec.get("timeUnixNano")
                ts = (
                    datetime.fromtimestamp(int(ts_nano) / 1e9, tz=timezone.utc)
                    if ts_nano
                    else datetime.now(timezone.utc)
                )
                parsed.append(
                    LogIngest(
                        service=service_name,
                        timestamp=ts,
                        level=sev,  # type: ignore[arg-type]
                        message=msg or "OTel log record",
                        trace_id=rec.get("traceId", ""),
                        span_id=rec.get("spanId", ""),
                        source="otel",
                        attributes={"raw_attrs": rec.get("attributes", [])},
                    )
                )
    return parsed


def parse_loki_push_payload(payload: dict[str, Any]) -> list[LogIngest]:
    """Parse Loki /loki/api/v1/push streams JSON payloads into OpsPilot LogIngest records."""
    parsed: list[LogIngest] = []
    for stream in payload.get("streams", []):
        labels = stream.get("stream", {})
        service = labels.get("service") or labels.get("app") or "unknown-service"
        level = str(labels.get("level", "INFO")).upper()
        if level not in ("INFO", "WARN", "ERROR", "CRITICAL"):
            level = "INFO"
        for entry in stream.get("values", []):
            if not isinstance(entry, list) or len(entry) < 2:
                continue
            ts_ns, line = entry[0], entry[1]
            ts = datetime.fromtimestamp(int(ts_ns) / 1e9, tz=timezone.utc)
            parsed.append(
                LogIngest(
                    service=service,
                    timestamp=ts,
                    level=level,  # type: ignore[arg-type]
                    message=str(line),
                    source="loki",
                    attributes=labels,
                )
            )
    return parsed


def export_prometheus_metrics() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST
