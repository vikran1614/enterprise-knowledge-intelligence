"""Pre-retrieval RBAC-enforced hybrid retrieval engine (Dense + BM25 + RRF + Cross-Encoder).

Supports four retrieval modes for interactive use and ablation benchmarking:
- dense_only: pgvector cosine similarity (HNSW)
- bm25_only: PostgreSQL full-text search (tsvector GIN + ts_rank_cd)
- hybrid: Reciprocal Rank Fusion over dense top-K + BM25 top-K
- hybrid_rerank: RRF followed by cross-encoder reranking (default production mode)
"""

import re
import time
import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.rbac import build_document_access_filter
from app.models.document import Document, DocumentChunk, IngestionStatusEnum
from app.models.user import User
from app.services.embeddings import get_embedding_provider
from app.services.reranker import get_reranker

settings = get_settings()

_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "to", "of", "and",
    "or", "in", "on", "for", "with", "at", "by", "from", "what", "when", "where",
    "who", "how", "why", "does", "do", "did", "can", "could", "should", "would",
    "about", "tell", "me", "give", "show", "please", "this", "that", "these", "those",
    "our", "their", "my", "we", "you", "your", "it", "its", "as", "into", "if",
}
_WORD_RE = re.compile(r"[a-zA-Z0-9]+")


