"""Multi-step AI agent workflow and human approval inbox routes."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.rbac import role_value
from app.database import get_db
from app.models.user import RoleEnum, User
from app.models.workflow import AgentWorkflow, ApprovalRequest
from app.schemas.workflow import (
    ApprovalDecisionRequest,
    ApprovalRequestOut,
    WorkflowCreateRequest,
    WorkflowOut,
)
from app.services.agent import decide_approval, start_workflow

router = APIRouter(prefix="/workflows", tags=["Agent Workflows"])


@router.post("", response_model=WorkflowOut, status_code=status.HTTP_201_CREATED)
def create_workflow(
    payload: WorkflowCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkflowOut:
    """Launch a multi-step agent workflow that pauses on high-impact approval gates."""
    wf = start_workflow(
        db,
        user,
        title=payload.title,
        goal=payload.goal,
        document_ids=payload.document_ids,
        json_schema=payload.json_schema,
    )
    return WorkflowOut.model_validate(wf)


@router.get("", response_model=list[WorkflowOut])
def list_workflows(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[WorkflowOut]:
    """List agent workflows (Admins/Managers see all; others see their own)."""
    stmt = select(AgentWorkflow).order_by(AgentWorkflow.created_at.desc())
    if role_value(user) not in {RoleEnum.ADMIN.value, RoleEnum.MANAGER.value}:
        stmt = stmt.where(AgentWorkflow.user_id == user.id)
    return [WorkflowOut.model_validate(w) for w in db.scalars(stmt).all()]


@router.get("/approvals/inbox", response_model=list[ApprovalRequestOut])
def list_approval_inbox(
    status_filter: str | None = "Pending",
    _approver: User = Depends(require_roles(RoleEnum.ADMIN, RoleEnum.MANAGER)),
    db: Session = Depends(get_db),
) -> list[ApprovalRequestOut]:
    """List human approval requests awaiting review (Admin/Manager only)."""
    stmt = select(ApprovalRequest).order_by(ApprovalRequest.created_at.desc())
    if status_filter:
        stmt = stmt.where(ApprovalRequest.status == status_filter)
    return [ApprovalRequestOut.model_validate(a) for a in db.scalars(stmt).all()]


@router.post("/approvals/{approval_id}/decide", response_model=ApprovalRequestOut)
def decide_workflow_approval(
    approval_id: uuid.UUID,
    payload: ApprovalDecisionRequest,
    approver: User = Depends(require_roles(RoleEnum.ADMIN, RoleEnum.MANAGER)),
    db: Session = Depends(get_db),
) -> ApprovalRequestOut:
    """Approve or reject a paused high-impact agent workflow step."""
    try:
        updated = decide_approval(
            db,
            approver,
            approval_id,
            decision=payload.decision,
            comment=payload.comment,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ApprovalRequestOut.model_validate(updated)


@router.get("/{workflow_id}", response_model=WorkflowOut)
def get_workflow(
    workflow_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkflowOut:
    """Retrieve full workflow state, steps, and approval records."""
    wf = db.get(AgentWorkflow, workflow_id)
    if not wf:
        raise HTTPException(status_code=404, detail="Workflow not found.")
    if role_value(user) not in {RoleEnum.ADMIN.value, RoleEnum.MANAGER.value} and wf.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    return WorkflowOut.model_validate(wf)
