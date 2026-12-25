from __future__ import annotations

import json
import time
from typing import Any

import httpx

from app.core.config import get_settings

_FALLBACK_MODELS = ("gemini-3.5-flash-lite", "gemini-flash-lite-latest")


def is_gemini_configured() -> bool:
    return bool(get_settings().GEMINI_API_KEY.strip())


def _headers() -> dict[str, str]:
    settings = get_settings()
    return {
        "Content-Type": "application/json",
        "x-goog-api-key": settings.GEMINI_API_KEY.strip(),
    }


def _model_url(model: str, action: str = "generateContent") -> str:
    settings = get_settings()
    base = settings.GEMINI_BASE_URL.rstrip("/")
    clean_model = model if model.startswith("models/") else f"models/{model}"
    return f"{base}/{clean_model}:{action}"


def _candidate_models() -> list[str]:
    primary = get_settings().GEMINI_MODEL.strip()
    ordered = [primary] if primary else []
    for fb in _FALLBACK_MODELS:
        if fb not in ordered:
            ordered.append(fb)
    return ordered


def _post_generate_with_fallback(payload: dict[str, Any], timeout: float) -> tuple[dict[str, Any] | None, str | None]:
    for model in _candidate_models():
        try:
            resp = httpx.post(
                _model_url(model, "generateContent"),
                headers=_headers(),
                json=payload,
                timeout=timeout,
            )
            if resp.status_code in (404, 429, 500, 503):
                continue
            resp.raise_for_status()
            return resp.json(), model
        except Exception:
            continue
    return None, None


def generate_text(
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float = 0.2,
    timeout: float = 20.0,
) -> str | None:
    """Call Google Gemini generateContent with automatic fallback on transient load errors."""
    if not is_gemini_configured():
        return None
    payload: dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": temperature},
    }
    data, _ = _post_generate_with_fallback(payload, timeout=timeout)
    if not data:
        return None
    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    return text or None


def generate_structured_json(
    system_prompt: str,
    user_prompt: str,
    response_schema: dict[str, Any],
    *,
    temperature: float = 0.1,
    timeout: float = 25.0,
) -> dict[str, Any] | None:
    """Call Google Gemini generateContent with native JSON schema enforcement."""
    if not is_gemini_configured():
        return None
    payload: dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": temperature,
            "responseMimeType": "application/json",
            "responseSchema": response_schema,
        },
    }
    data, _ = _post_generate_with_fallback(payload, timeout=timeout)
    if not data:
        return None
    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    raw_text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    if not raw_text:
        return None
    try:
        return json.loads(raw_text)
    except json.JSONDecodeError:
        return None


def generate_multimodal_json(
    system_prompt: str,
    text_prompt: str,
    response_schema: dict[str, Any],
    *,
    image_base64: str | None = None,
    image_mime_type: str | None = None,
    temperature: float = 0.1,
    timeout: float = 30.0,
) -> dict[str, Any] | None:
    """Call Google Gemini generateContent with optional inline image + structured JSON output."""
    if not is_gemini_configured():
        return None
    parts: list[dict[str, Any]] = []
    if image_base64 and image_mime_type:
        parts.append(
            {
                "inlineData": {
                    "mimeType": image_mime_type,
                    "data": image_base64,
                }
            }
        )
    parts.append({"text": text_prompt})

    payload: dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": temperature,
            "responseMimeType": "application/json",
            "responseSchema": response_schema,
        },
    }
    data, _ = _post_generate_with_fallback(payload, timeout=timeout)
    if not data:
        return None
    out_parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    raw_text = "".join(p.get("text", "") for p in out_parts if isinstance(p, dict)).strip()
    if not raw_text:
        return None
    try:
        return json.loads(raw_text)
    except json.JSONDecodeError:
        return None


def embed_text(text: str, *, output_dimensionality: int = 768, timeout: float = 12.0) -> list[float] | None:
    """Generate a semantic vector embedding via Gemini Embedding API."""
    if not is_gemini_configured():
        return None
    settings = get_settings()
    payload: dict[str, Any] = {
        "content": {"parts": [{"text": text[:6000]}]},
        "outputDimensionality": output_dimensionality,
    }
    try:
        resp = httpx.post(
            _model_url(settings.GEMINI_EMBEDDING_MODEL, "embedContent"),
            headers=_headers(),
            json=payload,
            timeout=timeout,
        )
        resp.raise_for_status()
        values = resp.json().get("embedding", {}).get("values")
        if isinstance(values, list) and values:
            return [float(v) for v in values]
        return None
    except Exception:
        return None


def get_ai_status() -> dict[str, Any]:
    settings = get_settings()
    configured = is_gemini_configured()
    return {
        "provider": "google_gemini",
        "configured": configured,
        "mode": "gemini_live" if configured else "offline_deterministic_fallback",
        "model": settings.GEMINI_MODEL,
        "embedding_model": settings.GEMINI_EMBEDDING_MODEL,
    }


def test_gemini_connection() -> dict[str, Any]:
    if not is_gemini_configured():
        return {
            "ok": False,
            "provider": "google_gemini",
            "model": get_settings().GEMINI_MODEL,
            "latency_ms": None,
            "detail": "GEMINI_API_KEY is not set in .env (running in offline fallback mode).",
        }
    t0 = time.perf_counter()
    data, used_model = _post_generate_with_fallback(
        {
            "contents": [{"role": "user", "parts": [{"text": "Reply with exactly: OK"}]}],
            "generationConfig": {"temperature": 0.0, "maxOutputTokens": 10},
        },
        timeout=12.0,
    )
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    if data and used_model:
        return {
            "ok": True,
            "provider": "google_gemini",
            "model": used_model,
            "latency_ms": elapsed_ms,
            "detail": f"Gemini API connected and responded via {used_model}.",
        }
    return {
        "ok": False,
        "provider": "google_gemini",
        "model": get_settings().GEMINI_MODEL,
        "latency_ms": elapsed_ms,
        "detail": "Could not reach Gemini API across configured and fallback models.",
    }
