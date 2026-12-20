"""Agent workflow and human approval Pydantic schemas."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class WorkflowCreateRequest(BaseModel):
    title: str = Field(default="", max_length=255)
    goal: str = Field(min_length=5, max_length=2000)
    document_ids: list[str] | None = None
    json_schema: dict | None = None


class WorkflowStepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    step_order: int
    tool_name: str
    description: str
    requires_approval: bool
    input_json: dict
    output_json: dict | None
    status: str
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None


class ApprovalRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workflow_id: uuid.UUID
    step_id: uuid.UUID
    action_summary: str
    payload_preview: dict
    status: str
    decision_comment: str | None
    decided_at: datetime | None
    created_at: datetime


class WorkflowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    goal: str
    status: str
    plan_json: list
    final_output: dict | None
    created_at: datetime
    updated_at: datetime
    steps: list[WorkflowStepOut] = []
    approvals: list[ApprovalRequestOut] = []


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["Approved", "Rejected"]
    comment: str | None = Field(default=None, max_length=1000)
