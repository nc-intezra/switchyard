"""Resolve device groups (saved filters) to devices."""

from collections.abc import Callable, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from switchyard.models import Device, DeviceGroup

# Filter field -> the values a device has for it.
FILTER_FIELDS: dict[str, Callable[[Device], Iterable[str | None]]] = {
    "site": lambda d: [d.site.slug if d.site else None],
    "location": lambda d: [d.rack.location if d.rack else None],
    "rack": lambda d: [d.rack.name if d.rack else None],
    "role": lambda d: [d.role],
    "tag": lambda d: d.tags or [],
    "tenant": lambda d: [d.tenant],
    "platform": lambda d: [d.platform.value if d.platform else None],
    "status": lambda d: [d.status],
    "source": lambda d: [d.source.value],
}


def matches(device: Device, filters: dict[str, list[str]]) -> bool:
    for field, wanted in filters.items():
        if not wanted:
            continue
        have = {v.lower() for v in FILTER_FIELDS[field](device) if v}
        if not have & {w.lower() for w in wanted}:
            return False
    return True


def resolve(db: Session, group: DeviceGroup, include_removed: bool = False) -> list[Device]:
    query = select(Device).options(
        selectinload(Device.site), selectinload(Device.rack), selectinload(Device.credential)
    )
    if not include_removed:
        query = query.where(Device.removed_from_source_at.is_(None))
    devices = db.scalars(query.order_by(Device.name)).all()
    pinned = set(group.device_ids or [])
    has_filter = any(group.filters.values()) if group.filters else False
    return [d for d in devices if d.id in pinned or (has_filter and matches(d, group.filters))]
