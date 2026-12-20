"""Auth, user, and RBAC Pydantic schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.user import DepartmentEnum, RoleEnum, SensitivityEnum


class UserRegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    department: DepartmentEnum = DepartmentEnum.GENERAL


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenRefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: RoleEnum
    department: DepartmentEnum
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class AdminUserUpdateRequest(BaseModel):
    role: RoleEnum | None = None
    department: DepartmentEnum | None = None
    is_active: bool | None = None


class DocumentPermissionsUpdateRequest(BaseModel):
    department: DepartmentEnum | None = None
    sensitivity: SensitivityEnum | None = None
    allowed_roles: list[RoleEnum] | None = None
