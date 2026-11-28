"""Work out where each rack sits on the floor plans."""

from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from switchyard.datacenter import tia
from switchyard.models import FloorPlan, Rack


@dataclass
class Placement:
    rack: Rack
    plan: FloorPlan | None = None
    position: tia.GridPosition | None = None
    source: str | None = None  # "switchyard" or "netbox"
    problem: str | None = None  # why it isn't on the map

    @property
    def cell(self) -> str | None:
        return self.position.cell if self.position and self.plan and not self.problem else None


@dataclass
class SitePlacements:
    by_plan: dict[int, list[Placement]] = field(default_factory=lambda: defaultdict(list))
    unplaced: list[Placement] = field(default_factory=list)


def _position(rack: Rack) -> tuple[tia.GridPosition | None, str | None, str | None]:
    if rack.grid_position:
        pos = tia.parse(rack.grid_position)
        if pos:
            return pos, "switchyard", None
        return None, None, f"{rack.grid_position!r} isn't a TIA-606-C rack ID"
    if rack.facility_id:
        pos = tia.parse(rack.facility_id)
        if pos:
            return pos, "netbox", None
        return None, None, f"NetBox facility ID {rack.facility_id!r} isn't a TIA-606-C rack ID"
    return None, None, "no grid position (set the NetBox facility ID, e.g. 1A.AJ05)"


def _plan_for(rack: Rack, pos: tia.GridPosition, plans: list[FloorPlan]) -> FloorPlan | None:
    if pos.floor_space:
        return next((p for p in plans if p.floor_space.upper() == pos.floor_space), None)
    if rack.location:
        match = [p for p in plans if p.location and p.location == rack.location]
        if len(match) == 1:
            return match[0]
    return plans[0] if len(plans) == 1 else None


def in_grid(plan: FloorPlan, pos: tia.GridPosition) -> bool:
    try:
        col = tia.column_index(pos.column) - tia.column_index(plan.first_column)
    except ValueError:
        return False
    row = pos.row - plan.first_row
    return 0 <= col < plan.column_count and 0 <= row < plan.row_count


def place_site(db: Session, site_id: int) -> SitePlacements:
    plans = list(db.scalars(select(FloorPlan).where(FloorPlan.site_id == site_id)))
    racks = list(db.scalars(select(Rack).where(Rack.site_id == site_id).order_by(Rack.name)))
    out = SitePlacements()
    taken: dict[tuple[int, str], str] = {}
    for rack in racks:
        pos, source, problem = _position(rack)
        p = Placement(rack=rack, position=pos, source=source, problem=problem)
        if pos and not problem:
            plan = _plan_for(rack, pos, plans)
            p.plan = plan
            if plan is None:
                fs = pos.floor_space or rack.location or "this site"
                p.problem = f"no floor plan for {fs}"
            elif not in_grid(plan, pos):
                p.problem = f"{pos.cell} is outside the {plan.name} grid"
            elif pos.cell in (plan.features or {}):
                p.problem = f"{pos.cell} is marked as {plan.features[pos.cell].replace('_', ' ')}"
            elif (plan.id, pos.cell) in taken:
                p.problem = f"{pos.cell} is already taken by {taken[(plan.id, pos.cell)]}"
            else:
                taken[(plan.id, pos.cell)] = rack.name
        if p.problem or p.plan is None:
            out.unplaced.append(p)
        else:
            out.by_plan[p.plan.id].append(p)
    return out


def find_rack(db: Session, rack: Rack) -> Placement:
    placements = place_site(db, rack.site_id)
    for items in placements.by_plan.values():
        for p in items:
            if p.rack.id == rack.id:
                return p
    return next(p for p in placements.unplaced if p.rack.id == rack.id)
