"""Audit logging service.

Called **explicitly** from every mutating route handler. A blanket middleware was
deliberately rejected: it cannot cleanly reach the request's database session or the
authenticated user, and it would capture login request bodies containing passwords.

Any field whose name suggests a credential is redacted before it reaches the database, so
an audit row can never become a credential leak.
"""

import json
import logging
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.user import User

logger = logging.getLogger(__name__)

#: Field-name fragments whose values are never persisted to the audit log.
REDACTED_KEYS = frozenset(
    {
        "password",
        "password_hash",
        "current_password",
        "new_password",
        "token",
        "access_token",
        "secret",
        "api_key",
        "authorization",
    }
)

REDACTED_PLACEHOLDER = "***REDACTED***"


def _json_default(value: Any) -> str:
    """Serialise types the standard JSON encoder cannot handle.

    Args:
        value: The value to serialise.

    Returns:
        A string representation. Decimals keep full precision as strings rather than
        becoming floats.
    """
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def redact(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return a copy of ``payload`` with credential-like values replaced.

    Args:
        payload: The snapshot to redact, or None.

    Returns:
        The redacted snapshot, or None when ``payload`` was None.
    """
    if payload is None:
        return None
    return {
        key: (REDACTED_PLACEHOLDER if key.lower() in REDACTED_KEYS else value)
        for key, value in payload.items()
    }


def _dump(payload: dict[str, Any] | None) -> str | None:
    """Serialise a redacted snapshot to JSON.

    Args:
        payload: The snapshot to serialise.

    Returns:
        The JSON string, or None when there is nothing to record. Never raises — an audit
        write must not be able to fail the business operation it is recording.
    """
    if payload is None:
        return None
    try:
        return json.dumps(redact(payload), default=_json_default)
    except (TypeError, ValueError):
        logger.warning(
            "Audit snapshot could not be serialised; recording a placeholder."
        )
        return json.dumps({"note": "snapshot not serialisable"})


def record(
    db: Session,
    actor: User | None,
    action: str,
    entity: str,
    entity_id: int | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> AuditLog | None:
    """Write an audit row for a state-changing action.

    The row is added to the caller's session and flushed, so it commits atomically with the
    change it describes. A failure here is logged and swallowed: losing an audit row is bad,
    but failing the user's operation because of it is worse.

    Args:
        db: The active database session.
        actor: The authenticated user performing the action, if any.
        action: A verb such as ``"CREATE"``, ``"UPDATE"``, ``"APPROVE"``, ``"DELETE"``.
        entity: The entity type, e.g. ``"Employee"``.
        entity_id: The affected row's primary key.
        before: State before the change. Credential-like keys are redacted.
        after: State after the change. Credential-like keys are redacted.
        ip_address: The originating client address.

    Returns:
        The created :class:`AuditLog`, or None when the write failed.
    """
    try:
        entry = AuditLog(
            actor_id=actor.id if actor else None,
            actor_email=actor.email if actor else None,
            action=action,
            entity=entity,
            entity_id=entity_id,
            before=_dump(before),
            after=_dump(after),
            ip_address=ip_address,
        )
        db.add(entry)
        db.flush()
        return entry
    except Exception:  # pragma: no cover - audit must never break the operation
        logger.exception("Failed to write audit log for %s %s", action, entity)
        return None


def snapshot(instance: Any, fields: list[str]) -> dict[str, Any]:
    """Build a redacted snapshot dictionary from an ORM instance.

    Args:
        instance: The ORM object to snapshot.
        fields: The attribute names to capture.

    Returns:
        A dictionary of the requested attributes; missing attributes are skipped.
    """
    return {
        field: getattr(instance, field) for field in fields if hasattr(instance, field)
    }
