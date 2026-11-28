"""Per-user API tokens, used to scrape /metrics.

Tokens are 256 bits of randomness, so a plain SHA-256 is enough to store them
safely and lets us look a token up by its hash.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from switchyard.models import ApiToken, User, utcnow

PREFIX = "sy_"
DISPLAY_CHARS = 10  # "sy_" plus 7 characters
# Don't write last_used_at on every scrape.
TOUCH_INTERVAL = timedelta(minutes=1)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def generate(db: Session, user: User) -> tuple[str, ApiToken, bool]:
    """Create or replace the user's token. Returns (token, row, replaced)."""
    token = PREFIX + secrets.token_urlsafe(32)
    row = db.scalar(select(ApiToken).where(ApiToken.user_id == user.id))
    replaced = row is not None
    if row is None:
        row = ApiToken(user_id=user.id)
        db.add(row)
    row.token_hash = hash_token(token)
    row.prefix = token[:DISPLAY_CHARS]
    row.created_at = utcnow()
    row.last_used_at = None
    db.commit()
    return token, row, replaced


def get_for_user(db: Session, user_id: int) -> ApiToken | None:
    return db.scalar(select(ApiToken).where(ApiToken.user_id == user_id))


def revoke(db: Session, user_id: int) -> ApiToken | None:
    row = get_for_user(db, user_id)
    if row is not None:
        db.delete(row)
        db.commit()
    return row


def authenticate(db: Session, token: str) -> User | None:
    """The active user the token belongs to, or None."""
    if not token.startswith(PREFIX):
        return None
    digest = hash_token(token)
    row = db.scalar(select(ApiToken).where(ApiToken.token_hash == digest))
    if row is None:
        return None
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        return None
    now = datetime.now(UTC)
    last = row.last_used_at
    if last is not None and last.tzinfo is None:  # SQLite drops the zone
        last = last.replace(tzinfo=UTC)
    if last is None or now - last > TOUCH_INTERVAL:
        row.last_used_at = now
        db.commit()
    return user
