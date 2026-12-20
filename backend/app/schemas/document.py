"""Document, version, chunk, and ingestion job Pydantic schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.document import ChunkTypeEnum, IngestionStatusEnum
from app.models.user import DepartmentEnum, SensitivityEnum


class DocumentVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    version: int
    filename: str
    sha256_hash: str
    file_size_bytes: int
    mime_type: str
    page_count: int
    ocr_used: bool
    created_at: datetime


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    filename: str
    file_type: str
    owner_id: uuid.UUID | None
    department: DepartmentEnum
    sensitivity: SensitivityEnum
    allowed_roles: list[str]
    current_version: int
    status: IngestionStatusEnum
    description: str | None
    tags: list[str]
    created_at: datetime
    updated_at: datetime
    chunk_count: int = 0
    page_count: int = 0
    ocr_used: bool = False


class ChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    version: int
    chunk_index: int
    page_number: int
    section_heading: str | None
    chunk_type: ChunkTypeEnum
    content: str
    token_count: int
    is_latest: bool


class IngestionJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    status: IngestionStatusEnum
    attempts: int
    max_attempts: int
    chunk_count: int
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class UploadResponse(BaseModel):
    document: DocumentResponse
    version: int
    duplicate: bool = False
    is_new_version: bool = False
    job_id: uuid.UUID | None = None
    message: str
