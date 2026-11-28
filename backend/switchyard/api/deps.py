from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from switchyard.auth import api_tokens
from switchyard.auth.tokens import InvalidToken, read_token
from switchyard.core.config import Settings
from switchyard.models import Role, User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[Session]:
    yield from request.app.state.db.session()


DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]


def current_user(
    db: DbSession, settings: AppSettings, token: Annotated[str | None, Depends(oauth2_scheme)]
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise unauthorized
    try:
        user_id = read_token(settings, token)
    except InvalidToken:
        raise unauthorized from None
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_role(minimum: Role) -> Callable[[User], User]:
    def check(user: CurrentUser) -> User:
        if not user.role.includes(minimum):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires the {minimum.value} role")
        return user

    return check


def client_addr(request: Request) -> str | None:
    return request.client.host if request.client else None


def metrics_user(db: DbSession, token: Annotated[str | None, Depends(oauth2_scheme)]) -> User:
    """The user whose API token is on the request. /metrics only accepts API tokens."""
    user = api_tokens.authenticate(db, token) if token else None
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="An API token is required. Generate one from your username in the GUI.",
            headers={"WWW-Authenticate": 'Bearer realm="switchyard-metrics"'},
        )
    return user
