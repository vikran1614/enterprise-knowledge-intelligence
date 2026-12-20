"""Authentication endpoints: register, login, refresh, logout, and profile."""

from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.config import get_settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.database import get_db
from app.models.user import RefreshToken, RoleEnum, User
from app.schemas.auth import (
    TokenRefreshRequest,
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/auth", tags=["Authentication"])
settings = get_settings()


def _issue_tokens(db: Session, user: User) -> TokenResponse:
    role_str = user.role.value if hasattr(user.role, "value") else str(user.role)
    access = create_access_token(user.id, role_str, user.email)
    refresh, expires_at = create_refresh_token(user.id)
    db.add(RefreshToken(user_id=user.id, token_hash=hash_token(refresh), expires_at=expires_at))
    db.commit()
    return TokenResponse(
        access_token=access,
        refresh_token=refresh,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserResponse.model_validate(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Register a new standard Employee account."""
    existing = db.scalar(select(User).where(User.email == payload.email.lower()))
    if existing:
        raise HTTPException(status_code=409, detail="Email is already registered.")
    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=RoleEnum.EMPLOYEE,
        department=payload.department,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    record_audit_event(db, action="user_register", user=user, resource_type="user", resource_id=str(user.id))
    return _issue_tokens(db, user)


@router.post("/login", response_model=TokenResponse)
def login(payload: UserLoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Authenticate user credentials and return JWT access + refresh tokens."""
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated.")
    record_audit_event(db, action="user_login", user=user, resource_type="user", resource_id=str(user.id))
    return _issue_tokens(db, user)


@router.post("/refresh", response_model=TokenResponse)
def refresh_tokens(payload: TokenRefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Rotate a valid refresh token for a fresh access/refresh token pair."""
    try:
        decoded = decode_token(payload.refresh_token, expected_type="refresh")
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token.") from exc

    tok_hash = hash_token(payload.refresh_token)
    stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == tok_hash))
    if not stored or stored.revoked or stored.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="Refresh token has been revoked or expired.")

    user = db.get(User, stored.user_id)
    if not user or not user.is_active or str(user.id) != decoded.get("sub"):
        raise HTTPException(status_code=401, detail="User no longer valid.")

    stored.revoked = True
    db.commit()
    return _issue_tokens(db, user)


@router.post("/logout")
def logout(
    payload: TokenRefreshRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Revoke the provided refresh token."""
    tok_hash = hash_token(payload.refresh_token)
    stored = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == tok_hash, RefreshToken.user_id == user.id)
    )
    if stored:
        stored.revoked = True
        db.commit()
    record_audit_event(db, action="user_logout", user=user, resource_type="user", resource_id=str(user.id))
    return {"status": "logged_out"}


@router.get("/me", response_model=UserResponse)
def get_me(user: User = Depends(get_current_user)) -> UserResponse:
    """Return the authenticated user's profile."""
    return UserResponse.model_validate(user)
