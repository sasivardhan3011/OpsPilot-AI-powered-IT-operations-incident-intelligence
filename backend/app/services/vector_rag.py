from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Incident, IncidentMemory, Runbook, RunbookEmbedding
from app.schemas import HybridMatchOut, RagStatusOut, StructuredRCAReport
from app.services.gemini_client import embed_text, is_gemini_configured


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def _runbook_text(rb: Runbook) -> str:
    return f"{rb.service} {rb.category} {rb.title} {rb.symptoms} {rb.root_cause_pattern} {rb.tags}"


def _cosine_vec(a: list[float], b: list[float]) -> float:
    va = np.asarray(a, dtype=float)
    vb = np.asarray(b, dtype=float)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom < 1e-12:
        return 0.0
    return float(max(0.0, np.dot(va, vb) / denom))


def index_runbook_embedding(db: Session, rb: Runbook) -> bool:
    """Compute and cache Gemini semantic embedding for a single runbook."""
    if not is_gemini_configured():
        return False
    text = _runbook_text(rb)
    chash = _content_hash(text)
    existing = db.query(RunbookEmbedding).filter(RunbookEmbedding.runbook_id == rb.id).first()
    if existing and existing.content_hash == chash:
        return True

    vec = embed_text(text)
    if not vec:
        return False

    model_name = get_settings().GEMINI_EMBEDDING_MODEL
    if existing:
        existing.model_name = model_name
        existing.embedding_json = json.dumps(vec)
        existing.content_hash = chash
        existing.updated_at = datetime.now(timezone.utc)
    else:
        db.add(
            RunbookEmbedding(
                runbook_id=rb.id,
                model_name=model_name,
                embedding_json=json.dumps(vec),
                content_hash=chash,
            )
        )
    db.commit()
    return True


def record_incident_memory(db: Session, incident: Incident) -> IncidentMemory:
    """Persist a resolved incident into OpsPilot's searchable Incident Memory (+ Gemini embedding if live)."""
    lesson = incident.summary
    steps: list[str] = []
    if incident.rca_report_json and incident.rca_report_json != "{}":
        try:
            rca = StructuredRCAReport.model_validate_json(incident.rca_report_json)
            lesson = f"{rca.root_cause} — {rca.executive_summary}"
            steps = [f"{fix.title}: {fix.command_or_action}" for fix in rca.recommended_fixes[:4]]
        except Exception:
            pass

    full_text = f"{incident.service} {incident.title} {lesson} {' '.join(steps)}"
    vec = embed_text(full_text) if is_gemini_configured() else None
    model_name = get_settings().GEMINI_EMBEDDING_MODEL if vec else "tfidf_fallback"

    existing = db.query(IncidentMemory).filter(IncidentMemory.incident_id == incident.id).first()
    if existing:
        existing.title = incident.title
        existing.lesson_summary = lesson
        existing.resolution_steps_json = json.dumps(steps)
        if vec:
            existing.model_name = model_name
            existing.embedding_json = json.dumps(vec)
        db.commit()
        db.refresh(existing)
        return existing

    mem = IncidentMemory(
        incident_id=incident.id,
        service=incident.service,
        title=incident.title,
        lesson_summary=lesson,
        resolution_steps_json=json.dumps(steps),
        model_name=model_name,
        embedding_json=json.dumps(vec) if vec else "",
    )
    db.add(mem)
    db.commit()
    db.refresh(mem)
    return mem


def reindex_all_knowledge(db: Session) -> dict:
    runbooks = db.query(Runbook).all()
    resolved_incidents = db.query(Incident).filter(Incident.status == "resolved").all()

    rb_embedded = 0
    for rb in runbooks:
        if index_runbook_embedding(db, rb):
            rb_embedded += 1

    mem_embedded = 0
    for inc in resolved_incidents:
        mem = record_incident_memory(db, inc)
        if mem.embedding_json:
            mem_embedded += 1

    return {
        "gemini_live": is_gemini_configured(),
        "runbooks_total": len(runbooks),
        "runbooks_embedded": rb_embedded,
        "incident_memories_synced": len(resolved_incidents),
        "incident_memories_embedded": mem_embedded,
        "status": get_rag_status(db).model_dump(),
    }


def get_rag_status(db: Session) -> RagStatusOut:
    rb_total = db.query(Runbook).count()
    rb_emb = db.query(RunbookEmbedding).count()
    mem_total = db.query(IncidentMemory).count()
    mem_emb = db.query(IncidentMemory).filter(IncidentMemory.embedding_json != "").count()
    return RagStatusOut(
        runbooks_total=rb_total,
        runbooks_embedded=rb_emb,
        incident_memories_total=mem_total,
        incident_memories_embedded=mem_emb,
        embedding_model=get_settings().GEMINI_EMBEDDING_MODEL,
        semantic_active=is_gemini_configured() and (rb_emb > 0 or mem_emb > 0),
    )


def hybrid_search_knowledge(
    db: Session,
    query_text: str,
    service: str | None = None,
    top_k: int = 5,
) -> list[HybridMatchOut]:
    """Hybrid search across Runbooks & IncidentMemory using Gemini embeddings + TF-IDF cosine similarity."""
    runbooks = db.query(Runbook).all()
    memories = db.query(IncidentMemory).all()
    docs: list[dict] = []

    emb_map = {
        e.runbook_id: json.loads(e.embedding_json)
        for e in db.query(RunbookEmbedding).all()
        if e.embedding_json
    }

    for rb in runbooks:
        docs.append(
            {
                "source": "runbook",
                "source_id": rb.id,
                "title": rb.title,
                "service": rb.service,
                "summary": rb.root_cause_pattern[:180],
                "text": _runbook_text(rb),
                "embedding": emb_map.get(rb.id),
            }
        )
    for m in memories:
        vec = json.loads(m.embedding_json) if m.embedding_json else None
        docs.append(
            {
                "source": "incident_memory",
                "source_id": m.incident_id,
                "title": m.title,
                "service": m.service,
                "summary": m.lesson_summary[:180],
                "text": f"{m.service} {m.title} {m.lesson_summary}",
                "embedding": vec,
            }
        )

    if not docs:
        return []

    vectorizer = TfidfVectorizer(stop_words="english")
    matrix = vectorizer.fit_transform([d["text"] for d in docs] + [query_text])
    lex_scores = cosine_similarity(matrix[-1], matrix[:-1]).flatten()

    query_vec = embed_text(query_text) if is_gemini_configured() and any(d["embedding"] for d in docs) else None

    matches: list[HybridMatchOut] = []
    for idx, d in enumerate(docs):
        lex = float(lex_scores[idx])
        sem = _cosine_vec(query_vec, d["embedding"]) if (query_vec and d["embedding"]) else 0.0
        if query_vec and d["embedding"]:
            combined = 0.65 * sem + 0.35 * lex
        else:
            combined = lex
        if service and d["service"] == service:
            combined += 0.18
        elif d["service"] == "global":
            combined += 0.05

        matches.append(
            HybridMatchOut(
                source=d["source"],
                source_id=d["source_id"],
                title=d["title"],
                service=d["service"],
                summary=d["summary"],
                score=round(min(0.99, combined), 3),
                semantic_score=round(sem, 3),
                lexical_score=round(lex, 3),
            )
        )

    matches.sort(key=lambda x: x.score, reverse=True)
    return matches[:top_k]
