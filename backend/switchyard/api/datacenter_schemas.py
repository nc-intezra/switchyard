from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from switchyard.datacenter import tia
from switchyard.drivers.base import Platform

FeatureKind = Literal[
    "cold_aisle", "hot_aisle", "cooling", "power", "structure", "door", "reserved"
]


def _check_features(value: dict[str, str] | None) -> dict[str, str] | None:
    if value is None:
        return None
    out = {}
    for cell, kind in value.items():
        pos = tia.parse(cell)
        if pos is None or pos.floor_space:
            raise ValueError(f"{cell!r} isn't a grid cell like AJ05")
        out[pos.cell] = kind
    return out


class FloorPlanBase(BaseModel):
    location: str | None = Field(default=None, max_length=255)
    first_column: str = Field(default="A", pattern=r"^[A-Za-z]{1,2}$")
    column_count: int = Field(ge=1, le=100)
    first_row: int = Field(default=1, ge=0, le=98)
    row_count: int = Field(ge=1, le=99)
    features: dict[str, FeatureKind] = Field(default_factory=dict)

    @field_validator("first_column")
    @classmethod
    def upper(cls, v: str) -> str:
        return v.upper()

    @field_validator("features")
    @classmethod
    def cells(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        return _check_features(v)


class FloorPlanCreate(FloorPlanBase):
    site_id: int
    name: str = Field(min_length=1, max_length=255)
    floor_space: str = Field(pattern=r"^[0-9A-Za-z]{1,8}$")

    @field_validator("floor_space")
    @classmethod
    def fs_upper(cls, v: str) -> str:
        return v.upper()


class FloorPlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    location: str | None = Field(default=None, max_length=255)
    first_column: str | None = Field(default=None, pattern=r"^[A-Za-z]{1,2}$")
    column_count: int | None = Field(default=None, ge=1, le=100)
    first_row: int | None = Field(default=None, ge=0, le=98)
    row_count: int | None = Field(default=None, ge=1, le=99)
    features: dict[str, FeatureKind] | None = None

    @field_validator("first_column")
    @classmethod
    def upper(cls, v: str | None) -> str | None:
        return v.upper() if v else v

    @field_validator("features")
    @classmethod
    def cells(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        return _check_features(v)


class FloorPlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    site_id: int
    site_name: str = ""
    name: str
    floor_space: str
    location: str | None
    first_column: str
    column_count: int
    first_row: int
    row_count: int
    features: dict[str, str]
    created_at: datetime
    rack_count: int = 0


class MapDevice(BaseModel):
    id: int
    name: str
    platform: Platform | None
    role: str | None
    rack_position: float | None
    has_credential: bool


class MapRack(BaseModel):
    id: int
    name: str
    location: str | None
    facility_id: str | None
    grid_position: str | None
    u_height: int | None
    cell: str | None
    label: str | None  # full TIA-606-C ID, e.g. 1A.AJ05
    source: str | None
    problem: str | None
    floor_plan_id: int | None
    devices: list[MapDevice]


class FloorPlanMap(BaseModel):
    plan: FloorPlanOut
    columns: list[str]
    rows: list[str]
    racks: list[MapRack]
    # Racks at this site that aren't on any plan, with the reason.
    unplaced: list[MapRack]


class RackPosition(BaseModel):
    # A TIA-606-C rack ID like 1A.AJ05 (or AJ05); null goes back to the NetBox facility ID.
    grid_position: str | None = Field(default=None, max_length=32)

    @field_validator("grid_position")
    @classmethod
    def valid(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        pos = tia.parse(v)
        if pos is None:
            raise ValueError("use a TIA-606-C rack ID such as 1A.AJ05")
        return pos.label()
