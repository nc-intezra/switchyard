from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from switchyard.api.deps import AppSettings, DbSession, client_addr, require_role
from switchyard.api.inventory_schemas import (
    CredentialCreate,
    CredentialOut,
    CredentialUpdate,
    DeviceCreate,
    DeviceOut,
    DeviceUpdate,
    GroupCreate,
    GroupOut,
    GroupPreview,
    GroupUpdate,
    InventoryStatus,
    RackOut,
    SiteOut,
    SyncRunOut,
)
from switchyard.core import audit
from switchyard.core.secrets import SecretBox, SecretsUnavailable
from switchyard.inventory import groups as group_logic
from switchyard.inventory.netbox import NetBoxClient
from switchyard.inventory.sync import SyncBusy, run_sync
from switchyard.models import (
    Credential,
    Device,
    DeviceGroup,
    InventorySource,
    Rack,
    Role,
    Site,
    SyncRun,
    User,
)

router = APIRouter(prefix="/api")

Viewer = Annotated[User, Depends(require_role(Role.viewer))]
Operator = Annotated[User, Depends(require_role(Role.operator))]
Admin = Annotated[User, Depends(require_role(Role.admin))]


def _secrets(request: Request) -> SecretBox:
    return request.app.state.secrets


def _device_query():
    return select(Device).options(
        selectinload(Device.site), selectinload(Device.rack), selectinload(Device.credential)
    )


def _get_or_404(db: Session, model, obj_id: int, label: str):
    obj = db.get(model, obj_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{label} not found")
    return obj


def _check_refs(db: Session, site_id: int | None, credential_id: int | None) -> None:
    if site_id is not None:
        _get_or_404(db, Site, site_id, "Site")
    if credential_id is not None:
        _get_or_404(db, Credential, credential_id, "Credential")


# --- Status and sync ------------------------------------------------------------


@router.get("/inventory/status", response_model=InventoryStatus, tags=["inventory"])
def inventory_status(db: DbSession, settings: AppSettings, request: Request, _: Viewer):
    last = db.scalar(select(SyncRun).order_by(SyncRun.id.desc()).limit(1))
    return InventoryStatus(
        netbox_configured=bool(settings.netbox_url and settings.netbox_token),
        netbox_url=settings.netbox_url,
        sync_interval_minutes=settings.netbox_sync_interval_minutes,
        credential_key_configured=_secrets(request).available,
        last_sync=SyncRunOut.model_validate(last) if last else None,
    )


@router.post("/inventory/sync", response_model=SyncRunOut, tags=["inventory"])
def sync_now(db: DbSession, settings: AppSettings, request: Request, user: Operator) -> SyncRun:
    """Pull sites, racks and devices from NetBox now."""
    if not (settings.netbox_url and settings.netbox_token):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "NetBox is not configured")
    transport = getattr(request.app.state, "netbox_transport", None)
    client = NetBoxClient.from_settings(settings, transport=transport)
    try:
        return run_sync(
            db,
            settings,
            trigger="manual",
            actor=user.username,
            client=client,
            client_addr=client_addr(request),
        )
    except SyncBusy:
        raise HTTPException(status.HTTP_409_CONFLICT, "A sync is already running") from None
    finally:
        client.close()


