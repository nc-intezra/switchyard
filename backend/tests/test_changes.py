import pytest
from pydantic import SecretStr
from sqlalchemy import select

from switchyard.auth.passwords import hash_password
from switchyard.changes.service import InlineExecutor
from switchyard.core.secrets import generate_key
from switchyard.models import AuditEvent, AuthSource, Change, ChangeTarget, Role, User
from tests.conftest import ADMIN_PASSWORD, VIEWER_PASSWORD, build_client, login, make_settings
from tests.fake_devices import FakeNetwork

OPERATOR_PASSWORD = "operator-password-123"
DEVICE_PASSWORD = "device-password-very-secret"


@pytest.fixture
def net():
    return FakeNetwork()


@pytest.fixture
def c(net, request):
    # The shared in-memory test database has one connection, so work one device at a
    # time; test_concurrent_devices uses a file database to run devices in parallel.
    db_url = "sqlite://"
    if getattr(request, "param", None) == "file":
        db_url = f"sqlite:///{request.getfixturevalue('tmp_path') / 'changes.db'}"
    settings = make_settings(
        credential_key=SecretStr(generate_key()),
        database_url=db_url,
        change_concurrency=1 if db_url == "sqlite://" else 5,
    )
    with build_client(settings) as client:
        client.app.state.jobs = InlineExecutor()
        client.app.state.driver_factory = net.factory
        with client.app.state.db.sessionmaker() as db:
            db.add(
                User(
                    username="op",
                    source=AuthSource.local,
                    password_hash=hash_password(OPERATOR_PASSWORD),
                    role=Role.operator,
                )
            )
            db.commit()
        client.admin = login(client, "admin", ADMIN_PASSWORD)
        client.op = login(client, "op", OPERATOR_PASSWORD)
        client.viewer = login(client, "viewer", VIEWER_PASSWORD)
        cred = client.post(
            "/api/credentials",
            headers=client.admin,
            json={"name": "lab", "username": "netops", "password": DEVICE_PASSWORD},
        )
        assert cred.status_code == 201, cred.text
        client.cred_id = cred.json()["id"]
        yield client