@dataclass
class RetrievedChunk:
    """Single chunk returned by the retrieval pipeline with scores and provenance."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    doc_title: str
    filename: str
    department: str
    sensitivity: str
    version: int
    page_number: int
    section_heading: str | None
    chunk_type: str
    content: str
    dense_score: float = 0.0
    bm25_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float = 0.0
    final_score: float = 0.0


@dataclass
class RetrievalResponse:
    """Full output of a retrieval call including RBAC block metrics and stage timings."""

    chunks: list[RetrievedChunk] = field(default_factory=list)
    mode: str = "hybrid_rerank"
    rbac_enforced: bool = True
    blocked_count: int = 0
    stage_latencies_ms: dict[str, float] = field(default_factory=dict)
    reranker_model: str | None = None
    embedding_model: str | None = None


def _build_tsquery_string(query: str) -> str:
    """Build an OR-combined sanitized tsquery string for strong lexical recall."""
    tokens = [t.lower() for t in _WORD_RE.findall(query) if len(t) >= 2]
    filtered = [t for t in tokens if t not in _STOPWORDS]
    use_tokens = filtered or tokens
    unique_tokens = list(dict.fromkeys(use_tokens))[:16]
    if not unique_tokens:
        return ""
    return " | ".join(f"{t}:*" for t in unique_tokens)


def _row_to_chunk(row) -> RetrievedChunk:
    chunk, doc = row[0], row[1]
    return RetrievedChunk(
        chunk_id=chunk.id,
        document_id=doc.id,
        doc_title=doc.title,
        filename=doc.filename,
        department=doc.department.value if hasattr(doc.department, "value") else str(doc.department),
        sensitivity=doc.sensitivity.value if hasattr(doc.sensitivity, "value") else str(doc.sensitivity),
        version=chunk.version,
        page_number=chunk.page_number,
        section_heading=chunk.section_heading,
        chunk_type=chunk.chunk_type.value if hasattr(chunk.chunk_type, "value") else str(chunk.chunk_type),
        content=chunk.content,
    )


def _dense_search(
    db: Session,
    query_vec: list[float],
    user: User,
    top_k: int,
    *,
    enforce_rbac: bool,
    doc_ids: list[uuid.UUID] | None = None,
) -> list[RetrievedChunk]:
    distance = DocumentChunk.embedding.cosine_distance(query_vec)
    stmt = (
        select(DocumentChunk, Document, (1.0 - distance).label("sim"))
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(
            DocumentChunk.is_latest.is_(True),
            DocumentChunk.embedding.isnot(None),
            Document.status == IngestionStatusEnum.INDEXED,
        )
    )
    if enforce_rbac:
        # CRITICAL: Pre-retrieval RBAC filter inside the SQL WHERE clause
        stmt = stmt.where(build_document_access_filter(user))
    if doc_ids:
        stmt = stmt.where(Document.id.in_(doc_ids))
    stmt = stmt.order_by(distance.asc()).limit(top_k)

    results: list[RetrievedChunk] = []
    for row in db.execute(stmt).all():
        rc = _row_to_chunk(row)
        rc.dense_score = float(row[2] or 0.0)
        rc.final_score = rc.dense_score
        results.append(rc)
    return results


def _bm25_search(
    db: Session,
    query: str,
    user: User,
    top_k: int,
    *,
    enforce_rbac: bool,
    doc_ids: list[uuid.UUID] | None = None,
) -> list[RetrievedChunk]:
    tsq_str = _build_tsquery_string(query)
    if not tsq_str:
        return []
    ts_query = func.to_tsquery("english", tsq_str)
    rank = func.ts_rank_cd(DocumentChunk.search_vector, ts_query)
    stmt = (
        select(DocumentChunk, Document, rank.label("bm25"))
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(
            DocumentChunk.is_latest.is_(True),
            DocumentChunk.search_vector.op("@@")(ts_query),
            Document.status == IngestionStatusEnum.INDEXED,
        )
    )
    if enforce_rbac:
        # CRITICAL: Pre-retrieval RBAC filter inside the SQL WHERE clause
        stmt = stmt.where(build_document_access_filter(user))
    if doc_ids:
        stmt = stmt.where(Document.id.in_(doc_ids))
    stmt = stmt.order_by(rank.desc()).limit(top_k)

    results: list[RetrievedChunk] = []
    for row in db.execute(stmt).all():
        rc = _row_to_chunk(row)
        rc.bm25_score = float(row[2] or 0.0)
        rc.final_score = rc.bm25_score
        results.append(rc)
    return results


def _count_blocked_candidates(db: Session, query: str, user: User) -> int:
    """Count how many matching indexed chunks exist that this user is NOT permitted to access.

    Only returns an integer count for audit observability — never exposes any content or metadata.
    """
    tsq_str = _build_tsquery_string(query)
    if not tsq_str:
        return 0
    ts_query = func.to_tsquery("english", tsq_str)
    total_matches = (
        db.scalar(
            select(func.count(DocumentChunk.id))
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(
                DocumentChunk.is_latest.is_(True),
                Document.status == IngestionStatusEnum.INDEXED,
                DocumentChunk.search_vector.op("@@")(ts_query),
            )
        )
        or 0
    )
    allowed_matches = (
        db.scalar(
            select(func.count(DocumentChunk.id))
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(
                DocumentChunk.is_latest.is_(True),
                Document.status == IngestionStatusEnum.INDEXED,
                DocumentChunk.search_vector.op("@@")(ts_query),
                build_document_access_filter(user),
            )
        )
        or 0
    )
    return max(0, int(total_matches) - int(allowed_matches))


def reciprocal_rank_fusion(
    dense_results: list[RetrievedChunk],
    bm25_results: list[RetrievedChunk],
    *,
    rrf_k: int = 60,
    top_n: int = 20,
) -> list[RetrievedChunk]:
    """Fuse dense and BM25 ranked lists via Reciprocal Rank Fusion (RRF)."""
    by_id: dict[uuid.UUID, RetrievedChunk] = {}

    for rank, item in enumerate(dense_results, start=1):
        entry = by_id.get(item.chunk_id, item)
        entry.dense_score = item.dense_score
        entry.rrf_score += 1.0 / (rrf_k + rank)
        by_id[item.chunk_id] = entry

    for rank, item in enumerate(bm25_results, start=1):
        entry = by_id.get(item.chunk_id, item)
        entry.bm25_score = item.bm25_score
        entry.rrf_score += 1.0 / (rrf_k + rank)
        by_id[item.chunk_id] = entry

    fused = sorted(by_id.values(), key=lambda c: c.rrf_score, reverse=True)[:top_n]
    for item in fused:
        item.final_score = item.rrf_score
    return fused


def retrieve(
    db: Session,
    query: str,
    user: User,
    *,
    mode: str | None = None,
    top_k: int | None = None,
    enforce_rbac: bool = True,
    doc_ids: list[uuid.UUID] | None = None,
    count_blocked: bool = True,
) -> RetrievalResponse:
    """Execute the configured retrieval pipeline with strict pre-retrieval RBAC."""
    active_mode = (mode or settings.DEFAULT_RETRIEVAL_MODE).lower()
    final_k = top_k or settings.RERANK_TOP_K
    timings: dict[str, float] = {}
    t_total = time.perf_counter()

    embedder = get_embedding_provider()
    reranker_model_name: str | None = None
    dense_hits: list[RetrievedChunk] = []
    bm25_hits: list[RetrievedChunk] = []

    if active_mode in {"dense_only", "hybrid", "hybrid_rerank"}:
        t0 = time.perf_counter()
        q_vec = embedder.embed_query(query)
        timings["embed_ms"] = round((time.perf_counter() - t0) * 1000, 2)

        t1 = time.perf_counter()
        dense_hits = _dense_search(
            db,
            q_vec,
            user,
            settings.DENSE_TOP_K,
            enforce_rbac=enforce_rbac,
            doc_ids=doc_ids,
        )
        timings["dense_ms"] = round((time.perf_counter() - t1) * 1000, 2)

    if active_mode in {"bm25_only", "hybrid", "hybrid_rerank"}:
        t2 = time.perf_counter()
        bm25_hits = _bm25_search(
            db,
            query,
            user,
            settings.BM25_TOP_K,
            enforce_rbac=enforce_rbac,
            doc_ids=doc_ids,
        )
        timings["bm25_ms"] = round((time.perf_counter() - t2) * 1000, 2)

    if active_mode == "dense_only":
        candidates = dense_hits[:final_k]
    elif active_mode == "bm25_only":
        candidates = bm25_hits[:final_k]
    elif active_mode == "hybrid":
        t3 = time.perf_counter()
        candidates = reciprocal_rank_fusion(dense_hits, bm25_hits, rrf_k=settings.RRF_K, top_n=final_k)
        timings["fusion_ms"] = round((time.perf_counter() - t3) * 1000, 2)
    else:
        # hybrid_rerank
        t3 = time.perf_counter()
        fused = reciprocal_rank_fusion(dense_hits, bm25_hits, rrf_k=settings.RRF_K, top_n=max(final_k * 3, 18))
        timings["fusion_ms"] = round((time.perf_counter() - t3) * 1000, 2)

        t4 = time.perf_counter()
        if fused:
            reranker = get_reranker()
            reranker_model_name = reranker.model_name
            scores = reranker.score_pairs(query, [c.content for c in fused])
            for c, s in zip(fused, scores, strict=False):
                c.rerank_score = float(s)
                c.final_score = float(s)
            fused.sort(key=lambda c: c.rerank_score, reverse=True)
        candidates = fused[:final_k]
        timings["rerank_ms"] = round((time.perf_counter() - t4) * 1000, 2)

    blocked = _count_blocked_candidates(db, query, user) if (enforce_rbac and count_blocked) else 0
    timings["total_ms"] = round((time.perf_counter() - t_total) * 1000, 2)

    # Touch pg_catalog? No extra leakage. Return clean response.
    _ = text  # keep import clean if needed
    return RetrievalResponse(
        chunks=candidates,
        mode=active_mode,
        rbac_enforced=enforce_rbac,
        blocked_count=blocked,
        stage_latencies_ms=timings,
        reranker_model=reranker_model_name,
        embedding_model=embedder.model_name,
    )
