"""Administration routes: user management, the audit log, statutory settings and the role
matrix.

Every route in this module is ADMIN ONLY. No schema module was allocated to this router in
the build split, so its request/response models are declared locally rather than reaching
into another builder's ``app/schemas`` file.
"""

from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func, select

from app.deps import AdminUser, DbSession, admin_only, payroll_only
from app.models.audit import AuditLog
from app.models.employee import Employee
from app.models.user import User
from app.schemas.common import Page
from app.security import Role, hash_password
from app.services import audit
from app.services.statutory_config import (
    AW_ANNUAL_BASE_TABLE,
    IR8A_FIELDS,
    IR21_FIELDS,
    OVERTIME_MULTIPLIERS,
    OW_CEILING_TABLE,
    REVIEW_BEFORE_PRODUCTION,
    SOURCE,
    STANDARD_MONTHLY_HOURS,
    CPF_RATE_TABLE,
)

router = APIRouter(prefix="/admin", tags=["admin"])

#: Attributes captured in audit snapshots for a user account.
AUDIT_FIELDS = ["email", "role", "employee_id", "is_active"]


# --------------------------------------------------------------------------------------
# Schemas (local to this router — see module docstring).
# --------------------------------------------------------------------------------------


class UserRead(BaseModel):
    """A user account, joined with its linked employee's display fields."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: str
    employee_id: int | None = None
    employee_name: str | None = None
    employee_staff_no: str | None = None
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None


class UserCreate(BaseModel):
    """Payload for creating a user account."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    role: Role
    employee_id: int | None = None


class UserRoleUpdate(BaseModel):
    """Payload for changing a user's role."""

    role: Role


class PasswordResetPayload(BaseModel):
    """Payload for an administrative password reset."""

    new_password: str = Field(min_length=8, max_length=72)


class AuditLogRead(BaseModel):
    """One audit log entry."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_id: int | None = None
    actor_email: str | None = None
    action: str
    entity: str
    entity_id: int | None = None
    before: str | None = None
    after: str | None = None
    ip_address: str | None = None
    created_at: datetime


class StatutorySettingsRead(BaseModel):
    """The read-only statutory configuration surfaced on the StatutorySettings page."""

    review_before_production: bool
    source: str
    cpf_rate_table: list[dict[str, Any]]
    ow_ceiling_table: list[dict[str, Any]]
    aw_annual_base_table: list[dict[str, Any]]
    ir8a_fields: list[dict[str, str]]
    ir21_fields: list[dict[str, str]]
    overtime_multipliers: dict[str, str]
    standard_monthly_hours: str


class RoleMatrixEntry(BaseModel):
    """One role's documented permissions."""

    role: str
    description: str
    permissions: list[str]


class RoleMatrixResponse(BaseModel):
    """The documented role -> permission matrix for the admin UI."""

    roles: list[RoleMatrixEntry]


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------


def _serialise_user(user: User) -> UserRead:
    """Build a :class:`UserRead` from a user, folding in its linked employee's display name.

    Args:
        user: The user account. ``user.employee`` is eager-loaded by the ORM relationship.

    Returns:
        The serialised user.
    """
    employee = user.employee
    return UserRead(
        id=user.id,
        email=user.email,
        role=user.role,
        employee_id=user.employee_id,
        employee_name=employee.full_name if employee else None,
        employee_staff_no=employee.staff_no if employee else None,
        is_active=user.is_active,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


def _get_user_or_404(db: DbSession, user_id: int) -> User:
    """Fetch a user or raise a 404 naming the id.

    Args:
        db: The request database session.
        user_id: The user to fetch.

    Returns:
        The user.

    Raises:
        HTTPException: 404 when no such user exists.
    """
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"User {user_id} not found"
        )
    return user


# --------------------------------------------------------------------------------------
# User CRUD
# --------------------------------------------------------------------------------------


