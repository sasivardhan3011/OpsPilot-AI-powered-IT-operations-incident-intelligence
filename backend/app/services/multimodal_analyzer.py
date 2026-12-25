from __future__ import annotations

import base64
import json
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import MetricPoint, MultimodalAnalysis
from app.schemas import MultimodalAnalyzeResponse
from app.services.gemini_client import generate_multimodal_json, is_gemini_configured

_MULTIMODAL_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "detected_service": {"type": "STRING"},
        "error_category": {"type": "STRING"},
        "severity": {"type": "STRING", "enum": ["critical", "high", "medium", "low"]},
        "root_cause_hypothesis": {"type": "STRING"},
        "key_signals": {"type": "ARRAY", "items": {"type": "STRING"}},
        "recommended_commands": {"type": "ARRAY", "items": {"type": "STRING"}},
        "confidence": {"type": "NUMBER"},
    },
    "required": [
        "detected_service",
        "error_category",
        "severity",
        "root_cause_hypothesis",
        "key_signals",
        "recommended_commands",
        "confidence",
    ],
}


def _heuristic_analyze(raw_text: str, filename: str, services: list[str]) -> dict[str, Any]:
    lower = f"{filename} {raw_text}".lower()
    detected = next((s for s in services if s.lower() in lower), "checkout-api")

    if any(k in lower for k in ["oom", "outofmemory", "heap", "gc pause", "memory"]):
        return {
            "detected_service": detected,
            "error_category": "memory_exhaustion",
            "severity": "critical",
            "root_cause_hypothesis": "Container/JVM heap memory exhaustion or unbounded cache growth causing OOMKill risk.",
            "key_signals": ["Memory/heap saturation pattern detected", "GC pressure or OOM keyword present"],
            "recommended_commands": [
                f"kubectl top pods -l app={detected} -n prod",
                f"kubectl describe pod -l app={detected} -n prod | grep -A5 -i oom",
                f"kubectl rollout undo deployment/{detected} -n prod",
            ],
            "confidence": 0.78,
        }
    if any(k in lower for k in ["hikari", "pool", "postgres", "connection", "503", "deadlock"]):
        return {
            "detected_service": detected,
            "error_category": "database_pool_exhaustion",
            "severity": "critical",
            "root_cause_hypothesis": "Database connection pool saturation or lock contention blocking incoming requests.",
            "key_signals": ["Connection pool timeout / exhaustion signal", "Elevated downstream 503 or latency risk"],
            "recommended_commands": [
                "psql -c \"SELECT pid, state, query_start, query FROM pg_stat_activity WHERE state != 'idle';\"",
                f"kubectl rollout restart deployment/{detected} -n prod",
            ],
            "confidence": 0.8,
        }
    if any(k in lower for k in ["jwt", "401", "403", "token", "canary", "nullpointer", "500"]):
        return {
            "detected_service": detected,
            "error_category": "deployment_regression",
            "severity": "high",
            "root_cause_hypothesis": "Application exception or token/schema mismatch likely introduced by a recent deployment.",
            "key_signals": ["HTTP 5xx or runtime exception detected", "Auth/canary regression indicator present"],
            "recommended_commands": [
                f"kubectl rollout history deployment/{detected} -n prod",
                f"kubectl rollout undo deployment/{detected} -n prod",
            ],
            "confidence": 0.74,
        }
    if any(k in lower for k in ["kafka", "lag", "rebalance", "queue", "consumer", "timeout"]):
        return {
            "detected_service": detected,
            "error_category": "messaging_or_latency",
            "severity": "high",
            "root_cause_hypothesis": "Queue backlog, consumer rebalance storm, or upstream RPC deadline timeout.",
            "key_signals": ["Timeout or consumer lag keywords detected"],
            "recommended_commands": [
                f"kubectl logs -l app={detected} -n prod --tail=120",
                f"kubectl scale deployment/{detected} --replicas=6 -n prod",
            ],
            "confidence": 0.72,
        }

    return {
        "detected_service": detected,
        "error_category": "general_runtime_anomaly",
        "severity": "medium",
        "root_cause_hypothesis": (
            "Error artifact ingested. Add GEMINI_API_KEY in .env for deep multimodal screenshot "
            "and stack-trace reasoning."
        ),
        "key_signals": [f"Artifact: {filename or 'pasted-log-snippet'}", f"Text length: {len(raw_text)} chars"],
        "recommended_commands": [
            f"kubectl get pods -l app={detected} -n prod",
            f"kubectl logs -l app={detected} -n prod --tail=100",
        ],
        "confidence": 0.58,
    }


