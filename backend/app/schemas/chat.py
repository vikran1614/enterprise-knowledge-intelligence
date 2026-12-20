"""Chat, citation, and evidence verification Pydantic schemas."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ChatAskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    conversation_id: uuid.UUID | None = None
    retrieval_mode: Literal["dense_only", "bm25_only", "hybrid", "hybrid_rerank"] = "hybrid_rerank"
    top_k: int = Field(default=6, ge=1, le=15)
    verify_evidence: bool = True
    document_ids: list[uuid.UUID] | None = None


class CitationOut(BaseModel):
    citation_index: int
    document_id: str
    chunk_id: str | None = None
    doc_title: str
    page_number: int
    section_heading: str | None = None
    snippet: str
    score: float
    department: str | None = None
    sensitivity: str | None = None
    chunk_type: str | None = None


class ClaimVerificationOut(BaseModel):
    claim_text: str
    label: str
    confidence: float
    evidence_chunk_id: str | None = None
    doc_title: str | None = None
    page_number: int | None = None
    rationale: str = ""


class ChatAskResponse(BaseModel):
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    answer: str
    retrieval_mode: str
    model_used: str
    verification_status: str | None
    verification_confidence: float | None
    faithfulness_score: float | None
    stripped_unsupported_count: int = 0
    blocked_chunks_count: int = 0
    injection_flagged: bool = False
    citations: list[CitationOut]
    claims: list[ClaimVerificationOut]
    latency_ms: dict[str, float]


class ConversationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    retrieval_mode: str | None
    model_used: str | None
    verification_status: str | None
    verification_confidence: float | None
    latency_ms: dict
    created_at: datetime
    citations: list[CitationOut] = []
    claims: list[ClaimVerificationOut] = []
