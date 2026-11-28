"""TIA-606-C rack identifiers.

A rack in a computer room is named after the floor space it is in and its grid
location: ``fs.XXYY``. ``fs`` is the floor space (for example ``1A``: floor 1,
room A), ``XX`` the grid column letters and ``YY`` the grid row number, so
``1A.AJ05`` is the rack at column AJ, row 05 of room 1A.

Columns count in letters (A..Z, AA..AZ, BA..), rows in numbers. Switchyard
accepts the floor-space prefix as optional so a NetBox facility ID of
``AJ05`` still places the rack when its room is known some other way.
"""

import re
from dataclasses import dataclass

_RACK_ID = re.compile(r"^(?:(?P<fs>[0-9A-Z]{1,8})\.)?(?P<col>[A-Z]{1,2})(?P<row>[0-9]{1,2})$")


@dataclass(frozen=True)
class GridPosition:
    floor_space: str | None
    column: str
    row: int

    @property
    def cell(self) -> str:
        return f"{self.column}{self.row:02d}"

    def label(self, floor_space: str | None = None) -> str:
        fs = self.floor_space or floor_space
        return f"{fs}.{self.cell}" if fs else self.cell


def parse(value: str | None) -> GridPosition | None:
    """Parse ``1A.AJ05`` or ``AJ05``; returns None if it isn't a grid position."""
    if not value:
        return None
    m = _RACK_ID.match(value.strip().upper())
    if not m:
        return None
    return GridPosition(m.group("fs"), m.group("col"), int(m.group("row")))


def column_index(label: str) -> int:
    """A -> 0, Z -> 25, AA -> 26 (bijective base 26)."""
    n = 0
    for ch in label.upper():
        if not "A" <= ch <= "Z":
            raise ValueError(f"not a column label: {label!r}")
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n - 1


def column_label(index: int) -> str:
    if index < 0:
        raise ValueError("column index must be 0 or more")
    out = ""
    n = index + 1
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(ord("A") + rem) + out
    return out


def columns(first: str, count: int) -> list[str]:
    start = column_index(first)
    return [column_label(start + i) for i in range(count)]


def rows(first: int, count: int) -> list[int]:
    return list(range(first, first + count))
