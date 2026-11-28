from tests.conftest import ADMIN_PASSWORD, login


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_metrics_requires_an_api_token(client, viewer_headers):
    resp = client.get("/metrics")
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"].startswith("Bearer")
    assert client.get("/metrics", headers=bearer("sy_wrong")).status_code == 401
    # A GUI session token is not an API token.
    assert client.get("/metrics", headers=viewer_headers).status_code == 401


def test_generate_view_and_scrape(client, viewer_headers):
    assert client.get("/api/auth/me/api-token", headers=viewer_headers).json() is None

    resp = client.post("/api/auth/me/api-token", headers=viewer_headers)
    assert resp.status_code == 201
    created = resp.json()
    token = created["token"]
    assert token.startswith("sy_") and len(token) > 40
    assert created["prefix"] == token[:10]

    info = client.get("/api/auth/me/api-token", headers=viewer_headers).json()
    assert info["prefix"] == created["prefix"]
    assert "token" not in info
    assert info["last_used_at"] is None

    assert client.get("/metrics", headers=bearer(token)).status_code == 200
    info = client.get("/api/auth/me/api-token", headers=viewer_headers).json()
    assert info["last_used_at"] is not None

    # An API token only opens /metrics, not the rest of the API.
    assert client.get("/api/auth/me", headers=bearer(token)).status_code == 401


def test_token_is_stored_hashed(client, viewer_headers):
    from switchyard.models import ApiToken

    token = client.post("/api/auth/me/api-token", headers=viewer_headers).json()["token"]
    with client.app.state.db.sessionmaker() as db:
        row = db.query(ApiToken).one()
        assert row.token_hash != token
        assert token not in row.token_hash
        assert len(row.token_hash) == 64


def test_regenerate_replaces_the_old_token(client, viewer_headers):
    old = client.post("/api/auth/me/api-token", headers=viewer_headers).json()["token"]
    new = client.post("/api/auth/me/api-token", headers=viewer_headers).json()["token"]
    assert old != new
    assert client.get("/metrics", headers=bearer(old)).status_code == 401
    assert client.get("/metrics", headers=bearer(new)).status_code == 200


def test_revoke(client, viewer_headers):
    token = client.post("/api/auth/me/api-token", headers=viewer_headers).json()["token"]
    assert client.delete("/api/auth/me/api-token", headers=viewer_headers).status_code == 204
    assert client.get("/metrics", headers=bearer(token)).status_code == 401
    assert client.get("/api/auth/me/api-token", headers=viewer_headers).json() is None
    assert client.delete("/api/auth/me/api-token", headers=viewer_headers).status_code == 404


def test_disabled_user_token_stops_working(client, admin_headers, viewer_headers):
    token = client.post("/api/auth/me/api-token", headers=viewer_headers).json()["token"]
    viewer = next(
        u
        for u in client.get("/api/users", headers=admin_headers).json()
        if u["username"] == "viewer"
    )
    client.patch(f"/api/users/{viewer['id']}", json={"is_active": False}, headers=admin_headers)
    assert client.get("/metrics", headers=bearer(token)).status_code == 401


def test_admin_can_revoke_another_users_token(client, admin_headers, viewer_headers):
    token = client.post("/api/auth/me/api-token", headers=viewer_headers).json()["token"]
    users = client.get("/api/users", headers=admin_headers).json()
    viewer = next(u for u in users if u["username"] == "viewer")
    admin = next(u for u in users if u["username"] == "admin")
    # Viewers can't revoke someone else's.
    assert (
        client.delete(f"/api/users/{admin['id']}/api-token", headers=viewer_headers).status_code
        == 403
    )
    resp = client.delete(f"/api/users/{viewer['id']}/api-token", headers=admin_headers)
    assert resp.status_code == 204
    assert client.get("/metrics", headers=bearer(token)).status_code == 401


def test_token_changes_are_audited_without_the_secret(client, admin_headers, viewer_headers):
    first = client.post("/api/auth/me/api-token", headers=viewer_headers).json()
    second = client.post("/api/auth/me/api-token", headers=viewer_headers).json()
    client.delete("/api/auth/me/api-token", headers=viewer_headers)
    events = client.get("/api/audit", headers=login(client, "admin", ADMIN_PASSWORD)).json()
    tokens = [e for e in events if e["action"].startswith("api_token.")]
    assert [e["action"] for e in reversed(tokens)] == [
        "api_token.create",
        "api_token.regenerate",
        "api_token.revoke",
    ]
    assert all(e["actor"] == "viewer" and e["target"] == "viewer" for e in tokens)
    assert tokens[0]["detail"] == {"prefix": second["prefix"]}
    assert first["token"] not in str(events) and second["token"] not in str(events)
