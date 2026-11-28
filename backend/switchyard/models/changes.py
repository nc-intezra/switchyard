"""Config changes and their per-device results."""

import enum
from datetime import datetime

from sqlalchemy import JSON, DateTime, Enum, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from switchyard.core.db import Base
from switchyard.models import utcnow


class ChangeMode(enum.StrEnum):
    merge = "merge"  # add to the running config
    replace = "replace"  # the candidate becomes the whole config


class ChangeStatus(enum.StrEnum):
    draft = "draft"
    dry_running = "dry_running"
    ready = "ready"  # dry-run finished; may be applied
    applying = "applying"
    pending_confirm = "pending_confirm"
    applied = "applied"
    partially_applied = "partially_applied"
    failed = "failed"
    rolling_back = "rolling_back"
    rolled_back = "rolled_back"


class TargetStatus(enum.StrEnum):
    pending = "pending"
    diffing = "diffing"
    no_changes = "no_changes"
    changes = "changes"  # dry-run found changes
    diff_failed = "diff_failed"
    applying = "applying"
    applied = "applied"
    pending_confirm = "pending_confirm"
    drifted = "drifted"  # device changed since the dry-run; not applied
    apply_failed = "apply_failed"
    skipped = "skipped"
    rolling_back = "rolling_back"
    rolled_back = "rolled_back"
    rollback_failed = "rollback_failed"


def _enum(cls: type[enum.Enum]) -> Enum:
    return Enum(cls, native_enum=False, length=32)


class Change(Base):
    __tablename__ = "changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("device_groups.id", ondelete="SET NULL")
    )
    group_name: Mapped[str | None] = mapped_column(String(255))
    mode: Mapped[ChangeMode] = mapped_column(_enum(ChangeMode))
    candidate: Mapped[str] = mapped_column(Text)
    status: Mapped[ChangeStatus] = mapped_column(_enum(ChangeStatus), default=ChangeStatus.draft)
    stop_on_failure: Mapped[bool] = mapped_column(default=True)
    confirm_timeout: Mapped[int | None] = mapped_column(Integer)
    confirm_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dry_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    applied_by: Mapped[str | None] = mapped_column(String(255))
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rolled_back_by: Mapped[str | None] = mapped_column(String(255))
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    targets: Mapped[list["ChangeTarget"]] = relationship(
        back_populates="change", cascade="all, delete-orphan", order_by="ChangeTarget.device_name"
    )


class ChangeTarget(Base):
    __tablename__ = "change_targets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    change_id: Mapped[int] = mapped_column(ForeignKey("changes.id", ondelete="CASCADE"))
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"))
    # Snapshots, so history reads correctly after a device is renamed or deleted.
    device_name: Mapped[str] = mapped_column(String(255))
    host: Mapped[str | None] = mapped_column(String(255))
    platform: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[TargetStatus] = mapped_column(_enum(TargetStatus), default=TargetStatus.pending)
    dry_run_diff: Mapped[str | None] = mapped_column(Text)
    diff_source: Mapped[str | None] = mapped_column(String(16))
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    applied_diff: Mapped[str | None] = mapped_column(Text)
    rollback_diff: Mapped[str | None] = mapped_column(Text)
    output: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    # Running config before apply, encrypted: configs can hold secrets.
    previous_config_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    change: Mapped[Change] = relationship(back_populates="targets")
