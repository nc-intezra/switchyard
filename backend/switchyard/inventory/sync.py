"""Pull sites, racks and devices from NetBox into Switchyard's inventory cache."""

import logging
import threading
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from switchyard.core import audit
from switchyard.core.config import Settings
from switchyard.drivers.base import Platform
from switchyard.inventory.netbox import NetBoxClient, NetBoxError
from switchyard.models import Device, InventorySource, Rack, Site, SyncRun, utcnow

log = logging.getLogger(__name__)

# NetBox platform slugs seen in the wild, normalised (lowercase, "_" -> "-").
BUILTIN_PLATFORM_MAP: dict[str, Platform] = {
    **dict.fromkeys(
        ["ios", "cisco-ios", "ios-xe", "iosxe", "cisco-ios-xe", "cisco-iosxe"],
        Platform.cisco_ios,
    ),
    **dict.fromkeys(["nxos", "nx-os", "cisco-nxos", "cisco-nx-os"], Platform.cisco_nxos),
    **dict.fromkeys(["junos", "juniper-junos", "juniper"], Platform.juniper_junos),
    **dict.fromkeys(["exos", "extreme-exos", "extremexos", "switch-engine"], Platform.extreme_exos),
    **dict.fromkeys(["tnsr", "netgate-tnsr"], Platform.netgate_tnsr),
    **dict.fromkeys(["unifi", "unifi-os", "ubiquiti-unifi"], Platform.unifi_os),
}


class SyncBusy(Exception):
    pass


_lock = threading.Lock()


def _norm(slug: str) -> str:
    return slug.strip().lower().replace("_", "-")


def platform_for(slug: str | None, settings: Settings) -> Platform | None:
    if not slug:
        return None
    custom = {_norm(k): v for k, v in settings.netbox_platform_map.items()}
    key = _norm(slug)
    if key in custom:
        try:
            return Platform(custom[key])
        except ValueError:
            log.warning("NetBox platform map: %r is not a Switchyard platform", custom[key])
            return None
    return BUILTIN_PLATFORM_MAP.get(key)


def _name(obj: dict | None, field: str = "name") -> str | None:
    return obj.get(field) if isinstance(obj, dict) else None


def _status(value: Any) -> str | None:
    return value.get("value") if isinstance(value, dict) else value


def _sync_sites(db: Session, client: NetBoxClient) -> dict[int, Site]:
    existing = {s.netbox_id: s for s in db.scalars(select(Site).where(Site.netbox_id.is_not(None)))}
    by_netbox: dict[int, Site] = {}
    for item in client.sites():
        site = existing.get(item["id"]) or Site(netbox_id=item["id"])
        site.name = item["name"]
        site.slug = item["slug"]
        site.region = _name(item.get("region"))
        site.description = item.get("description") or None
        db.add(site)
        by_netbox[item["id"]] = site
    db.flush()
    return by_netbox


def _sync_racks(db: Session, client: NetBoxClient, sites: dict[int, Site]) -> dict[int, Rack]:
    existing = {r.netbox_id: r for r in db.scalars(select(Rack).where(Rack.netbox_id.is_not(None)))}
    by_netbox: dict[int, Rack] = {}
    for item in client.racks():
        site = sites.get((item.get("site") or {}).get("id"))
        if site is None:
            continue
        rack = existing.get(item["id"]) or Rack(netbox_id=item["id"])
        rack.name = item["name"]
        rack.site = site
        rack.location = _name(item.get("location"))
        rack.facility_id = item.get("facility_id") or None
        rack.u_height = item.get("u_height")
        db.add(rack)
        by_netbox[item["id"]] = rack
    db.flush()
    return by_netbox


def _sync_devices(
    db: Session,
    client: NetBoxClient,
    settings: Settings,
    sites: dict[int, Site],
    racks: dict[int, Rack],
) -> dict[str, int]:
    now = utcnow()
    existing = {
        d.netbox_id: d
        for d in db.scalars(select(Device).where(Device.source == InventorySource.netbox))
    }
    seen: set[int] = set()
    counts = {"devices_added": 0, "devices_updated": 0, "devices_skipped_unnamed": 0}
    unmapped: set[str] = set()

    for item in client.devices(settings.netbox_statuses):
        if not item.get("name"):
            counts["devices_skipped_unnamed"] += 1
            continue
        seen.add(item["id"])
        device = existing.get(item["id"])
        if device is None:
            device = Device(source=InventorySource.netbox, netbox_id=item["id"])
            counts["devices_added"] += 1
        else:
            counts["devices_updated"] += 1

        platform_slug = _name(item.get("platform"), "slug")
        platform = platform_for(platform_slug, settings)
        if platform_slug and platform is None:
            unmapped.add(platform_slug)
        primary_ip = _name(item.get("primary_ip"), "address")
        # NetBox 4 calls it "role", 3.x "device_role".
        role = item.get("role") or item.get("device_role")

        device.name = item["name"]
        device.host = primary_ip.split("/")[0] if primary_ip else None
        device.platform = platform
        device.netbox_platform = platform_slug
        device.role = _name(role, "slug")
        device.status = _status(item.get("status"))
        device.tenant = _name(item.get("tenant"), "slug")
        device.tags = sorted(t["slug"] for t in item.get("tags") or [] if "slug" in t)
        device.serial = item.get("serial") or None
        device.site = sites.get((item.get("site") or {}).get("id"))
        device.rack = racks.get((item.get("rack") or {}).get("id"))
        device.rack_position = item.get("position")
        device.removed_from_source_at = None
        device.synced_at = now
        db.add(device)

    removed = 0
    for netbox_id, device in existing.items():
        if netbox_id not in seen and device.removed_from_source_at is None:
            device.removed_from_source_at = now
            removed += 1
    counts["devices_removed"] = removed
    counts["unmapped_platforms"] = sorted(unmapped)
    return counts


def run_sync(
    db: Session,
    settings: Settings,
    *,
    trigger: str,
    actor: str,
    client: NetBoxClient | None = None,
    client_addr: str | None = None,
) -> SyncRun:
    """Run one sync. Raises SyncBusy if another sync is in progress."""
    if not _lock.acquire(blocking=False):
        raise SyncBusy("a NetBox sync is already running")
    run = SyncRun(trigger=trigger, actor=actor, outcome="running")
    db.add(run)
    db.commit()
    own_client = client is None
    try:
        client = client or NetBoxClient.from_settings(settings)
        sites = _sync_sites(db, client)
        racks = _sync_racks(db, client, sites)
        counts = _sync_devices(db, client, settings, sites, racks)
        counts["sites"] = len(sites)
        counts["racks"] = len(racks)
        run.outcome = "success"
        run.counts = counts
    except Exception as exc:
        if not isinstance(exc, NetBoxError):
            log.exception("NetBox sync failed")
        db.rollback()
        run = db.get(SyncRun, run.id)
        run.outcome = "failure"
        run.error = str(exc) or type(exc).__name__
    finally:
        if own_client and client is not None:
            client.close()
        _lock.release()
    run.finished_at = utcnow()
    db.commit()
    audit.record(
        db,
        action="inventory.sync",
        outcome=run.outcome,
        actor=actor,
        target="netbox",
        client_addr=client_addr,
        detail={"trigger": trigger, "counts": run.counts, "error": run.error},
    )
    log.info("NetBox sync %s: %s", run.outcome, run.counts or run.error)
    return run
