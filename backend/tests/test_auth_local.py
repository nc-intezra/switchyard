from switchyard import __version__
from tests.conftest import ADMIN_PASSWORD, VIEWER_PASSWORD, login


def test_health_and_openapi(client):
    assert client.get("/api/health").json() == {"status": "ok", "version": __version__}
    spec = client.get("/api/openapi.json").json()
    assert spec["info"]["title"] == "Switchyard"
    assert "/api/auth/login" in spec["paths"]


def test_bootstrap_admin_can_log_in(client, admin_headers):
    me = client.get("/api/auth/me", headers=admin_headers).json()
    assert me["username"] == "admin"
    assert me["role"] == "admin"
    assert me["source"] == "local"


def test_username_is_case_insensitive(client):
    login(client, "ADMIN", ADMIN_PASSWORD)


def test_wrong_password_is_rejected(client):
    resp = client.post("/api/auth/login", data={"username": "admin", "password": "nope"})
    assert resp.status_code == 401


def test_unknown_user_is_rejected(client):
    resp = client.post("/api/auth/login", data={"username": "ghost", "password": "x"})
    assert resp.status_code == 401


def test_requests_without_valid_token_are_rejected(client):
    assert client.get("/api/auth/me").status_code == 401
    bad = {"Authorization": "Bearer not-a-token"}
    assert client.get("/api/auth/me", headers=bad).status_code == 401


def test_viewer_cannot_manage_users(client, viewer_headers):
    assert client.get("/api/users", headers=viewer_headers).status_code == 403
    resp = client.post(
        "/api/users",
        headers=viewer_headers,
        json={"username": "x", "password": "long-enough-password"},
    )
    assert resp.status_code == 403


def test_admin_creates_and_disables_user(client, admin_headers):
    resp = client.post(
        "/api/users",
        headers=admin_headers,
        json={"username": "Ops1", "password": "operator-password-1", "role": "operator"},
    )
    assert resp.status_code == 201, resp.text
    user = resp.json()
    assert user["username"] == "ops1"
    assert user["role"] == "operator"

    ops_headers = login(client, "ops1", "operator-password-1")
    assert client.get("/api/auth/me", headers=ops_headers).status_code == 200

    resp = client.patch(
        f"/api/users/{user['id']}", headers=admin_headers, json={"is_active": False}
    )
    assert resp.status_code == 200
    # Existing tokens stop working and new logins fail.
    assert client.get("/api/auth/me", headers=ops_headers).status_code == 401
    resp = client.post(
        "/api/auth/login", data={"username": "ops1", "password": "operator-password-1"}
    )
    assert resp.status_code == 401


def test_duplicate_username_conflicts(client, admin_headers):
    body = {"username": "viewer", "password": "another-password-1"}
    assert client.post("/api/users", headers=admin_headers, json=body).status_code == 409


def test_short_password_rejected(client, admin_headers):
    body = {"username": "shorty", "password": "short"}
    assert client.post("/api/users", headers=admin_headers, json=body).status_code == 422


def test_admin_cannot_demote_self(client, admin_headers):
    me = client.get("/api/auth/me", headers=admin_headers).json()
    resp = client.patch(f"/api/users/{me['id']}", headers=admin_headers, json={"role": "viewer"})
    assert resp.status_code == 400


def test_logins_are_audited(client, viewer_headers):
    client.post("/api/auth/login", data={"username": "viewer", "password": "wrong"})
    events = client.get("/api/audit?action=auth.login", headers=viewer_headers).json()
    outcomes = [(e["actor"], e["outcome"]) for e in events]
    assert ("viewer", "failure") in outcomes
    assert ("viewer", "success") in outcomes
    # Passwords must never end up in the audit log.
    assert VIEWER_PASSWORD not in str(events)


def test_metrics_endpoint(client, viewer_headers):
    client.get("/api/auth/me", headers=viewer_headers)
    token = client.post("/api/auth/me/api-token", headers=viewer_headers).json()["token"]
    resp = client.get("/metrics", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    body = resp.text
    assert 'switchyard_logins_total{outcome="success",source="local"}' in body
    assert 'route="/api/auth/me"' in body
