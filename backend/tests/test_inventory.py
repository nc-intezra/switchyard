import pytest
from pydantic import SecretStr
from sqlalchemy import select

from switchyard.core.secrets import SecretBox, generate_key
from switchyard.models import Credential
from tests.conftest import ADMIN_PASSWORD, VIEWER_PASSWORD, build_client, login, make_settings
from tests.fake_netbox import TOKEN, FakeNetBox

KEY = generate_key()


@pytest.fixture
def netbox():
    return FakeNetBox()


@pytest.fixture
def inv(netbox):
    settings = make_settings(
        credential_key=SecretStr(KEY),
        netbox_url="https://netbox.test",
        netbox_token=SecretStr(TOKEN),
        netbox_sync_interval_minutes=0,
    )
    with build_client(settings) as c:
        c.app.state.netbox_transport = netbox.transport()
        c.admin = login(c, "admin", ADMIN_PASSWORD)
        c.viewer = login(c, "viewer", VIEWER_PASSWORD)
        yield c


def sync(c):
    resp = c.post("/api/inventory/sync", headers=c.admin)
    assert resp.status_code == 200, resp.text
    return resp.json()


def devices(c, **params):
    resp = c.get("/api/devices", headers=c.viewer, params=params)
    assert resp.status_code == 200, resp.text
    return {d["name"]: d for d in resp.json()}


# --- NetBox sync ---------------------------------------------------------------


def test_sync_imports_sites_racks_and_devices(inv, netbox):
    netbox_page = 3
    from switchyard.inventory.netbox import NetBoxClient

    NetBoxClient.page_size = netbox_page  # force pagination
    try:
        run = sync(inv)
    finally:
        NetBoxClient.page_size = 500
    assert run["outcome"] == "success"
    counts = run["counts"]
    assert counts["sites"] == 2
    assert counts["racks"] == 3
    # 11 in NetBox: one is unnamed, one is "planned" (imported), so 10 named.
    assert counts["devices_added"] == 10
    assert counts["devices_skipped_unnamed"] == 1
    assert counts["unmapped_platforms"] == ["arista-eos"]

    devs = devices(inv)
    core = devs["den-core-01"]
    assert core["host"] == "10.10.0.1"
    assert core["platform"] == "cisco_nxos"
    assert core["role"] == "core-switch"
    assert core["site"]["slug"] == "den-dc1"
    assert core["rack"]["name"] == "R101"
    assert core["rack"]["location"] == "Hall A"
    assert core["rack"]["facility_id"] == "1A.AJ05"
    assert core["tags"] == ["enclave-red"]
    assert devs["den-acc-01"]["platform"] == "cisco_ios"
    assert devs["den-acc-02"]["platform"] == "extreme_exos"
    assert devs["den-fw-01"]["platform"] == "netgate_tnsr"
    assert devs["ash-ap-ctrl"]["platform"] == "unifi_os"
    assert devs["ash-lab-01"]["platform"] is None
    assert devs["ash-lab-01"]["netbox_platform"] == "arista-eos"


def test_resync_updates_and_marks_removed(inv, netbox):
    sync(inv)
    netbox.devices = [d for d in netbox.devices if d["name"] != "den-acc-02"]
    netbox.devices[0]["primary_ip"] = {"address": "10.10.0.101/24"}
    run = sync(inv)
    assert run["counts"]["devices_added"] == 0
    assert run["counts"]["devices_removed"] == 1

    devs = devices(inv)
    assert "den-acc-02" not in devs
    assert devs["den-core-01"]["host"] == "10.10.0.101"
    removed = devices(inv, include_removed=True)["den-acc-02"]
    assert removed["removed_from_source_at"] is not None

    # It comes back if it reappears in NetBox.
    netbox.devices.append(FakeNetBox().devices[3])
    sync(inv)
    assert "den-acc-02" in devices(inv)


def test_custom_platform_map(netbox):
    settings = make_settings(
        netbox_url="https://netbox.test",
        netbox_token=SecretStr(TOKEN),
        netbox_platform_map={"Arista_EOS": "juniper_junos"},
        netbox_sync_interval_minutes=0,
    )
    with build_client(settings) as c:
        c.app.state.netbox_transport = netbox.transport()
        c.admin = login(c, "admin", ADMIN_PASSWORD)
        c.viewer = c.admin
        sync(c)
        assert devices(c)["ash-lab-01"]["platform"] == "juniper_junos"


def test_sync_with_bad_token_fails_cleanly_and_is_audited(inv, netbox):
    inv.app.state.settings.netbox_token = SecretStr("wrong")
    run = sync(inv)
    assert run["outcome"] == "failure"
    assert "token" in run["error"]
    assert devices(inv) == {}
    events = inv.get("/api/audit?action=inventory.sync", headers=inv.viewer).json()
    assert events[0]["outcome"] == "failure"
    status = inv.get("/api/inventory/status", headers=inv.viewer).json()
    assert status["last_sync"]["outcome"] == "failure"
    # The lock is released: a later good sync works.
    inv.app.state.settings.netbox_token = SecretStr(TOKEN)
    assert sync(inv)["outcome"] == "success"


