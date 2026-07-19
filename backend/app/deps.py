"""Request-scoped FastAPI dependencies: authentication and role guards.

``require_roles`` is THE guard every router must use. It denies by default: calling it with
no roles produces a dependency that rejects every caller, so an omitted role list can never
accidentally read as "open to all".
"""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.security import HR_ROLES, Role, decode_access_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(
    db: DbSession,
    token: Annotated[str | None, Depends(oauth2_scheme)] = None,
) -> User:
    """Resolve the authenticated user from the bearer token.

    Args:
        db: The request database session.
        token: The bearer token extracted from the Authorization header.

    Returns:
        The authenticated, active :class:`User`.

    Raises:
        HTTPException: 401 when the token is missing, invalid, expired, or belongs to a
            user who no longer exists or has been deactivated.
    """
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise unauthorized

    claims = decode_access_token(token)
    if not claims or not claims.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.scalar(select(User).where(User.email == claims["sub"]))
    if user is None:
        raise unauthorized
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is deactivated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: Role):
    """Build a dependency that admits only the named roles.

    Deny by default: ``require_roles()`` with no arguments rejects every caller. This is
    deliberate — an accidentally-empty role list must fail closed, not open.

    Args:
        *roles: The roles permitted to call the endpoint.

    Returns:
        A FastAPI dependency callable returning the authenticated user when permitted.
    """
    allowed = {role.value for role in roles}

    def _guard(user: CurrentUser) -> User:
        if not allowed or user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your role does not permit this action",
            )
        return user

    return _guard


def get_current_active_employee(user: CurrentUser) -> User:
    """Require an authenticated user who is linked to an employee record.

    Args:
        user: The authenticated user.

    Returns:
        The user, guaranteed to carry an ``employee_id``.

    Raises:
        HTTPException: 403 when the user has no linked employee record, which is the case
            for a pure administrative account using an employee-scoped endpoint.
    """
    if user.employee_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is not linked to an employee record",
        )
    return user


# Role-scoped shortcuts. Routers should prefer these over ad-hoc require_roles() calls so
# the guard applied to a given class of endpoint is uniform across modules.
admin_only = require_roles(Role.ADMIN)
hr_only = require_roles(*HR_ROLES)
payroll_only = require_roles(Role.ADMIN, Role.HR_MANAGER, Role.PAYROLL_OFFICER)
manager_or_hr = require_roles(*HR_ROLES, Role.MANAGER)
any_authenticated = require_roles(*[role for role in Role])

AdminUser = Annotated[User, Depends(admin_only)]
HrUser = Annotated[User, Depends(hr_only)]
PayrollUser = Annotated[User, Depends(payroll_only)]
ManagerOrHrUser = Annotated[User, Depends(manager_or_hr)]
AnyUser = Annotated[User, Depends(any_authenticated)]


def can_view_sensitive(user: User) -> bool:
    """Return whether a user may see salary figures and unmasked NRIC/FIN values.

    Args:
        user: The authenticated user.

    Returns:
        True for ADMIN, HR_MANAGER and PAYROLL_OFFICER; False otherwise.
    """
    from app.security import SENSITIVE_DATA_ROLES

    return user.role in {role.value for role in SENSITIVE_DATA_ROLES}
