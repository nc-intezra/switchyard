import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from switchyard.auth.passwords import hash_password
from switchyard.core.config import Settings
from switchyard.core.db import Base
from switchyard.core.secrets import generate_key
from switchyard.main import create_app
from switchyard.models import AuthSource, Role, User
from tests.fake_netbox import TOKEN, FakeNetBox

ADMIN_PASSWORD = "admin-password-123"
VIEWER_PASSWORD = "viewer-password-123"


def make_settings(**overrides) -> Settings:
    values = {
        "database_url": "sqlite://",
        "secret_key": SecretStr("test-secret-key-that-is-long-enough-for-hs256"),
        "bootstrap_admin_username": "admin",
        "bootstrap_admin_password": SecretStr(ADMIN_PASSWORD),
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def build_client(settings: Settings, ldap=None) -> TestClient:
    app = create_app(settings, ldap=ldap)
    Base.metadata.create_all(app.state.db.engine)
    with app.state.db.sessionmaker() as db:
        db.add(
            User(
                username="viewer",
                source=AuthSource.local,
                password_hash=hash_password(VIEWER_PASSWORD),
                role=Role.viewer,
            )
        )
        db.commit()
    return TestClient(app)


@pytest.fixture
def client():
    with build_client(make_settings()) as c:
        yield c


def login(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", data={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def admin_headers(client):
    return login(client, "admin", ADMIN_PASSWORD)


@pytest.fixture
def viewer_headers(client):
    return login(client, "viewer", VIEWER_PASSWORD)


# --- Inventory: a client wired to a fake NetBox ------------------------------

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
