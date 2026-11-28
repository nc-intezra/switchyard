import pytest

from switchyard.datacenter import tia
from tests.test_inventory import sync


@pytest.mark.parametrize(
    "value,expected",
    [
        ("1A.AJ05", ("1A", "AJ", 5)),
        ("1a.aj5", ("1A", "AJ", 5)),
        ("AJ05", (None, "AJ", 5)),
        (" 2B.BC12 ", ("2B", "BC", 12)),
    ],
)
def test_parse(value, expected):
    pos = tia.parse(value)
    assert (pos.floor_space, pos.column, pos.row) == expected


@pytest.mark.parametrize("value", [None, "", "R101", "1A-AJ05", "1A.05", "AJ", "1A.AJ05.2"])
def test_parse_rejects(value):
    assert tia.parse(value) is None


def test_columns():
    assert tia.column_index("A") == 0
    assert tia.column_index("Z") == 25
    assert tia.column_index("AA") == 26
    assert tia.column_index("AJ") == 35
    assert tia.column_label(35) == "AJ"
    assert tia.columns("Y", 4) == ["Y", "Z", "AA", "AB"]
    assert tia.parse("1A.AJ05").label() == "1A.AJ05"
    assert tia.parse("AJ5").label("1A") == "1A.AJ05"


def site_id(c, slug):
    return next(s["id"] for s in c.get("/api/sites", headers=c.viewer).json() if s["slug"] == slug)


def make_plan(c, **extra):
    body = {
        "site_id": site_id(c, "den-dc1"),
        "name": "Hall A",
        "floor_space": "1a",
        "location": "Hall A",
        "first_column": "AH",
        "column_count": 6,
        "first_row": 1,
        "row_count": 8,
        "features": {"AJ04": "cold_aisle", "ak4": "cold_aisle"},
    }
    body.update(extra)
    resp = c.post("/api/floor-plans", headers=c.admin, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_map_places_racks_from_netbox_facility_ids(inv):
    sync(inv)
    plan = make_plan(inv)
    assert plan["floor_space"] == "1A"
    assert plan["features"] == {"AJ04": "cold_aisle", "AK04": "cold_aisle"}
    assert plan["rack_count"] == 2

    m = inv.get(f"/api/floor-plans/{plan['id']}/map", headers=inv.viewer).json()
    assert m["columns"] == ["AH", "AI", "AJ", "AK", "AL", "AM"]
    assert m["rows"][:2] == ["01", "02"]
    racks = {r["name"]: r for r in m["racks"]}
    assert racks["R101"]["cell"] == "AJ05"
    assert racks["R101"]["label"] == "1A.AJ05"
    assert racks["R101"]["source"] == "netbox"
    assert {d["name"] for d in racks["R101"]["devices"]} == {
        "den-core-01",
        "den-acc-01",
        "den-edge-01",
    }
    # Devices are listed top of rack first.
    assert racks["R101"]["devices"][0]["rack_position"] == 40
    assert m["unplaced"] == []


def test_unplaced_racks_say_why(inv, netbox):
    netbox.racks.append(
        {"id": 12, "name": "R103", "site": {"id": 1}, "location": None, "facility_id": "B-7"}
    )
    netbox.racks.append(
        {"id": 13, "name": "R104", "site": {"id": 1}, "location": None, "facility_id": "1A.ZZ01"}
    )
    netbox.racks.append(
        {"id": 14, "name": "R105", "site": {"id": 1}, "location": None, "facility_id": "1A.AJ05"}
    )
    netbox.racks.append(
        {"id": 15, "name": "R106", "site": {"id": 1}, "location": None, "facility_id": "1A.AJ04"}
    )
    netbox.racks.append(
        {"id": 16, "name": "R107", "site": {"id": 1}, "location": None, "facility_id": None}
    )
    sync(inv)
    plan = make_plan(inv)
    m = inv.get(f"/api/floor-plans/{plan['id']}/map", headers=inv.viewer).json()
    why = {r["name"]: r["problem"] for r in m["unplaced"]}
    assert "isn't a TIA-606-C rack ID" in why["R103"]
    assert "outside the Hall A grid" in why["R104"]
    assert "already taken by R101" in why["R105"]
    assert "cold aisle" in why["R106"]
    assert "no grid position" in why["R107"]
    # Racks at other sites don't show up.
    assert "R201" not in why


def test_set_rack_position_in_switchyard(inv):
    sync(inv)
    plan = make_plan(inv)
    racks = {r["name"]: r for r in inv.get("/api/racks", headers=inv.viewer).json()}
    rid = racks["R102"]["id"]

    resp = inv.put(f"/api/racks/{rid}/position", headers=inv.viewer, json={"grid_position": "x"})
    assert resp.status_code == 403
    resp = inv.put(f"/api/racks/{rid}/position", headers=inv.admin, json={"grid_position": "nope"})
    assert resp.status_code == 422

    resp = inv.put(f"/api/racks/{rid}/position", headers=inv.admin, json={"grid_position": "ah2"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["cell"] == "AH02"
    assert resp.json()["source"] == "switchyard"
    assert resp.json()["floor_plan_id"] == plan["id"]

    sync(inv)  # a NetBox sync keeps the Switchyard position
    placed = inv.get(f"/api/racks/{rid}/placement", headers=inv.viewer).json()
    assert placed["cell"] == "AH02"

    resp = inv.put(f"/api/racks/{rid}/position", headers=inv.admin, json={"grid_position": None})
    assert resp.json()["cell"] == "AJ06"  # back to the NetBox facility ID
    assert resp.json()["source"] == "netbox"

    events = inv.get("/api/audit", headers=inv.admin).json()
    assert any(e["action"] == "rack.position" and e["target"] == "R102" for e in events)


def test_plan_crud_and_permissions(inv):
    sync(inv)
    body = {"site_id": site_id(inv, "ash-dc2"), "name": "Cage 4", "floor_space": "2B"}
    body |= {"first_column": "BA", "column_count": 5, "row_count": 15}
    assert inv.post("/api/floor-plans", headers=inv.viewer, json=body).status_code == 403
    plan = inv.post("/api/floor-plans", headers=inv.admin, json=body).json()
    assert plan["rack_count"] == 1  # R201 at 2B.BC12
    assert inv.post("/api/floor-plans", headers=inv.admin, json=body).status_code == 409

    bad = inv.post(
        "/api/floor-plans", headers=inv.admin, json=body | {"features": {"1A.AJ05": "power"}}
    )
    assert bad.status_code == 422

    resp = inv.patch(f"/api/floor-plans/{plan['id']}", headers=inv.admin, json={"row_count": 10})
    assert resp.json()["rack_count"] == 0  # row 12 is now outside the grid
    listed = inv.get("/api/floor-plans", headers=inv.viewer).json()
    assert [p["name"] for p in listed] == ["Cage 4"]
    assert listed[0]["site_name"] == "Ashburn DC2"
    resp = inv.delete(f"/api/floor-plans/{plan['id']}", headers=inv.admin)
    assert resp.status_code == 204
    assert inv.get(f"/api/floor-plans/{plan['id']}/map", headers=inv.viewer).status_code == 404
