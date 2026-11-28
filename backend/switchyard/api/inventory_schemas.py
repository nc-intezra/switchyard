from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from switchyard.drivers.base import Platform
from switchyard.inventory.groups import FILTER_FIELDS
from switchyard.models import InventorySource

FilterField = Literal[
    "site", "location", "rack", "role", "tag", "tenant", "platform", "status", "source"
]
assert set(FilterField.__args__) == set(FILTER_FIELDS)  # type: ignore[attr-defined]


class SiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    netbox_id: int | None
    name: str
    slug: str
    region: str | None


class RackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    netbox_id: int | None
    name: str
    site_id: int
    location: str | None
    facility_id: str | None
    grid_position: str | None = None
    u_height: int | None


class CredentialRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: InventorySource
    netbox_id: int | None
    name: str
    host: str | None
    port: int | None
    platform: Platform | None
    netbox_platform: str | None
    role: str | None
    status: str | None
    tenant: str | None
    tags: list[str]
    serial: str | None
    site: SiteOut | None
    rack: RackOut | None
    rack_position: float | None
    credential: CredentialRef | None
    removed_from_source_at: datetime | None
    synced_at: datetime | None


class DeviceCreate(BaseModel):
    """A device that isn't in NetBox yet."""

    name: str = Field(min_length=1, max_length=255)
    host: str = Field(min_length=1, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    platform: Platform
    role: str | None = None
    tags: list[str] = Field(default_factory=list)
    site_id: int | None = None
    credential_id: int | None = None


class DeviceUpdate(BaseModel):
    """For NetBox devices only `port` and `credential_id` can be set here."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    host: str | None = Field(default=None, min_length=1, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    platform: Platform | None = None
    role: str | None = None
    tags: list[str] | None = None
    site_id: int | None = None
    credential_id: int | None = None


class CredentialOut(BaseModel):
    """Secrets are write-only: they are never returned."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    username: str
    has_enable_secret: bool
    created_at: datetime
    updated_at: datetime


class CredentialCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=4096)
    enable_secret: str | None = Field(default=None, max_length=4096)


class CredentialUpdate(BaseModel):
    description: str | None = None
    username: str | None = Field(default=None, min_length=1, max_length=255)
    password: str | None = Field(default=None, min_length=1, max_length=4096)
    # Empty string clears it.
    enable_secret: str | None = Field(default=None, max_length=4096)


class GroupBase(BaseModel):
    description: str | None = None
    filters: dict[FilterField, list[str]] = Field(default_factory=dict)
    device_ids: list[int] = Field(default_factory=list)

    @field_validator("filters")
    @classmethod
    def _drop_empty(cls, value: dict[str, list[str]]) -> dict[str, list[str]]:
        return {k: [x.strip() for x in v if x.strip()] for k, v in value.items() if v}


class GroupCreate(GroupBase):
    name: str = Field(min_length=1, max_length=255)


class GroupUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    filters: dict[FilterField, list[str]] | None = None
    device_ids: list[int] | None = None


class GroupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    filters: dict[str, list[str]]
    device_ids: list[int]
    device_count: int = 0


class GroupPreview(BaseModel):
    filters: dict[FilterField, list[str]] = Field(default_factory=dict)
    device_ids: list[int] = Field(default_factory=list)


class SyncRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    started_at: datetime
    finished_at: datetime | None
    trigger: str
    actor: str
    outcome: str
    counts: dict | None
    error: str | None


class InventoryStatus(BaseModel):
    netbox_configured: bool
    netbox_url: str | None
    sync_interval_minutes: int
    credential_key_configured: bool
    last_sync: SyncRunOut | None