def add_device(c, name, platform="cisco_ios", host=None, credential=True, role="leaf"):
    resp = c.post(
        "/api/devices",
        headers=c.admin,
        json={
            "name": name,
            "host": host or f"{name}.lab",
            "platform": platform,
            "role": role,
            "credential_id": c.cred_id if credential else None,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def create(c, device_ids=(), **extra):
    body = {"title": "Add NTP", "candidate": "ntp server 10.0.0.1", "device_ids": list(device_ids)}
    body.update(extra)
    resp = c.post("/api/changes", headers=c.op, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def act(c, change, action, expect=200):
    resp = c.post(f"/api/changes/{change['id']}/{action}", headers=c.op)
    assert resp.status_code == expect, resp.text
    return resp.json()


def targets(change):
    return {t["device_name"]: t for t in change["targets"]}


def audit(c, action=None):
    with c.app.state.db.sessionmaker() as db:
        query = select(AuditEvent).order_by(AuditEvent.id)
        if action:
            query = query.where(AuditEvent.action == action)
        return list(db.scalars(query))


def test_platform_capabilities(c):
    resp = c.get("/api/platforms", headers=c.viewer)
    caps = {p["platform"]: p for p in resp.json()}
    assert caps["juniper_junos"]["commit_confirm"] is True
    assert caps["cisco_nxos"]["commit_confirm"] is False
    assert caps["extreme_exos"]["rollback"] is False
    assert caps["extreme_exos"]["replace"] is False
    assert caps["unifi_os"]["supported"] is False


def test_dry_run_apply_and_audit(c, net):
    a, b = add_device(c, "sw1"), add_device(c, "sw2")
    net.device("sw2.lab").config.append("ntp server 10.0.0.1")  # already there
    change = create(c, [a, b])
    assert change["status"] == "draft"

    change = act(c, change, "dry-run")
    assert change["status"] == "ready"
    t = targets(change)
    assert t["sw1"]["status"] == "changes"
    assert t["sw1"]["dry_run_diff"] == "+ ntp server 10.0.0.1"
    assert t["sw2"]["status"] == "no_changes"
    assert net.device("sw1.lab").config == ["hostname x"]  # dry-run changes nothing

    change = act(c, change, "apply")
    assert change["status"] == "applied"
    assert change["applied_by"] == "op"
    t = targets(change)
    assert t["sw1"]["status"] == "applied"
    assert t["sw1"]["has_previous_config"] is True
    assert t["sw2"]["status"] == "no_changes"
    assert "ntp server 10.0.0.1" in net.device("sw1.lab").config
    assert net.device("sw1.lab").logins[-1] == ("netops", DEVICE_PASSWORD)

    [device_event] = audit(c, "change.apply.device")
    assert device_event.actor == "op"
    assert device_event.target == "sw1"
    assert device_event.outcome == "success"
    assert device_event.detail["diff"] == "+ ntp server 10.0.0.1"
    [summary] = audit(c, "change.apply")
    assert summary.detail["status"] == "applied"
    assert [e.action for e in audit(c) if e.action.startswith("change.")] == [
        "change.create",
        "change.dry_run",
        "change.apply.device",
        "change.apply",
    ]


def test_device_password_never_reaches_the_audit_log_or_api(c, net):
    change = create(c, [add_device(c, "sw1")])
    act(c, change, "dry-run")
    change = act(c, change, "apply")
    for event in audit(c):
        assert DEVICE_PASSWORD not in str(event.detail)
        assert DEVICE_PASSWORD not in (event.message or "")
    assert DEVICE_PASSWORD not in c.get(f"/api/changes/{change['id']}", headers=c.viewer).text
    with c.app.state.db.sessionmaker() as db:
        row = db.scalar(select(ChangeTarget))
        assert b"hostname x" not in row.previous_config_encrypted  # stored encrypted


def test_apply_needs_a_dry_run_and_an_operator(c):
    change = create(c, [add_device(c, "sw1")])
    act(c, change, "apply", expect=409)
    resp = c.post(f"/api/changes/{change['id']}/dry-run", headers=c.viewer)
    assert resp.status_code == 403
    resp = c.post("/api/changes", headers=c.viewer, json={"title": "x", "candidate": "y"})
    assert resp.status_code == 403


def test_nothing_to_apply(c, net):
    a = add_device(c, "sw1")
    net.device("sw1.lab").config.append("ntp server 10.0.0.1")
    change = act(c, create(c, [a]), "dry-run")
    act(c, change, "apply", expect=409)


def test_drift_since_dry_run_is_not_applied(c, net):
    a = add_device(c, "sw1")
    change = act(c, create(c, [a]), "dry-run")
    net.device("sw1.lab").config.append("ntp server 10.0.0.1")  # someone else did it
    change = act(c, change, "apply")
    t = targets(change)["sw1"]
    assert t["status"] == "drifted"
    assert "changed since the dry-run" in t["error"]
    assert change["status"] == "failed"
    assert audit(c, "change.apply.device")[0].outcome == "failure"


def test_device_errors_are_per_device(c, net):
    ids = [add_device(c, "sw1"), add_device(c, "sw2"), add_device(c, "nocred", credential=False)]
    net.device("sw2.lab").unreachable = True
    change = act(c, create(c, ids), "dry-run")
    t = targets(change)
    assert t["sw1"]["status"] == "changes"
    assert t["sw2"]["status"] == "diff_failed"
    assert "timed out" in t["sw2"]["error"]
    assert t["nocred"]["status"] == "diff_failed"
    assert "no credential" in t["nocred"]["error"]
    assert audit(c, "change.dry_run")[0].outcome == "failure"
    change = act(c, change, "apply")
    assert targets(change)["sw1"]["status"] == "applied"


def test_stop_on_failure_skips_remaining_devices(c, net):
    ids = [add_device(c, "sw1"), add_device(c, "sw2"), add_device(c, "sw3")]
    net.device("sw1.lab").reject = True
    change = act(c, create(c, ids), "dry-run")
    change = act(c, change, "apply")
    t = targets(change)
    assert t["sw1"]["status"] == "apply_failed"
    assert "Invalid input" in t["sw1"]["error"]
    assert t["sw2"]["status"] == "skipped"
    assert t["sw3"]["status"] == "skipped"
    assert change["status"] == "failed"


def test_continue_on_failure_is_partially_applied(c, net):
    ids = [add_device(c, "sw1"), add_device(c, "sw2")]
    net.device("sw1.lab").reject = True
    change = act(c, create(c, ids, stop_on_failure=False), "dry-run")
    change = act(c, change, "apply")
    assert targets(change)["sw2"]["status"] == "applied"
    assert change["status"] == "partially_applied"


def test_rollback_restores_previous_config(c, net):
    a = add_device(c, "sw1")
    change = act(c, act(c, create(c, [a]), "dry-run"), "apply")
    change = act(c, change, "rollback")
    assert change["status"] == "rolled_back"
    assert change["rolled_back_by"] == "op"
    t = targets(change)["sw1"]
    assert t["status"] == "rolled_back"
    assert t["rollback_diff"] == "- ntp server 10.0.0.1"
    assert net.device("sw1.lab").config == ["hostname x"]
    assert audit(c, "change.rollback.device")[0].outcome == "success"
    assert audit(c, "change.rollback")[0].outcome == "success"
    act(c, change, "rollback", expect=409)


def test_rollback_skips_platforms_without_rollback(c, net):
    exos = add_device(c, "exos1", platform="extreme_exos")
    change = act(c, act(c, create(c, [exos]), "dry-run"), "apply")
    resp = c.post(f"/api/changes/{change['id']}/rollback", headers=c.op)
    assert resp.status_code == 409
    assert "roll back automatically" in resp.json()["detail"]

    ios = add_device(c, "ios1")
    exos2 = add_device(c, "exos2", platform="extreme_exos")
    change = act(c, act(c, create(c, [ios, exos2]), "dry-run"), "apply")
    change = act(c, change, "rollback")
    t = targets(change)
    assert t["ios1"]["status"] == "rolled_back"
    assert t["exos2"]["status"] == "applied"  # left as it is
    assert change["status"] == "rolled_back"


def test_commit_confirm(c, net):
    a = add_device(c, "j1", platform="juniper_junos")
    change = create(c, [a], confirm_timeout=300)
    change = act(c, act(c, change, "dry-run"), "apply")
    assert change["status"] == "pending_confirm"
    assert change["confirm_deadline"] is not None
    assert targets(change)["j1"]["status"] == "pending_confirm"
    assert net.device("j1.lab").pending == ["hostname x"]
    change = act(c, change, "confirm")
    assert change["status"] == "applied"
    assert net.device("j1.lab").pending is None
    assert audit(c, "change.confirm.device")[0].outcome == "success"


def test_unconfirmed_change_expires(c, net):
    a = add_device(c, "j1", platform="juniper_junos")
    change = act(c, act(c, create(c, [a], confirm_timeout=60), "dry-run"), "apply")
    from datetime import timedelta

    from switchyard.models import utcnow

    with c.app.state.db.sessionmaker() as db:
        row = db.get(Change, change["id"])
        row.confirm_deadline = utcnow() - timedelta(seconds=1)
        db.commit()
    change = c.get(f"/api/changes/{change['id']}", headers=c.viewer).json()
    assert change["status"] == "rolled_back"
    assert targets(change)["j1"]["status"] == "rolled_back"
    assert len(audit(c, "change.confirm_expired")) == 1
    act(c, change, "confirm", expect=409)


def test_commit_confirm_and_replace_are_checked_per_platform(c):
    nx = add_device(c, "nx1", platform="cisco_nxos")
    exos = add_device(c, "exos1", platform="extreme_exos")
    body = {"title": "t", "candidate": "x", "device_ids": [nx], "confirm_timeout": 120}
    resp = c.post("/api/changes", headers=c.op, json=body)
    assert resp.status_code == 400
    assert "commit-confirm" in resp.json()["detail"]
    body = {"title": "t", "candidate": "x", "device_ids": [exos], "mode": "replace"}
    resp = c.post("/api/changes", headers=c.op, json=body)
    assert resp.status_code == 400
    assert "replace" in resp.json()["detail"]
    body = {"title": "t", "candidate": "x", "device_ids": [nx], "confirm_timeout": 90}
    assert c.post("/api/changes", headers=c.op, json=body).status_code == 400


def test_change_by_group(c, net):
    add_device(c, "leaf1", role="leaf")
    add_device(c, "leaf2", role="leaf")
    add_device(c, "spine1", role="spine")
    group = c.post(
        "/api/groups", headers=c.admin, json={"name": "leaves", "filters": {"role": ["leaf"]}}
    ).json()
    change = create(c, group_id=group["id"])
    assert change["group_name"] == "leaves"
    assert sorted(targets(change)) == ["leaf1", "leaf2"]
    listed = c.get("/api/changes", headers=c.viewer).json()
    assert listed[0]["device_count"] == 2


def test_create_validation(c):
    resp = c.post("/api/changes", headers=c.op, json={"title": "t", "candidate": "x"})
    assert resp.status_code == 400
    resp = c.post(
        "/api/changes", headers=c.op, json={"title": "t", "candidate": "x", "device_ids": [999]}
    )
    assert resp.status_code == 400
    assert c.get("/api/changes/999", headers=c.viewer).status_code == 404


@pytest.mark.parametrize("c", ["file"], indirect=True)
def test_concurrent_devices(c, net):
    names = [f"sw{i}" for i in range(8)]
    ids = [add_device(c, n) for n in names]
    net.device("sw3.lab").unreachable = True
    change = act(c, create(c, ids, stop_on_failure=False), "dry-run")
    t = targets(change)
    assert t["sw3"]["status"] == "diff_failed"
    assert sum(x["status"] == "changes" for x in t.values()) == 7
    change = act(c, change, "apply")
    assert change["status"] == "partially_applied"  # sw3 never got it
    assert sum(x["status"] == "applied" for x in targets(change).values()) == 7
    assert len(audit(c, "change.apply.device")) == 7


def test_restart_marks_running_changes_failed(c):
    from switchyard.changes.service import recover_interrupted
    from switchyard.models import ChangeStatus, TargetStatus

    change = create(c, [add_device(c, "sw1")])
    with c.app.state.db.sessionmaker() as db:
        row = db.get(Change, change["id"])
        row.status = ChangeStatus.applying
        row.targets[0].status = TargetStatus.applying
        db.commit()
        assert recover_interrupted(db) == 1
    change = c.get(f"/api/changes/{change['id']}", headers=c.viewer).json()
    assert change["status"] == "failed"
    assert targets(change)["sw1"]["status"] == "apply_failed"
    assert "restarted" in targets(change)["sw1"]["error"]
