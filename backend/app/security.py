"""Password hashing, JWT issuance/verification and the canonical role enumeration.

This module holds only primitives — it imports nothing from the ORM or from FastAPI
dependencies, which keeps it free of import cycles. The request-scoped guards that consume
these primitives live in :mod:`app.deps`.

``bcrypt`` is used directly rather than through ``passlib``: on Python 3.13 ``passlib``
1.7.4 fails against ``bcrypt`` 4.x because it reads the removed ``bcrypt.__about__``
attribute. See docs/CONTRACT.md §12.
"""

import enum
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from app.config import settings

#: bcrypt silently truncates inputs beyond 72 bytes; reject rather than truncate.
MAX_PASSWORD_BYTES = 72


class Role(str, enum.Enum):
    """The six HRIS roles. Frozen in docs/CONTRACT.md §3."""

    ADMIN = "ADMIN"
    HR_MANAGER = "HR_MANAGER"
    HR_EXEC = "HR_EXEC"
    PAYROLL_OFFICER = "PAYROLL_OFFICER"
    MANAGER = "MANAGER"
    EMPLOYEE = "EMPLOYEE"


#: Roles permitted to see salary, CPF and unmasked NRIC/FIN values.
SENSITIVE_DATA_ROLES = (Role.ADMIN, Role.HR_MANAGER, Role.PAYROLL_OFFICER)

#: Roles that constitute "HR_EXEC and above" throughout the contract.
HR_ROLES = (Role.ADMIN, Role.HR_MANAGER, Role.HR_EXEC)


def hash_password(password: str) -> str:
    """Hash a plaintext password with bcrypt.

    Args:
        password: The plaintext password.

    Returns:
        The bcrypt hash, as a UTF-8 string suitable for database storage.

    Raises:
        ValueError: If the password is empty or exceeds bcrypt's 72-byte input limit.
    """
    encoded = password.encode("utf-8")
    if not encoded:
        raise ValueError("Password must not be empty")
    if len(encoded) > MAX_PASSWORD_BYTES:
        raise ValueError(f"Password must not exceed {MAX_PASSWORD_BYTES} bytes")
    return bcrypt.hashpw(encoded, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash.

    Args:
        password: The candidate plaintext password.
        password_hash: The stored bcrypt hash.

    Returns:
        True when the password matches. Returns False — never raises — for a malformed or
        truncated hash, so a corrupt row cannot escalate into a 500.
    """
    try:
        return bcrypt.checkpw(
            password.encode("utf-8")[:MAX_PASSWORD_BYTES], password_hash.encode("utf-8")
        )
    except (ValueError, TypeError):
        return False


def create_access_token(subject: str, role: str, employee_id: int | None = None) -> str:
    """Issue a signed JWT access token.

    Args:
        subject: The user's email address, stored in the ``sub`` claim.
        role: The user's role value.
        employee_id: The linked employee id, if the user has one.

    Returns:
        The encoded JWT.
    """
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "employee_id": employee_id,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Decode and verify a JWT access token.

    Args:
        token: The encoded JWT.

    Returns:
        The decoded claims, or None when the token is missing, malformed, expired or
        signed with the wrong key. Callers translate None into an HTTP 401.
    """
    try:
        return jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
    except jwt.PyJWTError:
        return None
