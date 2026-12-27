from __future__ import annotations

import uuid

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    tenant_slug: str | None = Field(default=None, min_length=2, max_length=64)


class AuthenticatedUserResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    tenant_id: uuid.UUID
    tenant_slug: str
    tenant_name: str
    csrf_token: str | None = None
