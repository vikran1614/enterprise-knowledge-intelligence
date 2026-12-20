"""Audit log Pydantic schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID | None
    user_email: str | None
    user_role: str | None
    action: str
    resource_type: str | None
    resource_id: str | None
    query_text: str | None
    retrieval_mode: str | None
    model_used: str | None
    retrieved_chunk_ids: list
    blocked_count: int
    latency_ms: float
    stage_latencies: dict
    status: str
    details: dict
    created_at: datetime
