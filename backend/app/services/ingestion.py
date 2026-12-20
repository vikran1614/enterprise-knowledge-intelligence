"""Background document ingestion pipeline: Queued -> Parsing -> Embedding -> Indexed/Failed."""

import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.database import SessionLocal
from app.models.document import (
    ChunkTypeEnum,
    Document,
    DocumentChunk,
    DocumentVersion,
    IngestionJob,
    IngestionStatusEnum,
)
from app.models.user import User
from app.services.audit import record_audit_event
from app.services.chunking import chunk_document
from app.services.embeddings import get_embedding_provider
from app.services.parsing.registry import parse_file

logger = get_logger(__name__)


def run_ingestion_job(job_id: uuid.UUID, db: Session | None = None) -> IngestionJob | None:
    """Execute an ingestion job synchronously (called via FastAPI BackgroundTasks or seed script)."""
    owns_session = db is None
    session = db if db is not None else SessionLocal()
    t0 = time.perf_counter()

    try:
        job = session.get(IngestionJob, job_id)
        if not job:
            return None
        doc = session.get(Document, job.document_id)
        version = session.get(DocumentVersion, job.document_version_id) if job.document_version_id else None
        if not doc or not version:
            job.status = IngestionStatusEnum.FAILED
            job.error_message = "Missing document or document version record."
            session.commit()
            return job

        job.started_at = datetime.now(timezone.utc)
        owner = session.get(User, doc.owner_id) if doc.owner_id else None

        last_err: Exception | None = None
        while job.attempts < job.max_attempts:
            job.attempts += 1
            try:
                # Stage 1: Parsing
                job.status = IngestionStatusEnum.PARSING
                doc.status = IngestionStatusEnum.PARSING
                session.commit()

                parsed = parse_file(version.storage_path)
                version.page_count = parsed.page_count
                version.ocr_used = parsed.ocr_used
                version.extracted_text = parsed.full_text

                # Stage 2: Structure-aware chunking
                drafts = chunk_document(parsed)
                if not drafts:
                    raise ValueError("No readable text or tables could be extracted from document.")

                # Stage 3: Dense embeddings
                job.status = IngestionStatusEnum.EMBEDDING
                doc.status = IngestionStatusEnum.EMBEDDING
                session.commit()

                embedder = get_embedding_provider()
                vectors = embedder.embed_texts([d.content for d in drafts])

                # Demote prior version chunks before inserting new latest chunks
                session.execute(
                    update(DocumentChunk)
                    .where(
                        DocumentChunk.document_id == doc.id,
                        DocumentChunk.version != version.version,
                    )
                    .values(is_latest=False)
                )

                # Clear any partial chunks from an earlier failed attempt of this version
                session.query(DocumentChunk).filter(
                    DocumentChunk.document_version_id == version.id
                ).delete()

                for draft, vec in zip(drafts, vectors, strict=False):
                    ctype = ChunkTypeEnum(draft.chunk_type) if draft.chunk_type in {"text", "table", "ocr"} else ChunkTypeEnum.TEXT
                    session.add(
                        DocumentChunk(
                            document_id=doc.id,
                            document_version_id=version.id,
                            version=version.version,
                            chunk_index=draft.chunk_index,
                            page_number=draft.page_number,
                            section_heading=draft.section_heading,
                            chunk_type=ctype,
                            content=draft.content,
                            token_count=draft.token_count,
                            is_latest=True,
                            metadata_json=draft.metadata,
                            embedding=vec,
                        )
                    )

                doc.status = IngestionStatusEnum.INDEXED
                doc.current_version = max(doc.current_version, version.version)
                job.status = IngestionStatusEnum.INDEXED
                job.chunk_count = len(drafts)
                job.error_message = None
                job.completed_at = datetime.now(timezone.utc)
                session.commit()

                elapsed_ms = (time.perf_counter() - t0) * 1000
                record_audit_event(
                    session,
                    action="document_indexed",
                    user=owner,
                    resource_type="document",
                    resource_id=str(doc.id),
                    model_used=embedder.model_name,
                    latency_ms=elapsed_ms,
                    details={
                        "version": version.version,
                        "page_count": version.page_count,
                        "chunk_count": len(drafts),
                        "ocr_used": version.ocr_used,
                        "attempts": job.attempts,
                    },
                )
                return job

            except Exception as exc:
                last_err = exc
                session.rollback()
                job = session.get(IngestionJob, job_id)
                doc = session.get(Document, job.document_id) if job else None
                logger.warning("Ingestion attempt %d failed for job %s: %s", job.attempts if job else -1, job_id, exc)
                if not job or not doc:
                    return None

        job.status = IngestionStatusEnum.FAILED
        job.error_message = str(last_err)
        job.completed_at = datetime.now(timezone.utc)
        doc.status = IngestionStatusEnum.FAILED
        session.commit()
        record_audit_event(
            session,
            action="document_index_failed",
            user=owner,
            resource_type="document",
            resource_id=str(doc.id),
            status="error",
            details={"error": str(last_err), "attempts": job.attempts},
        )
        return job
    finally:
        if owns_session:
            session.close()
