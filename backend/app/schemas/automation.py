"""Document automation Pydantic schemas."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class SummarizeRequest(BaseModel):
    document_id: uuid.UUID
    mode: Literal["executive", "detailed", "bullet"] = "executive"


class CompareRequest(BaseModel):
    doc_a_id: uuid.UUID
    version_a: int | None = None
    doc_b_id: uuid.UUID | None = None
    version_b: int | None = None


class ExtractRequest(BaseModel):
    document_id: uuid.UUID
    json_schema: dict = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {
                "parties": {"type": "string"},
                "effective_date": {"type": "string"},
                "amount": {"type": "string"},
                "term": {"type": "string"},
            },
        }
    )
