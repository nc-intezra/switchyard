"""Inventory: sites, racks, devices, credentials and device groups.

NetBox is the source of truth for most of this. Rows that came from NetBox
carry its id in `netbox_id` and are overwritten on every sync; local rows
(source = local) are managed in Switchyard.
"""

import enum
from datetime import datetime

from sqlalchemy import JSON, DateTime, Enum, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from switchyard.core.db import Base
from switchyard.drivers.base import Platform
from switchyard.models import utcnow


class InventorySource(enum.StrEnum):
    netbox = "netbox"
    local = "local"


def _enum(cls: type[enum.Enum]) -> Enum:
    return Enum(cls, native_enum=False, length=32)


class Site(Base):
    __tablename__ = "sites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    netbox_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(String(255))
    slug: Mapped[str] = mapped_column(String(255), unique=True)
    region: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)


class Rack(Base):
    __tablename__ = "racks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    netbox_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(String(255))
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"))
    # NetBox location (room, cage, row). Free text; groups filter on it.
    location: Mapped[str | None] = mapped_column(String(255))
    # NetBox "facility ID", read as a TIA-606-C grid position (1A.AJ05) when it is one.
    facility_id: Mapped[str | None] = mapped_column(String(64))
    # Grid position set in Switchyard; overrides facility_id. Syncs leave it alone.
    grid_position: Mapped[str | None] = mapped_column(String(32))
    u_height: Mapped[int | None] = mapped_column(Integer)

    site: Mapped[Site] = relationship()


class Credential(Base):
    """A login used to reach devices. Secrets are encrypted at rest."""

    __tablename__ = "credentials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    username: Mapped[str] = mapped_column(String(255))
    password_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    # Cisco enable secret or similar; optional.
    enable_secret_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[InventorySource] = mapped_column(_enum(InventorySource))
    netbox_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    # Address Switchyard connects to: NetBox primary IP, or set locally.
    host: Mapped[str | None] = mapped_column(String(255))
    port: Mapped[int | None] = mapped_column(Integer)
    # None when the NetBox platform isn't mapped to a supported platform.
    platform: Mapped[Platform | None] = mapped_column(_enum(Platform))
    netbox_platform: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str | None] = mapped_column(String(64))
    tenant: Mapped[str | None] = mapped_column(String(255))
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    serial: Mapped[str | None] = mapped_column(String(255))
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"))
    rack_id: Mapped[int | None] = mapped_column(ForeignKey("racks.id", ondelete="SET NULL"))
    rack_position: Mapped[float | None] = mapped_column()
    credential_id: Mapped[int | None] = mapped_column(
        ForeignKey("credentials.id", ondelete="SET NULL")
    )
    # Set when a synced device disappears from NetBox. It is kept (its change
    # history must survive) but can't be targeted.
    removed_from_source_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    site: Mapped[Site | None] = relationship()
    rack: Mapped[Rack | None] = relationship()
    credential: Mapped[Credential | None] = relationship()


class DeviceGroup(Base):
    """A saved filter over device fields, so groups follow NetBox automatically.

    `filters` maps a field to the values it may take, for example
    {"site": ["dc1"], "role": ["core-switch"], "tag": ["enclave-red"]}.
    A device matches when every listed field matches one of its values.
    `device_ids` adds devices by hand, on top of the filter.
    """

    __tablename__ = "device_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    filters: Mapped[dict[str, list[str]]] = mapped_column(JSON, default=dict)
    device_ids: Mapped[list[int]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SyncRun(Base):
    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    trigger: Mapped[str] = mapped_column(String(32))  # manual | schedule
    actor: Mapped[str] = mapped_column(String(255))
    outcome: Mapped[str] = mapped_column(String(16))  # running | success | failure
    counts: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