def test_viewer_cannot_sync(inv):
    assert inv.post("/api/inventory/sync", headers=inv.viewer).status_code == 403


def test_inventory_status(inv):
    status = inv.get("/api/inventory/status", headers=inv.viewer).json()
    assert status["netbox_configured"] is True
    assert status["credential_key_configured"] is True
    assert status["last_sync"] is None


# --- Credentials ----------------------------------------------------------------


def make_credential(c, name="netops-ssh", password="s3cret-pass", enable="en-secret"):
    resp = c.post(
        "/api/credentials",
        headers=c.admin,
        json={"name": name, "username": "netops", "password": password, "enable_secret": enable},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_credentials_are_encrypted_and_never_returned(inv):
    cred = make_credential(inv)
    assert cred["has_enable_secret"] is True
    assert "password" not in cred and "enable_secret" not in cred

    listed = inv.get("/api/credentials", headers=inv.admin)
    assert "s3cret-pass" not in listed.text and "en-secret" not in listed.text

    with inv.app.state.db.sessionmaker() as db:
        row = db.scalar(select(Credential))
        assert b"s3cret-pass" not in row.password_encrypted
        box = SecretBox(KEY)
        assert box.decrypt(row.password_encrypted) == "s3cret-pass"
        assert box.decrypt(row.enable_secret_encrypted) == "en-secret"

    audit = inv.get("/api/audit", headers=inv.viewer).text
    assert "s3cret-pass" not in audit and "en-secret" not in audit


def test_credential_update_and_clear_enable(inv):
    cred = make_credential(inv)
    resp = inv.patch(
        f"/api/credentials/{cred['id']}",
        headers=inv.admin,
        json={"password": "new-pass", "enable_secret": ""},
    )
    assert resp.status_code == 200
    assert resp.json()["has_enable_secret"] is False
    with inv.app.state.db.sessionmaker() as db:
        row = db.scalar(select(Credential))
        assert SecretBox(KEY).decrypt(row.password_encrypted) == "new-pass"
    assert "new-pass" not in inv.get("/api/audit", headers=inv.viewer).text


def test_viewer_cannot_see_credentials(inv):
    make_credential(inv)
    assert inv.get("/api/credentials", headers=inv.viewer).status_code == 403


def test_credentials_need_a_key():
    with build_client(make_settings()) as c:
        admin = login(c, "admin", ADMIN_PASSWORD)
        resp = c.post(
            "/api/credentials",
            headers=admin,
            json={"name": "x", "username": "u", "password": "p"},
        )
        assert resp.status_code == 503
        assert "SWITCHYARD_CREDENTIAL_KEY" in resp.json()["detail"]


def test_key_rotation():
    old, new = generate_key(), generate_key()
    token = SecretBox(old).encrypt("pw")
    both = SecretBox(f"{new},{old}")
    assert both.decrypt(token) == "pw"
    rotated = both.rotate(token)
    assert SecretBox(new).decrypt(rotated) == "pw"


def test_credential_in_use_cannot_be_deleted(inv):
    sync(inv)
    cred = make_credential(inv)
    dev = devices(inv)["den-core-01"]
    resp = inv.patch(
        f"/api/devices/{dev['id']}", headers=inv.admin, json={"credential_id": cred["id"]}
    )
    assert resp.status_code == 200
    assert resp.json()["credential"]["name"] == "netops-ssh"
    resp = inv.delete(f"/api/credentials/{cred['id']}", headers=inv.admin)
    assert resp.status_code == 409
    assert "den-core-01" in resp.json()["detail"]


# --- Devices ----------------------------------------------------------------------


def test_netbox_fields_are_read_only(inv):
    sync(inv)
    dev = devices(inv)["den-core-01"]
    resp = inv.patch(f"/api/devices/{dev['id']}", headers=inv.admin, json={"host": "1.2.3.4"})
    assert resp.status_code == 400
    resp = inv.patch(f"/api/devices/{dev['id']}", headers=inv.admin, json={"port": 2222})
    assert resp.status_code == 200
    # A sync doesn't undo Switchyard-owned fields.
    sync(inv)
    assert devices(inv)["den-core-01"]["port"] == 2222
    assert inv.delete(f"/api/devices/{dev['id']}", headers=inv.admin).status_code == 400


def test_local_devices(inv):
    resp = inv.post(
        "/api/devices",
        headers=inv.admin,
        json={"name": "lab-tnsr-01", "host": "192.0.2.10", "platform": "netgate_tnsr"},
    )
    assert resp.status_code == 201, resp.text
    dev = resp.json()
    assert dev["source"] == "local"
    # Sync leaves local devices alone.
    sync(inv)
    assert "lab-tnsr-01" in devices(inv)
    resp = inv.patch(f"/api/devices/{dev['id']}", headers=inv.admin, json={"host": "192.0.2.11"})
    assert resp.json()["host"] == "192.0.2.11"
    assert inv.delete(f"/api/devices/{dev['id']}", headers=inv.admin).status_code == 204
    assert "lab-tnsr-01" not in devices(inv)


def test_viewer_cannot_add_devices(inv):
    resp = inv.post(
        "/api/devices",
        headers=inv.viewer,
        json={"name": "x", "host": "192.0.2.1", "platform": "cisco_ios"},
    )
    assert resp.status_code == 403


def test_device_search(inv):
    sync(inv)
    assert set(devices(inv, q="enclave-red")) == {
        "den-core-01",
        "den-core-02",
        "den-edge-01",
        "ash-core-01",
    }
    assert set(devices(inv, q="10.20.0")) == {"ash-core-01"}


# --- Groups -----------------------------------------------------------------------


def test_groups_follow_netbox(inv, netbox):
    sync(inv)
    resp = inv.post(
        "/api/groups",
        headers=inv.admin,
        json={
            "name": "Denver red enclave",
            "filters": {"site": ["den-dc1"], "tag": ["enclave-red"]},
        },
    )
    assert resp.status_code == 201, resp.text
    group = resp.json()
    assert group["device_count"] == 3
    members = inv.get(f"/api/groups/{group['id']}/devices", headers=inv.viewer).json()
    assert {d["name"] for d in members} == {"den-core-01", "den-core-02", "den-edge-01"}

    # Retag a device in NetBox: it joins the group on the next sync.
    for d in netbox.devices:
        if d["name"] == "den-acc-01":
            d["tags"].append({"slug": "enclave-red", "name": "enclave-red"})
    sync(inv)
    groups = inv.get("/api/groups", headers=inv.viewer).json()
    assert groups[0]["device_count"] == 4


def test_group_filters_combine_and_pin(inv):
    sync(inv)
    resp = inv.post(
        "/api/groups/preview",
        headers=inv.viewer,
        json={"filters": {"role": ["core-switch", "edge-router"], "location": ["hall a"]}},
    )
    assert {d["name"] for d in resp.json()} == {"den-core-01", "den-core-02", "den-edge-01"}

    fw = devices(inv)["den-fw-01"]
    resp = inv.post(
        "/api/groups/preview",
        headers=inv.viewer,
        json={"filters": {"platform": ["juniper_junos"]}, "device_ids": [fw["id"]]},
    )
    assert {d["name"] for d in resp.json()} == {"den-edge-01", "ash-core-01", "den-fw-01"}


def test_empty_group_matches_nothing(inv):
    sync(inv)
    resp = inv.post("/api/groups/preview", headers=inv.viewer, json={"filters": {}})
    assert resp.json() == []


def test_unknown_filter_field_rejected(inv):
    resp = inv.post(
        "/api/groups", headers=inv.admin, json={"name": "bad", "filters": {"colour": ["red"]}}
    )
    assert resp.status_code == 422


def test_viewer_cannot_create_groups(inv):
    resp = inv.post("/api/groups", headers=inv.viewer, json={"name": "x"})
    assert resp.status_code == 403


def test_group_update_and_delete_are_audited(inv):
    group = inv.post("/api/groups", headers=inv.admin, json={"name": "g1"}).json()
    resp = inv.patch(
        f"/api/groups/{group['id']}", headers=inv.admin, json={"filters": {"role": ["firewall"]}}
    )
    assert resp.json()["filters"] == {"role": ["firewall"]}
    assert inv.delete(f"/api/groups/{group['id']}", headers=inv.admin).status_code == 204
    actions = [e["action"] for e in inv.get("/api/audit", headers=inv.viewer).json()]
    assert {"group.create", "group.update", "group.delete"} <= set(actions)


def test_scheduled_sync_runs_on_start(netbox):
    import time

    settings = make_settings(
        netbox_url="https://netbox.test",
        netbox_token=SecretStr(TOKEN),
        netbox_sync_interval_minutes=60,
    )
    client = build_client(settings)
    client.app.state.netbox_transport = netbox.transport()
    with client as c:
        viewer = login(c, "viewer", VIEWER_PASSWORD)
        for _ in range(50):
            last = c.get("/api/inventory/status", headers=viewer).json()["last_sync"]
            if last and last["outcome"] != "running":
                break
            time.sleep(0.1)
        assert last["trigger"] == "schedule"
        assert last["outcome"] == "success"


def test_cli_rotates_credentials(inv, monkeypatch, capsys):
    from switchyard import cli
    from switchyard.core.config import get_settings

    make_credential(inv)
    new = generate_key()
    settings = inv.app.state.settings.model_copy(
        update={"credential_key": SecretStr(f"{new},{KEY}")}
    )
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(cli, "Database", lambda url: inv.app.state.db)
    assert cli.main(["rotate-credentials"]) == 0
    assert "Re-encrypted 1" in capsys.readouterr().out
    with inv.app.state.db.sessionmaker() as db:
        row = db.scalar(select(Credential))
        assert SecretBox(new).decrypt(row.password_encrypted) == "s3cret-pass"
    get_settings.cache_clear()
