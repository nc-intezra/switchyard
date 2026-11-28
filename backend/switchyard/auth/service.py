"""Decides who a login belongs to: local accounts first, then LDAP."""

import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from switchyard.auth.ldap import LdapAuthenticator, LdapUnavailable
from switchyard.auth.passwords import hash_password, verify_password
from switchyard.core.config import Settings
from switchyard.models import AuthSource, Role, User, utcnow

log = logging.getLogger(__name__)


@dataclass
class LoginResult:
    user: User | None
    source: str
    reason: str | None = None


def authenticate(
    db: Session, username: str, password: str, ldap: LdapAuthenticator | None
) -> LoginResult:
    username = username.strip().lower()
    user = db.scalar(select(User).where(User.username == username))

    if user is not None and user.source == AuthSource.local:
        if not verify_password(password, user.password_hash):
            return LoginResult(None, "local", "bad_credentials")
        if not user.is_active:
            return LoginResult(None, "local", "disabled")
        return _logged_in(db, user, "local")

    if ldap is None:
        verify_password(password, None)  # keep timing the same as a real check
        return LoginResult(None, "local", "bad_credentials")

    try:
        identity = ldap.authenticate(username, password)
    except LdapUnavailable as exc:
        log.warning("LDAP unavailable: %s", exc)
        return LoginResult(None, "ldap", "directory_unavailable")
    if identity is None:
        return LoginResult(None, "ldap", "bad_credentials")

    if user is None:
        user = User(username=identity.username, source=AuthSource.ldap, role=identity.role)
        db.add(user)
    elif not user.is_active:
        return LoginResult(None, "ldap", "disabled")
    # The directory is authoritative for LDAP users' role and details.
    user.role = identity.role
    user.display_name = identity.display_name
    user.email = identity.email
    return _logged_in(db, user, "ldap")


def _logged_in(db: Session, user: User, source: str) -> LoginResult:
    user.last_login_at = utcnow()
    db.commit()
    return LoginResult(user, source)


def ensure_bootstrap_admin(db: Session, settings: Settings) -> None:
    """Create the first admin from settings if there is no local admin yet."""
    if not settings.bootstrap_admin_username or settings.bootstrap_admin_password is None:
        return
    existing = db.scalar(
        select(User).where(User.source == AuthSource.local, User.role == Role.admin)
    )
    if existing is not None:
        return
    db.add(
        User(
            username=settings.bootstrap_admin_username.lower(),
            display_name="Bootstrap admin",
            source=AuthSource.local,
            password_hash=hash_password(settings.bootstrap_admin_password.get_secret_value()),
            role=Role.admin,
        )
    )
    db.commit()
    log.info("Created bootstrap admin %s", settings.bootstrap_admin_username)
