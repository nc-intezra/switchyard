from datetime import UTC, datetime, timedelta

import jwt

from switchyard.core.config import Settings

ALGORITHM = "HS256"
AUDIENCE = "switchyard"


class InvalidToken(Exception):
    pass


def issue_token(settings: Settings, user_id: int) -> tuple[str, datetime]:
    expires = datetime.now(UTC) + timedelta(minutes=settings.token_ttl_minutes)
    payload = {"sub": str(user_id), "aud": AUDIENCE, "exp": expires, "iat": datetime.now(UTC)}
    token = jwt.encode(payload, settings.secret_key.get_secret_value(), algorithm=ALGORITHM)
    return token, expires


def read_token(settings: Settings, token: str) -> int:
    try:
        payload = jwt.decode(
            token,
            settings.secret_key.get_secret_value(),
            algorithms=[ALGORITHM],
            audience=AUDIENCE,
        )
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise InvalidToken from exc
