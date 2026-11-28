from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from switchyard.drivers.base import Platform
from switchyard.models import ChangeMode, ChangeStatus, TargetStatus


class PlatformOut(BaseModel):
    platform: Platform
    supported: bool
    device_side_diff: bool = False
    commit_confirm: bool = False
    rollback: bool = False
    replace: bool = False
    candidate_format: str = ""


class ChangeCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    mode: ChangeMode = ChangeMode.merge
    candidate: str = Field(min_length=1)
    device_ids: list[int] = Field(default_factory=list)
    group_id: int | None = None
    stop_on_failure: bool = True
    # Seconds; whole minutes. Devices revert unless the change is confirmed in time.
    confirm_timeout: int | None = Field(default=None, ge=60, le=3600)


class TargetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: int | None
    device_name: str
    host: str | None
    platform: str | None
    status: TargetStatus
    dry_run_diff: str | None
    diff_source: str | None
    warnings: list[str]
    applied_diff: str | None
    rollback_diff: str | None
    output: str | None
    error: str | None
    applied_at: datetime | None
    has_previous_config: bool = False


class ChangeSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    created_by: str
    created_at: datetime
    group_name: str | None
    mode: ChangeMode
    status: ChangeStatus
    applied_by: str | None
    applied_at: datetime | None
    device_count: int = 0


class ChangeOut(ChangeSummary):
    description: str | None
    group_id: int | None
    candidate: str
    stop_on_failure: bool
    confirm_timeout: int | None
    confirm_deadline: datetime | None
    dry_run_at: datetime | None
    rolled_back_by: str | None
    rolled_back_at: datetime | None
    targets: list[TargetOut]