def analyze_multimodal_artifact(
    db: Session,
    *,
    raw_text: str = "",
    image_bytes: bytes | None = None,
    image_mime_type: str | None = None,
    filename: str = "",
    created_by: str = "sre",
) -> MultimodalAnalyzeResponse:
    services = sorted([r[0] for r in db.query(MetricPoint.service).distinct().all()])
    mode = "heuristic_fallback"
    parsed: dict[str, Any] | None = None

    if is_gemini_configured():
        img_b64 = base64.b64encode(image_bytes).decode("ascii") if image_bytes else None
        prompt = (
            f"Known microservices in this platform: {', '.join(services) or 'checkout-api, auth-gateway, order-worker, postgres-primary, recommendation-ml'}.\n"
            f"Filename: {filename or 'none'}\n"
            f"Log / Trace / Context Text:\n{raw_text[:8000] if raw_text else '(inspect the attached screenshot)'}\n\n"
            "Analyze the attached error screenshot and/or log trace and extract a structured SRE triage diagnosis."
        )
        parsed = generate_multimodal_json(
            (
                "You are OpsPilot Multimodal Triage AI. Inspect dashboard screenshots, terminal errors, "
                "Kubernetes pod descriptions, or stack traces and return structured root-cause diagnosis "
                "with actionable kubectl/shell remediation commands."
            ),
            prompt,
            _MULTIMODAL_SCHEMA,
            image_base64=img_b64,
            image_mime_type=image_mime_type if img_b64 else None,
            temperature=0.1,
        )
        if parsed:
            mode = "gemini_multimodal"

    if not parsed:
        parsed = _heuristic_analyze(raw_text, filename, services)

    confidence = round(min(1.0, max(0.0, float(parsed.get("confidence", 0.72)))), 2)
    severity = parsed.get("severity", "high")
    if severity not in ("critical", "high", "medium", "low"):
        severity = "high"

    record = MultimodalAnalysis(
        filename=filename[:250],
        detected_service=str(parsed.get("detected_service", "unknown"))[:100],
        error_category=str(parsed.get("error_category", "runtime_error"))[:80],
        severity=severity,
        confidence=confidence,
        mode=mode,
        result_json=json.dumps(parsed),
        created_by=created_by,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    return MultimodalAnalyzeResponse(
        id=record.id,
        mode=mode,
        detected_service=record.detected_service,
        error_category=record.error_category,
        severity=severity,  # type: ignore[arg-type]
        root_cause_hypothesis=str(parsed.get("root_cause_hypothesis", "")),
        key_signals=[str(s) for s in parsed.get("key_signals", [])[:6]],
        recommended_commands=[str(c) for c in parsed.get("recommended_commands", [])[:5]],
        confidence=confidence,
        created_at=record.created_at,
    )


def list_recent_multimodal_analyses(db: Session, limit: int = 10) -> list[MultimodalAnalyzeResponse]:
    rows = (
        db.query(MultimodalAnalysis)
        .order_by(MultimodalAnalysis.created_at.desc(), MultimodalAnalysis.id.desc())
        .limit(limit)
        .all()
    )
    out: list[MultimodalAnalyzeResponse] = []
    for r in rows:
        parsed = json.loads(r.result_json or "{}")
        out.append(
            MultimodalAnalyzeResponse(
                id=r.id,
                mode=r.mode,
                detected_service=r.detected_service,
                error_category=r.error_category,
                severity=r.severity if r.severity in ("critical", "high", "medium", "low") else "high",  # type: ignore[arg-type]
                root_cause_hypothesis=str(parsed.get("root_cause_hypothesis", "")),
                key_signals=[str(s) for s in parsed.get("key_signals", [])],
                recommended_commands=[str(c) for c in parsed.get("recommended_commands", [])],
                confidence=r.confidence,
                created_at=r.created_at,
            )
        )
    return out
