"""Admin commands: python -m switchyard.cli <command>"""

import argparse
import json
import sys
import urllib.request

from sqlalchemy import func, inspect, select
from sqlalchemy.engine import make_url

from switchyard.core.config import Settings, get_settings
from switchyard.core.db import Database
from switchyard.core.secrets import SecretBox, SecretsUnavailable, generate_key
from switchyard.models import AuthSource, Credential, Role, User

DEFAULT_API_URL = "http://127.0.0.1:8000"


def rotate_credentials() -> int:
    """Re-encrypt every stored credential with the first key in SWITCHYARD_CREDENTIAL_KEY."""
    settings = get_settings()
    key = settings.credential_key.get_secret_value() if settings.credential_key else None
    box = SecretBox(key)
    db = Database(settings.database_url)
    with db.sessionmaker() as session:
        creds = session.scalars(select(Credential)).all()
        try:
            for cred in creds:
                cred.password_encrypted = box.rotate(cred.password_encrypted)
                if cred.enable_secret_encrypted is not None:
                    cred.enable_secret_encrypted = box.rotate(cred.enable_secret_encrypted)
        except SecretsUnavailable as exc:
            session.rollback()
            print(f"error: {exc} (credential {cred.name!r}); nothing was changed", file=sys.stderr)
            return 1
        session.commit()
    print(f"Re-encrypted {len(creds)} credential(s) with the newest key.")
    return 0


def check(settings: Settings, api_url: str = DEFAULT_API_URL) -> int:
    """Check the settings, database and API, and say how to fix what's wrong.

    Returns 1 when something stops Switchyard from working, else 0.
    """
    failed = False

    def ok(msg: str) -> None:
        print(f"[ ok ] {msg}")

    def warn(msg: str, fix: str) -> None:
        print(f"[warn] {msg}\n       {fix}")

    def fail(msg: str, fix: str) -> None:
        nonlocal failed
        failed = True
        print(f"[FAIL] {msg}\n       {fix}")

    url = settings.database_url
    try:
        shown = make_url(url).render_as_string(hide_password=True)
    except Exception:
        shown = "(unparseable)"
    if "CHANGE-ME" in url:
        fail(
            "SWITCHYARD_DATABASE_URL still has the CHANGE-ME placeholder password",
            "Set the switchyard database user's password in it.",
        )
    if settings.secret_key.get_secret_value() in ("change-me", "@GENERATE@"):
        fail(
            "SWITCHYARD_SECRET_KEY isn't set",
            "Set it to a long random string, e.g. python3 -c 'import secrets; "
            "print(secrets.token_urlsafe(48))'.",
        )
    credential_key = settings.credential_key.get_secret_value() if settings.credential_key else ""
    if not credential_key or credential_key == "@GENERATE@":
        warn(
            "SWITCHYARD_CREDENTIAL_KEY isn't set, so device credentials can't be stored",
            "Set it to the output of: switchyard generate-key",
        )

    db = None
    try:
        db = Database(url)
        with db.engine.connect() as conn:
            tables = set(inspect(conn).get_table_names())
        ok(f"Database reachable at {shown}")
    except Exception as exc:
        reason = str(getattr(exc, "orig", None) or exc).strip().splitlines()[0]
        fail(
            f"Can't connect to the database at {shown}: {reason}",
            "Check PostgreSQL is running, the switchyard user and database exist, and the "
            "password in SWITCHYARD_DATABASE_URL is right (percent-encode @ : / % #).",
        )
        tables = None

    if tables is not None and db is not None:
        if "users" not in tables:
            fail(
                "The database has no Switchyard tables yet",
                "Run: sudo switchyard migrate (switchyard-api also does this when it starts).",
            )
        else:
            ok("Migrations applied")
            with db.sessionmaker() as session:
                admins = session.scalar(
                    select(func.count())
                    .select_from(User)
                    .where(User.source == AuthSource.local, User.role == Role.admin)
                )
            bootstrap = bool(
                settings.bootstrap_admin_username and settings.bootstrap_admin_password
            )
            if admins:
                ok(f"{admins} local admin account(s)")
            elif bootstrap:
                ok("A first admin will be created when switchyard-api starts")
            elif settings.ldap_enabled:
                ok("No local admin; sign-in is through LDAP")
            else:
                fail(
                    "Nobody can sign in: there's no admin account and LDAP is off",
                    "Set SWITCHYARD_BOOTSTRAP_ADMIN_USERNAME and _PASSWORD, then restart "
                    "switchyard-api.",
                )

    try:
        with urllib.request.urlopen(f"{api_url}/api/health", timeout=3) as resp:
            version = json.load(resp).get("version", "?")
        ok(f"API answering at {api_url} (version {version})")
    except Exception as exc:
        fail(
            f"API not answering at {api_url}: {exc}",
            "Run: systemctl status switchyard-api, and "
            "sudo journalctl -u switchyard-api -n 50 for why it stopped.",
        )

    print("Everything looks right." if not failed else "Fix the FAIL lines, then run this again.")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m switchyard.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("generate-key", help="print a new credential encryption key")
    sub.add_parser("rotate-credentials", help="re-encrypt credentials with the newest key")
    check_cmd = sub.add_parser("check", help="check the settings, database and API")
    check_cmd.add_argument("--api-url", default=DEFAULT_API_URL)
    args = parser.parse_args(argv)
    if args.command == "generate-key":
        print(generate_key())
        return 0
    if args.command == "check":
        return check(get_settings(), args.api_url)
    return rotate_credentials()


if __name__ == "__main__":
    sys.exit(main())
