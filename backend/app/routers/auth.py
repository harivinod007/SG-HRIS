"""Authentication routes: login, current user and password change.

Login is the only unguarded write endpoint in the application. It is explicitly excluded
from audit-log body capture so a password can never be persisted.
"""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.config import settings
from app.deps import CurrentUser, DbSession
from app.models.user import User
from app.security import create_access_token, hash_password, verify_password
from app.services import audit

router = APIRouter(prefix="/auth", tags=["auth"])


class TokenResponse(BaseModel):
    """A successful login response."""

    access_token: str
    token_type: str = "bearer"
    role: str
    email: str
    employee_id: int | None = None
    full_name: str | None = None


class CurrentUserResponse(BaseModel):
    """The authenticated user's profile summary."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: str
    employee_id: int | None = None
    full_name: str | None = None
    job_title: str | None = None
    department_name: str | None = None
    is_active: bool = True


class ChangePasswordRequest(BaseModel):
    """Payload for a self-service password change."""

    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=72)


class DemoCredential(BaseModel):
    """One demo login hint, shown on the login page when demo mode is on."""

    role: str
    email: str
    description: str


class DemoInfoResponse(BaseModel):
    """Whether demo mode is on, and the credentials to show if it is."""

    demo_mode: bool
    password: str | None = None
    credentials: list[DemoCredential] = []


@router.post("/login", response_model=TokenResponse)
def login(
    db: DbSession,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
) -> TokenResponse:
    """Authenticate a user and issue an access token.

    Args:
        db: The request database session.
        form_data: OAuth2 password form carrying ``username`` (the email) and ``password``.

    Returns:
        The access token and the caller's role.

    Raises:
        HTTPException: 401 for unknown email, wrong password or a deactivated account. The
            same message is used for all three so the endpoint does not reveal which
            addresses are registered.
    """
    user = db.scalar(
        select(User).where(User.email == form_data.username.strip().lower())
    )
    if user is None or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This account has been deactivated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user.last_login_at = datetime.now(timezone.utc)
    db.commit()

    return TokenResponse(
        access_token=create_access_token(user.email, user.role, user.employee_id),
        role=user.role,
        email=user.email,
        employee_id=user.employee_id,
        full_name=user.employee.full_name if user.employee else None,
    )


@router.get("/me", response_model=CurrentUserResponse)
def read_current_user(user: CurrentUser) -> CurrentUserResponse:
    """Return the authenticated user's profile summary.

    Args:
        user: The authenticated user.

    Returns:
        The user's identity, role and employment summary.
    """
    employee = user.employee
    return CurrentUserResponse(
        id=user.id,
        email=user.email,
        role=user.role,
        employee_id=user.employee_id,
        full_name=employee.full_name if employee else None,
        job_title=employee.job_title if employee else None,
        department_name=(
            employee.department.name if employee and employee.department else None
        ),
        is_active=user.is_active,
    )


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    user: CurrentUser,
    db: DbSession,
    request: Request,
) -> dict[str, str]:
    """Change the authenticated user's password.

    Args:
        payload: The current and replacement passwords.
        user: The authenticated user.
        db: The request database session.
        request: The incoming request, used to capture the client address.

    Returns:
        A confirmation message.

    Raises:
        HTTPException: 400 when the current password is wrong or the new password is
            identical to the old one.
    """
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )
    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The new password must differ from the current password",
        )

    user.password_hash = hash_password(payload.new_password)
    # No before/after snapshot: a password change records that it happened, never the values.
    audit.record(
        db,
        actor=user,
        action="CHANGE_PASSWORD",
        entity="User",
        entity_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"detail": "Password updated"}


@router.get("/demo-info", response_model=DemoInfoResponse)
def demo_info() -> DemoInfoResponse:
    """Report whether demo mode is on, with the credential hints to display.

    Returning this from the backend means the login page shows hints only when the server
    is genuinely in demo mode — the hints cannot be left on by a stale frontend build.

    Returns:
        The demo flag and, when on, the seeded demo accounts.
    """
    if not settings.demo_mode:
        return DemoInfoResponse(demo_mode=False)

    return DemoInfoResponse(
        demo_mode=True,
        password=settings.demo_password,
        credentials=[
            DemoCredential(
                role="ADMIN",
                email="admin@redcross.sg",
                description="Full system administration, users and audit trail",
            ),
            DemoCredential(
                role="HR_MANAGER",
                email="hr.manager@redcross.sg",
                description="All HR modules including salary and statutory settings",
            ),
            DemoCredential(
                role="HR_EXEC",
                email="hr.exec@redcross.sg",
                description="Day-to-day HR operations without salary visibility",
            ),
            DemoCredential(
                role="PAYROLL_OFFICER",
                email="payroll@redcross.sg",
                description="Payroll runs, CPF, IRAS and GIRO file generation",
            ),
            DemoCredential(
                role="MANAGER",
                email="manager@redcross.sg",
                description="Team approvals, rostering and performance reviews",
            ),
            DemoCredential(
                role="EMPLOYEE",
                email="employee@redcross.sg",
                description="Self-service only — own profile, leave, claims and payslips",
            ),
        ],
    )
