"""Floor plans and the TIA-606-C datacenter map."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from switchyard.api.datacenter_schemas import (
    FloorPlanCreate,
    FloorPlanMap,
    FloorPlanOut,
    FloorPlanUpdate,
    MapDevice,
    MapRack,
    RackPosition,
)
from switchyard.api.deps import DbSession, client_addr, require_role
from switchyard.core import audit
from switchyard.datacenter import placement, tia
from switchyard.models import Device, FloorPlan, Rack, Role, Site, User

router = APIRouter(prefix="/api", tags=["datacenter map"])

Viewer = Annotated[User, Depends(require_role(Role.viewer))]
Admin = Annotated[User, Depends(require_role(Role.admin))]


def _get(db: Session, model, obj_id: int, label: str):
    obj = db.get(model, obj_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{label} not found")
    return obj


def _plan_out(db: Session, plan: FloorPlan, rack_count: int | None = None) -> FloorPlanOut:
    out = FloorPlanOut.model_validate(plan)
    out.site_name = plan.site.name if plan.site else ""
    if rack_count is None:
        rack_count = len(placement.place_site(db, plan.site_id).by_plan.get(plan.id, []))
    out.rack_count = rack_count
    return out


def _devices(db: Session, rack_ids: list[int]) -> dict[int, list[MapDevice]]:
    out: dict[int, list[MapDevice]] = {i: [] for i in rack_ids}
    if not rack_ids:
        return out
    query = (
        select(Device)
        .where(Device.rack_id.in_(rack_ids), Device.removed_from_source_at.is_(None))
        .order_by(Device.rack_position.desc().nulls_last(), Device.name)
    )
    for d in db.scalars(query):
        out[d.rack_id].append(
            MapDevice(
                id=d.id,
                name=d.name,
                platform=d.platform,
                role=d.role,
                rack_position=d.rack_position,
                has_credential=d.credential_id is not None,
            )
        )
    return out


def _rack_out(p: placement.Placement, devices: list[MapDevice]) -> MapRack:
    r = p.rack
    placed = p.cell is not None
    return MapRack(
        id=r.id,
        name=r.name,
        location=r.location,
        facility_id=r.facility_id,
        grid_position=r.grid_position,
        u_height=r.u_height,
        cell=p.cell,
        label=p.position.label(p.plan.floor_space) if placed else None,
        source=p.source,
        problem=p.problem,
        floor_plan_id=p.plan.id if placed else None,
        devices=devices,
    )


@router.get("/floor-plans", response_model=list[FloorPlanOut])
def list_plans(db: DbSession, _: Viewer):
    plans = list(db.scalars(select(FloorPlan).order_by(FloorPlan.site_id, FloorPlan.floor_space)))
    counts: dict[int, int] = {}
    for site_id in {p.site_id for p in plans}:
        for plan_id, items in placement.place_site(db, site_id).by_plan.items():
            counts[plan_id] = len(items)
    return [_plan_out(db, p, counts.get(p.id, 0)) for p in plans]


@router.post("/floor-plans", response_model=FloorPlanOut, status_code=status.HTTP_201_CREATED)
def create_plan(body: FloorPlanCreate, db: DbSession, request: Request, user: Admin):
    _get(db, Site, body.site_id, "Site")
    plan = FloorPlan(**body.model_dump())
    db.add(plan)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"This site already has a plan for {body.floor_space}"
        ) from None
    audit.record(
        db,
        action="floor_plan.create",
        outcome="success",
        actor=user,
        target=f"{plan.site.name} {plan.floor_space}",
        client_addr=client_addr(request),
        detail=body.model_dump(),
    )
    return _plan_out(db, plan)


@router.patch("/floor-plans/{plan_id}", response_model=FloorPlanOut)
def update_plan(plan_id: int, body: FloorPlanUpdate, db: DbSession, request: Request, user: Admin):
    plan = _get(db, FloorPlan, plan_id, "Floor plan")
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        if value is None and key not in ("location",):
            continue
        setattr(plan, key, value)
    db.commit()
    audit.record(
        db,
        action="floor_plan.update",
        outcome="success",
        actor=user,
        target=f"{plan.site.name} {plan.floor_space}",
        client_addr=client_addr(request),
        detail=changes,
    )
    return _plan_out(db, plan)


@router.delete("/floor-plans/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_plan(plan_id: int, db: DbSession, request: Request, user: Admin) -> None:
    plan = _get(db, FloorPlan, plan_id, "Floor plan")
    target = f"{plan.site.name} {plan.floor_space}"
    db.delete(plan)
    db.commit()
    audit.record(
        db,
        action="floor_plan.delete",
        outcome="success",
        actor=user,
        target=target,
        client_addr=client_addr(request),
    )


@router.get("/floor-plans/{plan_id}/map", response_model=FloorPlanMap)
def plan_map(plan_id: int, db: DbSession, _: Viewer):
    """The grid, the racks placed on it and their devices, plus this site's unplaced racks."""
    plan = _get(db, FloorPlan, plan_id, "Floor plan")
    site = placement.place_site(db, plan.site_id)
    placed = site.by_plan.get(plan.id, [])
    devices = _devices(db, [p.rack.id for p in placed + site.unplaced])
    return FloorPlanMap(
        plan=_plan_out(db, plan, len(placed)),
        columns=tia.columns(plan.first_column, plan.column_count),
        rows=[f"{r:02d}" for r in tia.rows(plan.first_row, plan.row_count)],
        racks=[_rack_out(p, devices[p.rack.id]) for p in placed],
        unplaced=[_rack_out(p, devices[p.rack.id]) for p in site.unplaced],
    )


@router.get("/racks/{rack_id}/placement", response_model=MapRack)
def rack_placement(rack_id: int, db: DbSession, _: Viewer):
    """Where a rack is on the map, so the GUI can jump to it."""
    rack = _get(db, Rack, rack_id, "Rack")
    p = placement.find_rack(db, rack)
    return _rack_out(p, _devices(db, [rack.id])[rack.id])


@router.put("/racks/{rack_id}/position", response_model=MapRack)
def set_rack_position(
    rack_id: int, body: RackPosition, db: DbSession, request: Request, user: Admin
):
    """Set a rack's TIA-606-C position in Switchyard. Null goes back to NetBox's facility ID."""
    rack = _get(db, Rack, rack_id, "Rack")
    before = rack.grid_position
    rack.grid_position = body.grid_position
    db.commit()
    audit.record(
        db,
        action="rack.position",
        outcome="success",
        actor=user,
        target=rack.name,
        client_addr=client_addr(request),
        detail={"before": before, "after": rack.grid_position, "facility_id": rack.facility_id},
    )
    p = placement.find_rack(db, rack)
    return _rack_out(p, _devices(db, [rack.id])[rack.id])
