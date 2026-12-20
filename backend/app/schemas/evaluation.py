"""Evaluation run and benchmark result Pydantic schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class EvaluationRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    config_name: str
    retrieval_mode: str
    rbac_enabled: bool
    verification_enabled: bool
    total_queries: int
    precision_at_k: float
    recall_at_k: float
    mrr: float
    answer_faithfulness: float
    citation_accuracy: float
    unauthorized_block_rate: float
    leak_count: int
    answer_completeness: float
    latency_p50_ms: float
    latency_p95_ms: float
    stage_latencies: dict
    metadata_json: dict
    created_at: datetime


class EvaluationResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    query_id: str
    question: str
    user_role: str
    category: str
    should_be_blocked: bool
    was_blocked: bool
    leaked: bool
    precision_at_k: float
    recall_at_k: float
    reciprocal_rank: float
    faithfulness: float
    citation_accuracy: float
    completeness: float
    latency_ms: float
    answer_preview: str | None
    ground_truth_doc: str | None
    retrieved_docs: list
