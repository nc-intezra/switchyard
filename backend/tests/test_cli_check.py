"""`switchyard check` and running migrations with awkward database URLs."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from pydantic import SecretStr

from switchyard.cli import check
from switchyard.core import config as config_module
from switchyard.core.config import Settings
from switchyard.core.db import Database
from switchyard.models import AuthSource, Role, User

BACKEND = Path(__file__).resolve().parent.parent
# Nothing listens here, so the API check fails fast.
NO_API = "http://127.0.0.1:9"


def migrate(url: str, monkeypatch) -> None:
    monkeypatch.setenv("SWITCHYARD_DATABASE_URL", url)
    config_module.get_settings.cache_clear()
    try:
        command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
    finally:
        config_module.get_settings.cache_clear()


def settings(url: str, **values) -> Settings:
    return Settings(
        _env_file=None,
        database_url=url,
        secret_key=SecretStr("a-real-secret-key"),
        credential_key=SecretStr("x"),
        **values,
    )


def test_migrations_accept_percent_encoded_url(tmp_path, monkeypatch):
    # A password like p@ss goes in the URL as p%40ss; configparser used to reject the %.
    url = f"sqlite:///{tmp_path}/p%40ss.db"
    migrate(url, monkeypatch)
    assert list(tmp_path.glob("*.db"))


def test_check_reports_placeholder_password_and_unreachable_db(capsys):
    url = "postgresql+psycopg://switchyard:CHANGE-ME@127.0.0.1:9/switchyard"
    assert check(settings(url), NO_API) == 1
    out = capsys.readouterr().out
    assert "CHANGE-ME placeholder" in out
    assert "Can't connect to the database" in out
    assert "CHANGE-ME" not in out.split("placeholder")[1]  # the password isn't echoed
    assert "API not answering" in out


def test_check_reports_missing_tables(tmp_path, capsys):
    url = f"sqlite:///{tmp_path}/empty.db"
    assert check(settings(url), NO_API) == 1
    assert "no Switchyard tables yet" in capsys.readouterr().out


def test_check_reports_nobody_can_sign_in(tmp_path, monkeypatch, capsys):
    url = f"sqlite:///{tmp_path}/fresh.db"
    migrate(url, monkeypatch)
    check(settings(url), NO_API)
    out = capsys.readouterr().out
    assert "[ ok ] Migrations applied" in out
    assert "Nobody can sign in" in out

    check(
        settings(
            url,
            bootstrap_admin_username="admin",
            bootstrap_admin_password=SecretStr("pw"),
        ),
        NO_API,
    )
    assert "first admin will be created" in capsys.readouterr().out


def test_check_counts_admins(tmp_path, monkeypatch, capsys):
    url = f"sqlite:///{tmp_path}/admins.db"
    migrate(url, monkeypatch)
    with Database(url).sessionmaker() as session:
        session.add(User(username="admin", source=AuthSource.local, role=Role.admin))
        session.commit()
    check(settings(url), NO_API)
    assert "1 local admin account(s)" in capsys.readouterr().out