@router.get("/users", response_model=Page[UserRead], dependencies=[Depends(admin_only)])
def list_users(
    db: DbSession,
    search: Annotated[
        str | None, Query(description="Match email or staff number")
    ] = None,
    role: Annotated[str | None, Query()] = None,
    is_active: Annotated[bool | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[UserRead]:
    """List user accounts, joined with their linked employee.

    Args:
        db: The request database session.
        search: Free-text match against email or the linked employee's staff number.
        role: Restrict to one role.
        is_active: Restrict to active or inactive accounts.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of users.
    """
    query = select(User)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.outerjoin(Employee, User.employee_id == Employee.id).where(
            (User.email.ilike(pattern)) | (Employee.staff_no.ilike(pattern))
        )
    if role:
        query = query.where(User.role == role)
    if is_active is not None:
        query = query.where(User.is_active.is_(is_active))

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(User.email).offset((page - 1) * size).limit(size)
    ).all()

    return Page[UserRead](
        items=[_serialise_user(row) for row in rows], total=total, page=page, size=size
    )


@router.post("/users", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate, db: DbSession, actor: AdminUser, request: Request
) -> UserRead:
    """Create a user account.

    Args:
        payload: The new account's details.
        db: The request database session.
        actor: The authenticated admin user.
        request: The incoming request, for audit context.

    Returns:
        The created user.

    Raises:
        HTTPException: 409 on a duplicate email or an employee already linked to another
            account; 422 when the linked employee does not exist or the password is invalid.
    """
    if db.scalar(select(User).where(User.email == payload.email)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Email {payload.email} is already in use",
        )
    if payload.employee_id is not None:
        if not db.get(Employee, payload.employee_id):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Employee {payload.employee_id} does not exist",
            )
        if db.scalar(select(User).where(User.employee_id == payload.employee_id)):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Employee {payload.employee_id} already has a user account",
            )

    try:
        password_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    user = User(
        email=payload.email,
        password_hash=password_hash,
        role=payload.role.value,
        employee_id=payload.employee_id,
    )
    db.add(user)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="User",
        entity_id=user.id,
        after=audit.snapshot(user, AUDIT_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(user)
    return _serialise_user(user)


@router.patch("/users/{user_id}", response_model=UserRead)
def update_user_role(
    user_id: int,
    payload: UserRoleUpdate,
    db: DbSession,
    actor: AdminUser,
    request: Request,
) -> UserRead:
    """Change a user's role.

    Args:
        user_id: The user to update.
        payload: The new role.
        db: The request database session.
        actor: The authenticated admin user.
        request: The incoming request, for audit context.

    Returns:
        The updated user.
    """
    user = _get_user_or_404(db, user_id)
    before = audit.snapshot(user, AUDIT_FIELDS)
    user.role = payload.role.value
    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="User",
        entity_id=user.id,
        before=before,
        after=audit.snapshot(user, AUDIT_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(user)
    return _serialise_user(user)


@router.post("/users/{user_id}/activate", response_model=UserRead)
def activate_user(
    user_id: int, db: DbSession, actor: AdminUser, request: Request
) -> UserRead:
    """Reactivate a deactivated user account.

    Args:
        user_id: The user to activate.
        db: The request database session.
        actor: The authenticated admin user.
        request: The incoming request, for audit context.

    Returns:
        The activated user.
    """
    user = _get_user_or_404(db, user_id)
    before = audit.snapshot(user, AUDIT_FIELDS)
    user.is_active = True
    audit.record(
        db,
        actor=actor,
        action="ACTIVATE",
        entity="User",
        entity_id=user.id,
        before=before,
        after=audit.snapshot(user, AUDIT_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(user)
    return _serialise_user(user)


@router.post("/users/{user_id}/deactivate", response_model=UserRead)
def deactivate_user(
    user_id: int, db: DbSession, actor: AdminUser, request: Request
) -> UserRead:
    """Deactivate a user account.

    Args:
        user_id: The user to deactivate.
        db: The request database session.
        actor: The authenticated admin user.
        request: The incoming request, for audit context.

    Returns:
        The deactivated user.

    Raises:
        HTTPException: 409 when an admin attempts to deactivate their own account, which
            would lock them out with no other admin able to reactivate them from the UI.
    """
    user = _get_user_or_404(db, user_id)
    if user.id == actor.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You cannot deactivate your own account",
        )
    before = audit.snapshot(user, AUDIT_FIELDS)
    user.is_active = False
    audit.record(
        db,
        actor=actor,
        action="DEACTIVATE",
        entity="User",
        entity_id=user.id,
        before=before,
        after=audit.snapshot(user, AUDIT_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(user)
    return _serialise_user(user)


@router.post("/users/{user_id}/reset-password", status_code=status.HTTP_200_OK)
def reset_password(
    user_id: int,
    payload: PasswordResetPayload,
    db: DbSession,
    actor: AdminUser,
    request: Request,
) -> dict[str, str]:
    """Administratively reset a user's password.

    Args:
        user_id: The user whose password is being reset.
        payload: The new password.
        db: The request database session.
        actor: The authenticated admin user.
        request: The incoming request, for audit context.

    Returns:
        A confirmation message.

    Raises:
        HTTPException: 404 naming the user id when no such user exists; 422 when the new
            password is invalid (empty or exceeds bcrypt's 72-byte limit).
    """
    user = _get_user_or_404(db, user_id)
    try:
        user.password_hash = hash_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    audit.record(
        db,
        actor=actor,
        action="RESET_PASSWORD",
        entity="User",
        entity_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"detail": f"Password reset for user {user_id}"}


# --------------------------------------------------------------------------------------
# Audit log
# --------------------------------------------------------------------------------------


@router.get(
    "/audit-log", response_model=Page[AuditLogRead], dependencies=[Depends(admin_only)]
)
def list_audit_log(
    db: DbSession,
    actor: Annotated[str | None, Query(description="Match actor email")] = None,
    action: Annotated[str | None, Query()] = None,
    entity: Annotated[str | None, Query()] = None,
    date_from: Annotated[date | None, Query()] = None,
    date_to: Annotated[date | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[AuditLogRead]:
    """List audit log entries with filters and pagination.

    Args:
        db: The request database session.
        actor: Restrict to entries whose actor email contains this text.
        action: Restrict to one action, e.g. ``"UPDATE"``.
        entity: Restrict to one entity type, e.g. ``"Employee"``.
        date_from: Restrict to entries on or after this date.
        date_to: Restrict to entries on or before this date (inclusive, end of day).
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of audit log entries, newest first.
    """
    query = select(AuditLog)
    if actor:
        query = query.where(AuditLog.actor_email.ilike(f"%{actor.strip()}%"))
    if action:
        query = query.where(AuditLog.action == action)
    if entity:
        query = query.where(AuditLog.entity == entity)
    if date_from:
        query = query.where(
            AuditLog.created_at >= datetime.combine(date_from, datetime.min.time())
        )
    if date_to:
        query = query.where(
            AuditLog.created_at <= datetime.combine(date_to, datetime.max.time())
        )

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(AuditLog.created_at.desc()).offset((page - 1) * size).limit(size)
    ).all()

    return Page[AuditLogRead](items=list(rows), total=total, page=page, size=size)


# --------------------------------------------------------------------------------------
# Statutory settings (read-only) and the role matrix
# --------------------------------------------------------------------------------------


@router.get(
    "/statutory-settings",
    response_model=StatutorySettingsRead,
    # Read-only statutory reference. Guarded to payroll roles rather than ADMIN alone,
    # per the frozen page inventory in docs/CONTRACT.md §7: a payroll officer operating a
    # run needs to see the CPF bands and ceilings being applied. There is no write
    # endpoint, so widening the read does not widen any mutation surface.
    dependencies=[Depends(payroll_only)],
)
def get_statutory_settings() -> StatutorySettingsRead:
    """Return the CPF/IRAS/GIRO statutory configuration for the StatutorySettings page.

    Read only — there is deliberately no write endpoint. Every value is sourced from
    ``app.services.statutory_config``, the single frozen source of truth (docs/CONTRACT.md
    §5), and ``review_before_production`` is always surfaced so the UI never presents these
    figures as verified compliance.

    Returns:
        The CPF rate table, wage ceilings, IRAS field sets and the production-review flag.
    """
    return StatutorySettingsRead(
        review_before_production=REVIEW_BEFORE_PRODUCTION,
        source=SOURCE,
        cpf_rate_table=[
            {
                "effective_from": row.effective_from.isoformat(),
                "age_band": row.age_band.value,
                "wage_band": row.wage_band.value,
                "employer_pct": str(row.employer_pct),
                "employee_pct": str(row.employee_pct),
                "graduated_employee_factor": str(row.graduated_employee_factor),
            }
            for row in CPF_RATE_TABLE
        ],
        ow_ceiling_table=[
            {
                "effective_from": row.effective_from.isoformat(),
                "amount": str(row.amount),
            }
            for row in OW_CEILING_TABLE
        ],
        aw_annual_base_table=[
            {
                "effective_from": row.effective_from.isoformat(),
                "amount": str(row.amount),
            }
            for row in AW_ANNUAL_BASE_TABLE
        ],
        ir8a_fields=[row._asdict() for row in IR8A_FIELDS],
        ir21_fields=[row._asdict() for row in IR21_FIELDS],
        overtime_multipliers={
            key: str(value) for key, value in OVERTIME_MULTIPLIERS.items()
        },
        standard_monthly_hours=str(STANDARD_MONTHLY_HOURS),
    )


#: The documented role -> permission matrix, per docs/CONTRACT.md §3 and §7.
_ROLE_MATRIX: list[RoleMatrixEntry] = [
    RoleMatrixEntry(
        role=Role.ADMIN.value,
        description="Full system access, including user management and audit.",
        permissions=[
            "Manage user accounts, roles and password resets",
            "Read the audit log and statutory settings",
            "All HR, payroll, leave, claims, recruitment, training and reporting functions",
        ],
    ),
    RoleMatrixEntry(
        role=Role.HR_MANAGER.value,
        description="Senior HR: full employee lifecycle, payroll approval and reporting.",
        permissions=[
            "Create, update and deactivate employees",
            "Approve payroll runs and generate statutory filings",
            "Approve leave, claims and offers",
            "Read payroll/CPF reports and statutory settings",
        ],
    ),
    RoleMatrixEntry(
        role=Role.HR_EXEC.value,
        description="Operational HR: employee records and day-to-day HR processes.",
        permissions=[
            "Create and update employees (no salary or unmasked NRIC/FIN)",
            "Manage recruitment, training and lifecycle cases",
            "Approve leave and claims",
            "Read non-payroll reports",
        ],
    ),
    RoleMatrixEntry(
        role=Role.PAYROLL_OFFICER.value,
        description="Payroll processing and statutory compliance.",
        permissions=[
            "Create, calculate and approve payroll runs",
            "Generate IR8A/IR21/GIRO filings",
            "Read payroll and CPF reports and statutory settings",
        ],
    ),
    RoleMatrixEntry(
        role=Role.MANAGER.value,
        description="People manager: approvals for their own reports.",
        permissions=[
            "Approve direct reports' leave and claims",
            "Conduct performance reviews for direct reports",
            "Raise manpower requisitions",
            "View department ranking and roster",
        ],
    ),
    RoleMatrixEntry(
        role=Role.EMPLOYEE.value,
        description="Self-service only.",
        permissions=[
            "View and update own profile and emergency contacts",
            "Submit and view own leave, claims and payslips",
            "Complete own performance self-assessment and training",
        ],
    ),
]


@router.get(
    "/role-matrix",
    response_model=RoleMatrixResponse,
    dependencies=[Depends(admin_only)],
)
def get_role_matrix() -> RoleMatrixResponse:
    """Return the documented role -> permission matrix for the admin UI.

    Returns:
        Every role's description and permission list.
    """
    return RoleMatrixResponse(roles=_ROLE_MATRIX)
