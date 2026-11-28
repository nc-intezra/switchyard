from typing import Any

from sqlalchemy.orm import Session

from switchyard.models import AuditEvent, User


def record(
    db: Session,
    *,
    action: str,
    outcome: str,
    actor: str | User,
    target: str | None = None,
    client_addr: str | None = None,
    detail: dict[str, Any] | None = None,
    message: str | None = None,
) -> AuditEvent:
    user = actor if isinstance(actor, User) else None
    event = AuditEvent(
        user_id=user.id if user else None,
        actor=user.username if user else str(actor),
        action=action,
        target=target,
        outcome=outcome,
        client_addr=client_addr,
        detail=detail,
        message=message,
    )
    db.add(event)
    db.commit()
    return event
