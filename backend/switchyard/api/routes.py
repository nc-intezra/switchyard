from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from switchyard import __version__
from switchyard.api.deps import (
    AppSettings,
    CurrentUser,
    DbSession,
    client_addr,
    require_role,
)
from switchyard.api.schemas import AuditEventOut, TokenResponse, UserCreate, UserOut, UserUpdate
from switchyard.auth.passwords import hash_password
from switchyard.auth.service import authenticate
from switchyard.auth.tokens import issue_token
from switchyard.core import audit
from switchyard.models import AuditEvent, AuthSource, Role, User

router = APIRouter(prefix="/api")


@router.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


# --- Auth -------------------------------------------------------------------


@router.post("/auth/login", response_model=TokenResponse, tags=["auth"])
def login(
    request: Request,
    db: DbSession,
    settings: AppSettings,
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
) -> TokenResponse:
    """Log in with a local or directory account (OAuth2 password flow)."""
    result = authenticate(db, form.username, form.password, request.app.state.ldap)
    outcome = "success" if result.user else "failure"
    request.app.state.metrics.logins.labels(result.source, outcome).inc()
    audit.record(
        db,
        action="auth.login",
        outcome=outcome,
        actor=result.user or form.username.strip().lower(),
        client_addr=client_addr(request),
        detail={"source": result.source, "reason": result.reason},
    )
    if result.user is None:
        if result.reason == "directory_unavailable":
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "Directory unavailable, try again later"
            )
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token, expires = issue_token(settings, result.user.id)
    return TokenResponse(access_token=token, expires_at=expires)


@router.get("/auth/me", response_model=UserOut, tags=["auth"])
def me(user: CurrentUser) -> User:
    return user


# --- Users (admin) ----------------------------------------------------------

admin_only = Depends(require_role(Role.admin))


@router.get("/users", response_model=list[UserOut], tags=["users"], dependencies=[admin_only])
def list_users(db: DbSession) -> list[User]:
    return list(db.scalars(select(User).order_by(User.username)))


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED, tags=["users"])
def create_user(
    body: UserCreate,
    request: Request,
    db: DbSession,
    admin: Annotated[User, Depends(require_role(Role.admin))],
) -> User:
    """Create a local account. Directory accounts are created on first login."""
    user = User(
        username=body.username.lower(),
        display_name=body.display_name,
        email=body.email,
        source=AuthSource.local,
        password_hash=hash_password(body.password),
        role=body.role,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Username already exists") from None
    audit.record(
        db,
        action="user.create",
        outcome="success",
        actor=admin,
        target=user.username,
        client_addr=client_addr(request),
        detail={"role": user.role.value},
    )
    return user


@router.patch("/users/{user_id}", response_model=UserOut, tags=["users"])
def update_user(
    user_id: int,
    body: UserUpdate,
    request: Request,
    db: DbSession,
    admin: Annotated[User, Depends(require_role(Role.admin))],
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    # None means "leave unchanged" except for the free-text fields.
    changes = {
        k: v
        for k, v in body.model_dump(exclude_unset=True).items()
        if v is not None or k in ("display_name", "email")
    }
    if user.source == AuthSource.ldap and ({"password", "role"} & changes.keys()):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Password and role of directory accounts are managed in the directory",
        )
    if user.id == admin.id and (
        changes.get("is_active") is False or changes.get("role", Role.admin) != Role.admin
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You can't demote or disable yourself")

    if "password" in changes:
        user.password_hash = hash_password(changes.pop("password"))
        changes["password"] = "changed"
    for field in ("display_name", "email", "role", "is_active"):
        if field in changes:
            setattr(user, field, changes[field])
    db.commit()
    audit.record(
        db,
        action="user.update",
        outcome="success",
        actor=admin,
        target=user.username,
        client_addr=client_addr(request),
        detail={k: (v.value if isinstance(v, Role) else v) for k, v in changes.items()},
    )
    return user


# --- Audit log ----------------------------------------------------------------


@router.get(
    "/audit",
    response_model=list[AuditEventOut],
    tags=["audit"],
    dependencies=[Depends(require_role(Role.viewer))],
)
def list_audit(
    db: DbSession,
    action: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    before_id: int | None = None,
) -> list[AuditEvent]:
    """Newest first. Page with `before_id` set to the last id you received."""
    query = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
    if action:
        query = query.where(AuditEvent.action == action)
    if before_id:
        query = query.where(AuditEvent.id < before_id)
    return list(db.scalars(query))
