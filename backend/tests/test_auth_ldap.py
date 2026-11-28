import pytest
from ldap3 import MOCK_SYNC, OFFLINE_AD_2012_R2, Connection, Server

from switchyard.auth.ldap import LdapAuthenticator
from tests.conftest import ADMIN_PASSWORD, build_client, login, make_settings

BASE = "ou=people,dc=corp,dc=example"
OPERATORS = "cn=netops,ou=groups,dc=corp,dc=example"
VIEWERS = "cn=netview,ou=groups,dc=corp,dc=example"
SERVICE_DN = "cn=svc-switchyard,ou=svc,dc=corp,dc=example"


def directory() -> Server:
    server = Server("mock-dc", get_info=OFFLINE_AD_2012_R2)
    conn = Connection(server, client_strategy=MOCK_SYNC)
    conn.bind()
    entries = {
        SERVICE_DN: {"userPassword": "svc-pass", "objectClass": "user", "sAMAccountName": "svc"},
        f"cn=Jo Engineer,{BASE}": {
            "userPassword": "jo-directory-pass",
            "objectClass": "user",
            "sAMAccountName": "jo",
            "displayName": "Jo Engineer",
            "mail": "jo@corp.example",
            "memberOf": [OPERATORS],
        },
        f"cn=Sam Nogroup,{BASE}": {
            "userPassword": "sam-directory-pass",
            "objectClass": "user",
            "sAMAccountName": "sam",
            "memberOf": ["cn=finance,ou=groups,dc=corp,dc=example"],
        },
        # Same name as the local bootstrap admin: the local account must win.
        f"cn=admin,{BASE}": {
            "userPassword": "directory-admin-pass",
            "objectClass": "user",
            "sAMAccountName": "admin",
            "memberOf": [VIEWERS],
        },
    }
    for dn, attrs in entries.items():
        conn.strategy.add_entry(dn, attrs)
    return server


@pytest.fixture
def ldap_client():
    settings = make_settings(
        ldap_enabled=True,
        ldap_bind_dn=SERVICE_DN,
        ldap_bind_password="svc-pass",
        ldap_user_base_dn=BASE,
        ldap_group_operator=OPERATORS,
        ldap_group_viewer=VIEWERS,
    )
    ldap = LdapAuthenticator(settings, server=directory(), client_strategy=MOCK_SYNC)
    with build_client(settings, ldap=ldap) as c:
        yield c


def test_directory_user_logs_in_with_group_role(ldap_client):
    headers = login(ldap_client, "jo", "jo-directory-pass")
    me = ldap_client.get("/api/auth/me", headers=headers).json()
    assert me["source"] == "ldap"
    assert me["role"] == "operator"
    assert me["display_name"] == "Jo Engineer"
    assert me["email"] == "jo@corp.example"


def test_directory_wrong_password(ldap_client):
    resp = ldap_client.post("/api/auth/login", data={"username": "jo", "password": "bad"})
    assert resp.status_code == 401


def test_directory_empty_password_is_not_an_anonymous_bind(ldap_client):
    resp = ldap_client.post("/api/auth/login", data={"username": "jo", "password": ""})
    assert resp.status_code in (401, 422)


def test_directory_user_without_mapped_group_is_denied(ldap_client):
    resp = ldap_client.post(
        "/api/auth/login", data={"username": "sam", "password": "sam-directory-pass"}
    )
    assert resp.status_code == 401


def test_filter_injection_does_not_match(ldap_client):
    resp = ldap_client.post("/api/auth/login", data={"username": "*", "password": "x"})
    assert resp.status_code == 401


def test_local_account_wins_over_directory(ldap_client):
    login(ldap_client, "admin", ADMIN_PASSWORD)
    resp = ldap_client.post(
        "/api/auth/login", data={"username": "admin", "password": "directory-admin-pass"}
    )
    assert resp.status_code == 401


def test_directory_password_and_role_are_not_editable(ldap_client):
    login(ldap_client, "jo", "jo-directory-pass")
    admin = login(ldap_client, "admin", ADMIN_PASSWORD)
    jo = next(
        u for u in ldap_client.get("/api/users", headers=admin).json() if u["username"] == "jo"
    )
    resp = ldap_client.patch(f"/api/users/{jo['id']}", headers=admin, json={"role": "admin"})
    assert resp.status_code == 400


def test_directory_down_returns_503():
    settings = make_settings(
        ldap_enabled=True,
        ldap_uri="ldap://127.0.0.1:1",
        ldap_timeout_seconds=1,
        ldap_bind_dn=SERVICE_DN,
        ldap_user_base_dn=BASE,
    )
    with build_client(settings) as c:
        resp = c.post("/api/auth/login", data={"username": "jo", "password": "x"})
        assert resp.status_code == 503
        # Local admin still works while the directory is down.
        login(c, "admin", ADMIN_PASSWORD)