@router.get("/inventory/syncs", response_model=list[SyncRunOut], tags=["inventory"])
def list_syncs(db: DbSession, _: Viewer, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    return list(db.scalars(select(SyncRun).order_by(SyncRun.id.desc()).limit(limit)))


@router.get("/sites", response_model=list[SiteOut], tags=["inventory"])
def list_sites(db: DbSession, _: Viewer):
    return list(db.scalars(select(Site).order_by(Site.name)))


@router.get("/racks", response_model=list[RackOut], tags=["inventory"])
def list_racks(db: DbSession, _: Viewer, site_id: int | None = None):
    query = select(Rack).order_by(Rack.name)
    if site_id is not None:
        query = query.where(Rack.site_id == site_id)
    return list(db.scalars(query))


# --- Devices ------------------------------------------------------------------


@router.get("/devices", response_model=list[DeviceOut], tags=["devices"])
def list_devices(
    db: DbSession,
    _: Viewer,
    q: str | None = None,
    include_removed: bool = False,
):
    """All devices. `q` matches name, host, site, role or tag (case-insensitive)."""
    query = _device_query().order_by(Device.name)
    if not include_removed:
        query = query.where(Device.removed_from_source_at.is_(None))
    devices = db.scalars(query).all()
    if q:
        needle = q.lower()
        devices = [
            d
            for d in devices
            if needle in d.name.lower()
            or needle in (d.host or "").lower()
            or needle in (d.site.slug if d.site else "")
            or needle in (d.role or "").lower()
            or any(needle in t.lower() for t in d.tags or [])
        ]
    return devices


@router.get("/devices/{device_id}", response_model=DeviceOut, tags=["devices"])
def get_device(device_id: int, db: DbSession, _: Viewer):
    device = db.scalar(_device_query().where(Device.id == device_id))
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found")
    return device


@router.post(
    "/devices", response_model=DeviceOut, status_code=status.HTTP_201_CREATED, tags=["devices"]
)
def create_device(body: DeviceCreate, request: Request, db: DbSession, admin: Admin):
    """Add a device that isn't in NetBox yet."""
    _check_refs(db, body.site_id, body.credential_id)
    device = Device(source=InventorySource.local, status="active", **body.model_dump())
    db.add(device)
    db.commit()
    audit.record(
        db,
        action="device.create",
        outcome="success",
        actor=admin,
        target=device.name,
        client_addr=client_addr(request),
        detail={"host": device.host, "platform": device.platform.value},
    )
    return get_device(device.id, db, admin)


@router.patch("/devices/{device_id}", response_model=DeviceOut, tags=["devices"])
def update_device(
    device_id: int, body: DeviceUpdate, request: Request, db: DbSession, admin: Admin
):
    device = _get_or_404(db, Device, device_id, "Device")
    changes = body.model_dump(exclude_unset=True)
    if device.source == InventorySource.netbox:
        owned_by_netbox = set(changes) - {"port", "credential_id"}
        if owned_by_netbox:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"{', '.join(sorted(owned_by_netbox))} come from NetBox; change them there",
            )
    _check_refs(db, changes.get("site_id"), changes.get("credential_id"))
    for field, value in changes.items():
        if field in ("name", "host", "platform") and value is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{field} can't be empty")
        setattr(device, field, value if field != "tags" else (value or []))
    db.commit()
    audit.record(
        db,
        action="device.update",
        outcome="success",
        actor=admin,
        target=device.name,
        client_addr=client_addr(request),
        detail={k: getattr(v, "value", v) for k, v in changes.items()},
    )
    return get_device(device.id, db, admin)


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["devices"])
def delete_device(device_id: int, request: Request, db: DbSession, admin: Admin) -> None:
    """Delete a local device, or a NetBox device that has been removed from NetBox."""
    device = _get_or_404(db, Device, device_id, "Device")
    if device.source == InventorySource.netbox and device.removed_from_source_at is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "This device is still in NetBox; remove it there first"
        )
    name = device.name
    db.delete(device)
    db.commit()
    audit.record(
        db,
        action="device.delete",
        outcome="success",
        actor=admin,
        target=name,
        client_addr=client_addr(request),
    )


# --- Credentials ----------------------------------------------------------------


def _credential_out(c: Credential) -> CredentialOut:
    return CredentialOut(
        id=c.id,
        name=c.name,
        description=c.description,
        username=c.username,
        has_enable_secret=c.enable_secret_encrypted is not None,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def _encrypt(request: Request, value: str) -> bytes:
    try:
        return _secrets(request).encrypt(value)
    except SecretsUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None


@router.get("/credentials", response_model=list[CredentialOut], tags=["credentials"])
def list_credentials(db: DbSession, _: Operator):
    return [_credential_out(c) for c in db.scalars(select(Credential).order_by(Credential.name))]


@router.post(
    "/credentials",
    response_model=CredentialOut,
    status_code=status.HTTP_201_CREATED,
    tags=["credentials"],
)
def create_credential(body: CredentialCreate, request: Request, db: DbSession, admin: Admin):
    """Store a device login. The password and enable secret are encrypted and never returned."""
    cred = Credential(
        name=body.name,
        description=body.description,
        username=body.username,
        password_encrypted=_encrypt(request, body.password),
        enable_secret_encrypted=_encrypt(request, body.enable_secret)
        if body.enable_secret
        else None,
    )
    db.add(cred)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A credential with that name exists"
        ) from None
    audit.record(
        db,
        action="credential.create",
        outcome="success",
        actor=admin,
        target=cred.name,
        client_addr=client_addr(request),
        detail={
            "username": cred.username,
            "enable_secret": cred.enable_secret_encrypted is not None,
        },
    )
    return _credential_out(cred)


