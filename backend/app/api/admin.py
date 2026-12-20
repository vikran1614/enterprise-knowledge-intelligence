"""Admin management routes for users, roles, and document RBAC permissions."""

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.database import get_db
from app.models.document import Document
from app.models.user import RoleEnum, User
from app.schemas.auth import AdminUserUpdateRequest, DocumentPermissionsUpdateRequest, UserResponse
from app.services.audit import record_audit_event

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/users", response_model=list[UserResponse])
def list_users(
    _admin: User = Depends(require_roles(RoleEnum.ADMIN)),
    db: Session = Depends(get_db),
) -> list[UserResponse]:
    """List all user accounts (Admin only)."""
    users = db.scalars(select(User).order_by(User.created_at.asc())).all()
    return [UserResponse.model_validate(u) for u in users]


@router.patch("/users/{user_id}", response_model=UserResponse)
def update_user(
    user_id: uuid.UUID,
    payload: AdminUserUpdateRequest,
    admin: User = Depends(require_roles(RoleEnum.ADMIN)),
    db: Session = Depends(get_db),
) -> UserResponse:
    """Update a user's role, department, or active status (Admin only)."""
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")

    changes = {}
    if payload.role is not None:
        target.role = payload.role
        changes["role"] = payload.role.value
    if payload.department is not None:
        target.department = payload.department
        changes["department"] = payload.department.value
    if payload.is_active is not None:
        if target.id == admin.id and not payload.is_active:
            raise HTTPException(status_code=400, detail="Admins cannot deactivate themselves.")
        target.is_active = payload.is_active
        changes["is_active"] = payload.is_active

    db.commit()
    db.refresh(target)
    record_audit_event(
        db,
        action="admin_update_user",
        user=admin,
        resource_type="user",
        resource_id=str(target.id),
        details=changes,
    )
    return UserResponse.model_validate(target)


@router.patch("/documents/{doc_id}/permissions")
def update_document_permissions(
    doc_id: uuid.UUID,
    payload: DocumentPermissionsUpdateRequest,
    admin: User = Depends(require_roles(RoleEnum.ADMIN)),
    db: Session = Depends(get_db),
) -> dict:
    """Update a document's department, sensitivity level, and allowed roles list."""
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    changes = {}
    if payload.department is not None:
        doc.department = payload.department
        changes["department"] = payload.department.value
    if payload.sensitivity is not None:
        doc.sensitivity = payload.sensitivity
        changes["sensitivity"] = payload.sensitivity.value
    if payload.allowed_roles is not None:
        roles = sorted({r.value for r in payload.allowed_roles} | {RoleEnum.ADMIN.value})
        doc.allowed_roles = roles
        changes["allowed_roles"] = roles

    db.commit()
    db.refresh(doc)
    record_audit_event(
        db,
        action="admin_update_doc_permissions",
        user=admin,
        resource_type="document",
        resource_id=str(doc.id),
        details=changes,
    )
    return {
        "id": str(doc.id),
        "title": doc.title,
        "department": doc.department.value if hasattr(doc.department, "value") else doc.department,
        "sensitivity": doc.sensitivity.value if hasattr(doc.sensitivity, "value") else doc.sensitivity,
        "allowed_roles": doc.allowed_roles,
    }
