from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from switchyard.models import AuthSource, Role


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    display_name: str | None
    email: str | None
    source: AuthSource
    role: Role
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9._@-]+$")
    password: str = Field(min_length=12, max_length=1024)
    display_name: str | None = None
    email: str | None = None
    role: Role = Role.viewer


class UserUpdate(BaseModel):
    password: str | None = Field(default=None, min_length=12, max_length=1024)
    display_name: str | None = None
    email: str | None = None
    role: Role | None = None
    is_active: bool | None = None


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    at: datetime
    actor: str
    action: str
    target: str | None
    outcome: str
    client_addr: str | None
    detail: dict | None
    message: str | None


class ApiTokenInfo(BaseModel):
    """A user's API token, without the secret."""

    model_config = ConfigDict(from_attributes=True)

    prefix: str
    created_at: datetime
    last_used_at: datetime | None


class ApiTokenCreated(ApiTokenInfo):
    """Returned once, when the token is generated. Store it now: it isn't shown again."""

    token: str