@router.patch("/credentials/{credential_id}", response_model=CredentialOut, tags=["credentials"])
def update_credential(
    credential_id: int, body: CredentialUpdate, request: Request, db: DbSession, admin: Admin
):
    cred = _get_or_404(db, Credential, credential_id, "Credential")
    changes = body.model_dump(exclude_unset=True)
    logged: dict[str, object] = {}
    if "description" in changes:
        cred.description = changes["description"]
        logged["description"] = "changed"
    if changes.get("username"):
        cred.username = changes["username"]
        logged["username"] = cred.username
    if changes.get("password"):
        cred.password_encrypted = _encrypt(request, changes["password"])
        logged["password"] = "changed"
    if "enable_secret" in changes:
        secret = changes["enable_secret"]
        cred.enable_secret_encrypted = _encrypt(request, secret) if secret else None
        logged["enable_secret"] = "changed" if secret else "cleared"
    db.commit()
    audit.record(
        db,
        action="credential.update",
        outcome="success",
        actor=admin,
        target=cred.name,
        client_addr=client_addr(request),
        detail=logged,
    )
    return _credential_out(cred)


@router.delete(
    "/credentials/{credential_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["credentials"]
)
def delete_credential(credential_id: int, request: Request, db: DbSession, admin: Admin) -> None:
    cred = _get_or_404(db, Credential, credential_id, "Credential")
    in_use = db.scalars(select(Device.name).where(Device.credential_id == cred.id)).all()
    if in_use:
        shown = ", ".join(sorted(in_use)[:5]) + ("…" if len(in_use) > 5 else "")
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Credential is used by {len(in_use)} device(s): {shown}",
        )
    name = cred.name
    db.delete(cred)
    db.commit()
    audit.record(
        db,
        action="credential.delete",
        outcome="success",
        actor=admin,
        target=name,
        client_addr=client_addr(request),
    )


# --- Groups -----------------------------------------------------------------------


def _group_out(db: Session, group: DeviceGroup) -> GroupOut:
    out = GroupOut.model_validate(group)
    out.device_count = len(group_logic.resolve(db, group))
    return out


@router.get("/groups", response_model=list[GroupOut], tags=["groups"])
def list_groups(db: DbSession, _: Viewer):
    return [_group_out(db, g) for g in db.scalars(select(DeviceGroup).order_by(DeviceGroup.name))]


@router.post("/groups/preview", response_model=list[DeviceOut], tags=["groups"])
def preview_group(body: GroupPreview, db: DbSession, _: Viewer):
    """Which devices a group with these filters would contain, without saving it."""
    group = DeviceGroup(name="preview", filters=body.filters, device_ids=body.device_ids)
    return group_logic.resolve(db, group)


@router.post(
    "/groups", response_model=GroupOut, status_code=status.HTTP_201_CREATED, tags=["groups"]
)
def create_group(body: GroupCreate, request: Request, db: DbSession, user: Operator):
    group = DeviceGroup(**body.model_dump())
    db.add(group)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A group with that name exists") from None
    audit.record(
        db,
        action="group.create",
        outcome="success",
        actor=user,
        target=group.name,
        client_addr=client_addr(request),
        detail={"filters": group.filters, "device_ids": group.device_ids},
    )
    return _group_out(db, group)


@router.get("/groups/{group_id}/devices", response_model=list[DeviceOut], tags=["groups"])
def group_devices(group_id: int, db: DbSession, _: Viewer):
    return group_logic.resolve(db, _get_or_404(db, DeviceGroup, group_id, "Group"))


@router.patch("/groups/{group_id}", response_model=GroupOut, tags=["groups"])
def update_group(group_id: int, body: GroupUpdate, request: Request, db: DbSession, user: Operator):
    group = _get_or_404(db, DeviceGroup, group_id, "Group")
    changes = body.model_dump(exclude_unset=True)
    if "filters" in changes and changes["filters"] is not None:
        changes["filters"] = GroupCreate(name="x", filters=changes["filters"]).filters
    for field, value in changes.items():
        if value is not None:
            setattr(group, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A group with that name exists") from None
    audit.record(
        db,
        action="group.update",
        outcome="success",
        actor=user,
        target=group.name,
        client_addr=client_addr(request),
        detail=changes,
    )
    return _group_out(db, group)


@router.delete("/groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["groups"])
def delete_group(group_id: int, request: Request, db: DbSession, user: Operator) -> None:
    group = _get_or_404(db, DeviceGroup, group_id, "Group")
    name = group.name
    db.delete(group)
    db.commit()
    audit.record(
        db,
        action="group.delete",
        outcome="success",
        actor=user,
        target=name,
        client_addr=client_addr(request),
    )
