"""Structured audit logging service and analytics aggregations."""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.user import User


def record_audit_event(
    db: Session,
    *,
    action: str,
    user: User | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    query_text: str | None = None,
    retrieval_mode: str | None = None,
    model_used: str | None = None,
    retrieved_chunk_ids: list[str] | None = None,
    blocked_count: int = 0,
    latency_ms: float = 0.0,
    stage_latencies: dict | None = None,
    status: str = "ok",
    details: dict | None = None,
) -> AuditLog:
    """Persist an immutable audit trail entry."""
    entry = AuditLog(
        user_id=user.id if user else None,
        user_email=user.email if user else None,
        user_role=(user.role.value if hasattr(user.role, "value") else str(user.role)) if user else None,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id else None,
        query_text=query_text,
        retrieval_mode=retrieval_mode,
        model_used=model_used,
        retrieved_chunk_ids=retrieved_chunk_ids or [],
        blocked_count=blocked_count,
        latency_ms=round(float(latency_ms), 2),
        stage_latencies=stage_latencies or {},
        status=status,
        details=details or {},
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def get_audit_summary(db: Session, days: int = 30) -> dict:
    """Compute aggregate audit analytics for the Admin dashboard."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    total_events = db.scalar(select(func.count(AuditLog.id)).where(AuditLog.created_at >= since)) or 0
    total_queries = (
        db.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.created_at >= since, AuditLog.action == "chat_query"
            )
        )
        or 0
    )
    total_blocked = (
        db.scalar(
            select(func.coalesce(func.sum(AuditLog.blocked_count), 0)).where(AuditLog.created_at >= since)
        )
        or 0
    )
    avg_latency = (
        db.scalar(
            select(func.avg(AuditLog.latency_ms)).where(
                AuditLog.created_at >= since, AuditLog.action == "chat_query"
            )
        )
        or 0.0
    )

    by_action_rows = db.execute(
        select(AuditLog.action, func.count(AuditLog.id))
        .where(AuditLog.created_at >= since)
        .group_by(AuditLog.action)
        .order_by(func.count(AuditLog.id).desc())
    ).all()
    by_role_rows = db.execute(
        select(AuditLog.user_role, func.count(AuditLog.id))
        .where(AuditLog.created_at >= since, AuditLog.user_role.isnot(None))
        .group_by(AuditLog.user_role)
    ).all()
    injection_attempts = (
        db.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.created_at >= since, AuditLog.status == "flagged"
            )
        )
        or 0
    )

    return {
        "window_days": days,
        "total_events": int(total_events),
        "total_queries": int(total_queries),
        "total_blocked_chunks": int(total_blocked),
        "injection_flags": int(injection_attempts),
        "avg_query_latency_ms": round(float(avg_latency), 2),
        "events_by_action": [{"action": a, "count": int(c)} for a, c in by_action_rows],
        "events_by_role": [{"role": r, "count": int(c)} for r, c in by_role_rows],
    }


def list_audit_logs(
    db: Session,
    *,
    action: str | None = None,
    user_id: uuid.UUID | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[AuditLog]:
    """Query audit logs with optional filters."""
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc())
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if status:
        stmt = stmt.where(AuditLog.status == status)
    stmt = stmt.limit(min(limit, 500)).offset(max(offset, 0))
    return list(db.scalars(stmt).all())
