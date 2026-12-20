"""Audit log inspection and observability analytics routes."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.database import get_db
from app.models.user import RoleEnum, User
from app.schemas.audit import AuditLogResponse
from app.services.audit import get_audit_summary, list_audit_logs

router = APIRouter(prefix="/audit", tags=["Audit & Observability"])


@router.get("/logs", response_model=list[AuditLogResponse])
def get_logs(
    action: str | None = Query(default=None),
    user_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _user: User = Depends(require_roles(RoleEnum.ADMIN, RoleEnum.MANAGER)),
    db: Session = Depends(get_db),
) -> list[AuditLogResponse]:
    """Return filtered audit trail records (Admin & Manager only)."""
    rows = list_audit_logs(db, action=action, user_id=user_id, status=status, limit=limit, offset=offset)
    return [AuditLogResponse.model_validate(r) for r in rows]


@router.get("/summary")
def get_summary(
    days: int = Query(default=30, ge=1, le=365),
    _user: User = Depends(require_roles(RoleEnum.ADMIN, RoleEnum.MANAGER)),
    db: Session = Depends(get_db),
) -> dict:
    """Return aggregated audit analytics for dashboard charts."""
    return get_audit_summary(db, days=days)
