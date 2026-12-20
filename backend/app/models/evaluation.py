"""EvaluationRun and EvaluationResult ORM models for benchmark & ablation tracking."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.user import utcnow


class EvaluationRun(Base):
    """Stores summary metrics for a full ablation evaluation execution."""

    __tablename__ = "evaluation_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    config_name: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    retrieval_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    rbac_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    verification_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    total_queries: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    precision_at_k: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    recall_at_k: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    mrr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    answer_faithfulness: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    citation_accuracy: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    unauthorized_block_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    leak_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    answer_completeness: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    latency_p50_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    latency_p95_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    stage_latencies: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    results: Mapped[list["EvaluationResult"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class EvaluationResult(Base):
    """Per-query measured outcome within an EvaluationRun."""

    __tablename__ = "evaluation_results"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("evaluation_runs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    query_id: Mapped[str] = mapped_column(String(64), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    user_role: Mapped[str] = mapped_column(String(32), nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="general", nullable=False)
    should_be_blocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    was_blocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    leaked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    precision_at_k: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    recall_at_k: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    reciprocal_rank: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    faithfulness: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    citation_accuracy: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    completeness: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    answer_preview: Mapped[str | None] = mapped_column(Text, nullable=True)
    ground_truth_doc: Mapped[str | None] = mapped_column(String(255), nullable=True)
    retrieved_docs: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)

    run: Mapped["EvaluationRun"] = relationship(back_populates="results")
