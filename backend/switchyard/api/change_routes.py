"""Changes: create, dry-run, apply, confirm and roll back.

Any operator may apply a change; there is no second-person approval. Every
step is written to the audit log (see switchyard.changes.service).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from switchyard.api.change_schemas import (
    ChangeCreate,
    ChangeOut,
    ChangeSummary,
    PlatformOut,
    TargetOut,
)
from switchyard.api.deps import DbSession, client_addr, require_role
from switchyard.changes.service import ChangeError, ChangeService, make_service
from switchyard.drivers.base import Platform
from switchyard.drivers.registry import capabilities
from switchyard.models import Change, ChangeStatus, Role, User

router = APIRouter(prefix="/api", tags=["changes"])

Viewer = Annotated[User, Depends(require_role(Role.viewer))]
Operator = Annotated[User, Depends(require_role(Role.operator))]

CANDIDATE_FORMATS = {
    Platform.cisco_ios: "IOS configuration commands",
    Platform.cisco_nxos: "NX-OS configuration commands",
    Platform.juniper_junos: "Junos config (curly-brace text or set commands)",
    Platform.extreme_exos: "EXOS CLI commands, one per line",
    Platform.netgate_tnsr: "RESTCONF JSON keyed by module:container",
}


def _service(request: Request) -> ChangeService:
    return make_service(request.app.state)


Service = Annotated[ChangeService, Depends(_service)]


def _summary(change: Change) -> ChangeSummary:
    out = ChangeSummary.model_validate(change)
    out.device_count = len(change.targets)
    return out


def _detail(change: Change) -> ChangeOut:
    targets = []
    for t in change.targets:
        item = TargetOut.model_validate(t)
        item.has_previous_config = t.previous_config_encrypted is not None
        targets.append(item)
    data = {
        k: getattr(change, k)
        for k in ChangeOut.model_fields
        if k not in ("targets", "device_count")
    }
    return ChangeOut(**data, targets=targets, device_count=len(targets))


def _load(db: Session, change_id: int, service: ChangeService) -> Change:
    change = db.get(Change, change_id)
    if change is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Change not found")
    service.expire_unconfirmed(db, change)
    return change


def _conflict(exc: ChangeError) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


@router.get("/platforms", response_model=list[PlatformOut])
def list_platforms(_: Viewer):
    """What each platform supports, so the GUI can offer the right options."""
    out = []
    for platform in Platform:
        caps = capabilities(platform)
        if caps is None:
            out.append(PlatformOut(platform=platform, supported=False))
            continue
        out.append(
            PlatformOut(
                platform=platform,
                supported=True,
                device_side_diff=caps.device_side_diff,
                commit_confirm=caps.commit_confirm,
                rollback=caps.rollback,
                replace=caps.replace,
                candidate_format=CANDIDATE_FORMATS.get(platform, ""),
            )
        )
    return out


@router.get("/changes", response_model=list[ChangeSummary])
def list_changes(
    db: DbSession,
    service: Service,
    _: Viewer,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    status_: Annotated[ChangeStatus | None, Query(alias="status")] = None,
):
    query = select(Change).options(selectinload(Change.targets)).order_by(Change.id.desc())
    if status_ is not None:
        query = query.where(Change.status == status_)
    changes = list(db.scalars(query.limit(limit)))
    for change in changes:
        service.expire_unconfirmed(db, change)
    return [_summary(c) for c in changes]


@router.post("/changes", response_model=ChangeOut, status_code=status.HTTP_201_CREATED)
def create_change(
    body: ChangeCreate, db: DbSession, service: Service, request: Request, user: Operator
):
    try:
        change = service.create(
            db,
            actor=user.username,
            title=body.title,
            description=body.description,
            mode=body.mode,
            candidate=body.candidate,
            device_ids=body.device_ids,
            group_id=body.group_id,
            stop_on_failure=body.stop_on_failure,
            confirm_timeout=body.confirm_timeout,
            client_addr=client_addr(request),
        )
    except ChangeError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    return _detail(change)


@router.get("/changes/{change_id}", response_model=ChangeOut)
def get_change(change_id: int, db: DbSession, service: Service, _: Viewer):
    return _detail(_load(db, change_id, service))


def _action(name: str):
    def endpoint(
        change_id: int, db: DbSession, service: Service, request: Request, user: Operator
    ) -> ChangeOut:
        change = _load(db, change_id, service)
        start = {
            "dry-run": service.start_dry_run,
            "apply": service.start_apply,
            "confirm": service.confirm,
            "rollback": service.start_rollback,
        }[name]
        try:
            start(db, change, user.username, client_addr(request))
        except ChangeError as exc:
            raise _conflict(exc) from None
        db.expire_all()
        return _detail(db.get(Change, change_id))

    return endpoint


for _name, _doc in (
    ("dry-run", "Ask every device what the change would do. Changes nothing."),
    ("apply", "Apply to the devices whose dry-run found changes. Logged per device."),
    ("confirm", "Keep a commit-confirm change before its timer reverts it."),
    ("rollback", "Restore the config each device had before the change."),
):
    router.add_api_route(
        f"/changes/{{change_id}}/{_name}",
        _action(_name),
        methods=["POST"],
        response_model=ChangeOut,
        summary=_name.replace("-", " ").capitalize(),
        description=_doc,
        name=f"change_{_name.replace('-', '_')}",
    )
