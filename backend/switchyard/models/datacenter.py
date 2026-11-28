"""Floor plans for the TIA-606-C datacenter map."""

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from switchyard.core.db import Base
from switchyard.models import utcnow
from switchyard.models.inventory import Site

FEATURE_KINDS = ("cold_aisle", "hot_aisle", "cooling", "power", "structure", "door", "reserved")


class FloorPlan(Base):
    """One computer room (TIA-606-C floor space) laid out as a grid."""

    __tablename__ = "floor_plans"
    __table_args__ = (UniqueConstraint("site_id", "floor_space"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255))
    # TIA-606-C floor space identifier, e.g. "1A" (floor 1, room A).
    floor_space: Mapped[str] = mapped_column(String(8))
    # NetBox location of this room, used for racks whose ID has no floor space.
    location: Mapped[str | None] = mapped_column(String(255))
    first_column: Mapped[str] = mapped_column(String(3), default="A")
    column_count: Mapped[int] = mapped_column(Integer)
    first_row: Mapped[int] = mapped_column(Integer, default=1)
    row_count: Mapped[int] = mapped_column(Integer)
    # Cells that aren't rack positions: {"AJ04": "cold_aisle", ...}
    features: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    site: Mapped[Site] = relationship()
