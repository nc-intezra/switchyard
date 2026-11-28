"""Database models."""

import enum
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from switchyard.core.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class Role(enum.StrEnum):
    """Ordered roles: each role includes everything the lower ones can do."""

    viewer = "viewer"
    operator = "operator"
    admin = "admin"

    @property
    def rank(self) -> int:
        return _ROLE_RANK[self]

    def includes(self, other: "Role") -> bool:
        return self.rank >= other.rank


_ROLE_RANK = {Role.viewer: 10, Role.operator: 20, Role.admin: 30}


class AuthSource(enum.StrEnum):
    local = "local"
    ldap = "ldap"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    display_name: Mapped[str | None] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(255))
    source: Mapped[AuthSource] = mapped_column(Enum(AuthSource, native_enum=False, length=16))
    # Only set for local accounts.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(Enum(Role, native_enum=False, length=16))
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    """Append-only record of security-relevant and state-changing actions."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    # Kept separately so failed logins for unknown users are still recorded.
    actor: Mapped[str] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(64), index=True)
    target: Mapped[str | None] = mapped_column(String(255))
    outcome: Mapped[str] = mapped_column(String(16))
    client_addr: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict | None] = mapped_column(JSON)
    message: Mapped[str | None] = mapped_column(Text)


class ApiToken(Base):
    """A user's long-lived API token, for machine clients such as Prometheus.

    One per user. Only a SHA-256 hash of the token is stored; the token itself
    is shown once, when it is generated.
    """

    __tablename__ = "api_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # First characters of the token, shown so users can tell tokens apart.
    prefix: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# Imported last so its models register on Base and can use utcnow.
from switchyard.models.changes import (  # noqa: E402
    Change,
    ChangeMode,
    ChangeStatus,
    ChangeTarget,
    TargetStatus,
)
from switchyard.models.datacenter import FloorPlan  # noqa: E402
from switchyard.models.inventory import (  # noqa: E402
    Credential,
    Device,
    DeviceGroup,
    InventorySource,
    Rack,
    Site,
    SyncRun,
)

__all__ = [
    "ApiToken",
    "FloorPlan",
    "Change",
    "ChangeMode",
    "ChangeStatus",
    "ChangeTarget",
    "TargetStatus",
    "AuditEvent",
    "AuthSource",
    "Credential",
    "Device",
    "DeviceGroup",
    "InventorySource",
    "Rack",
    "Role",
    "Site",
    "SyncRun",
    "User",
    "utcnow",
]
