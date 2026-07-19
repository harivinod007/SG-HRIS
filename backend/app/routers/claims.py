"""Claims and benefits routes.

Two routers live in this module (docs/CONTRACT.md builder brief): ``router`` for claims
at ``/claims``, and ``benefits_router`` for benefit plans and enrolments at
``/benefits``. Follows app/routers/employees.py: an explicit role guard on every
endpoint, explicit audit calls at every mutation, and edge cases answered with a
specific status code and a message naming the offending value.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import func, select

from app.deps import AnyUser, CurrentUser, DbSession, HrUser, ManagerOrHrUser
from app.models.claims import (
    BenefitEnrolment,
    BenefitPlan,
    Claim,
    ClaimStatus,
    ClaimType,
)
from app.models.employee import Employee
from app.models.user import User
from app.schemas.claims import (
    BenefitEnrolmentCreate,
    BenefitEnrolmentRead,
    BenefitPlanCreate,
    BenefitPlanRead,
    BenefitPlanUpdate,
    ClaimCreate,
    ClaimDecisionRequest,
    ClaimRead,
    ClaimSummary,
    ClaimSummaryRow,
    ClaimTypeCreate,
    ClaimTypeRead,
    ClaimTypeUpdate,
)
from app.schemas.common import Page
from app.security import HR_ROLES, Role
from app.services import audit
from app.services.money import from_cents

router = APIRouter(prefix="/claims", tags=["claims"])
benefits_router = APIRouter(prefix="/benefits", tags=["benefits"])

AUDIT_CLAIM_TYPE_FIELDS = ["name", "code", "annual_cap", "requires_receipt"]
AUDIT_CLAIM_FIELDS = [
    "employee_id",
    "claim_type_id",
    "claim_date",
    "amount",
    "status",
    "approver_id",
    "decision_reason",
]
AUDIT_PLAN_FIELDS = [
    "name",
    "code",
    "provider",
    "annual_value",
    "employee_contribution",
    "is_active",
]
AUDIT_ENROLMENT_FIELDS = ["employee_id", "benefit_plan_id", "enrolled_on", "is_active"]

_HR_ROLE_VALUES = {role.value for role in HR_ROLES}


def _get_claim_type_or_404(db: DbSession, claim_type_id: int) -> ClaimType:
    """Fetch a claim type or raise a 404 naming the id.

    Args:
        db: The request database session.
        claim_type_id: The claim type to fetch.

    Returns:
        The claim type.

    Raises:
        HTTPException: 404 when no such claim type exists.
    """
    claim_type = db.get(ClaimType, claim_type_id)
    if claim_type is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Claim type {claim_type_id} not found",
        )
    return claim_type


def _get_claim_or_404(db: DbSession, claim_id: int) -> Claim:
    """Fetch a claim or raise a 404 naming the id.

    Args:
        db: The request database session.
        claim_id: The claim to fetch.

    Returns:
        The claim.

    Raises:
        HTTPException: 404 when no such claim exists.
    """
    claim = db.get(Claim, claim_id)
    if claim is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Claim {claim_id} not found"
        )
    return claim


def _get_employee_or_404(db: DbSession, employee_id: int) -> Employee:
    """Fetch an employee or raise a 404 naming the id.

    Args:
        db: The request database session.
        employee_id: The employee to fetch.

    Returns:
        The employee.

    Raises:
        HTTPException: 404 when no such employee exists.
    """
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Employee {employee_id} not found",
        )
    return employee


def _visible_employee_ids(db: DbSession, viewer: User) -> set[int]:
    """Return the employee ids a MANAGER may see claims/benefits data for.

    Args:
        db: The request database session.
        viewer: The authenticated manager.

    Returns:
        Self plus direct reports.
    """
    ids: set[int] = set()
    if viewer.employee_id is not None:
        ids.add(viewer.employee_id)
        reports = db.scalars(
            select(Employee.id).where(Employee.manager_id == viewer.employee_id)
        )
        ids.update(reports)
    return ids


def _employee_name(db: DbSession, employee_id: int | None) -> str | None:
    """Look up an employee's display name for serialisation.

    Args:
        db: The request database session.
        employee_id: The employee id, or None.

    Returns:
        The employee's full name, a fallback label if the id is stale, or None.
    """
    if employee_id is None:
        return None
    employee = db.get(Employee, employee_id)
    return employee.full_name if employee else f"Employee {employee_id}"


def _serialise_claim(db: DbSession, claim: Claim) -> ClaimRead:
    """Serialise a claim with joined display names.

    Args:
        db: The request database session.
        claim: The claim to serialise.

    Returns:
        The serialised claim.
    """
    claim_type = db.get(ClaimType, claim.claim_type_id)
    return ClaimRead(
        id=claim.id,
        employee_id=claim.employee_id,
        employee_name=_employee_name(db, claim.employee_id) or "",
        claim_type_id=claim.claim_type_id,
        claim_type_name=claim_type.name if claim_type else "",
        claim_date=claim.claim_date,
        amount=claim.amount,
        description=claim.description,
        receipt_reference=claim.receipt_reference,
        status=claim.status,
        approver_id=claim.approver_id,
        approver_name=_employee_name(db, claim.approver_id),
        decision_reason=claim.decision_reason,
        decided_at=claim.decided_at,
        created_at=claim.created_at,
    )


def _authorise_decision(db: DbSession, actor: User, claim: Claim) -> None:
    """Raise 403 unless the actor may approve or reject this claim.

    HR may decide any claim. A MANAGER may decide only their own direct report's claim.

    Args:
        db: The request database session.
        actor: The authenticated approver.
        claim: The claim being decided.

    Raises:
        HTTPException: 403 when the actor lacks approval authority over the employee.
    """
    if actor.role in _HR_ROLE_VALUES:
        return
    employee = db.get(Employee, claim.employee_id)
    if employee is not None and employee.manager_id == actor.employee_id:
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have approval authority over this employee's claim",
    )


# --- Claim types -------------------------------------------------------------------


@router.get("/types", response_model=Page[ClaimTypeRead])
def list_claim_types(
    db: DbSession,
    _viewer: CurrentUser,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[ClaimTypeRead]:
    """List claim types. Every authenticated role may read.

    Args:
        db: The request database session.
        _viewer: The authenticated user.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of claim types.
    """
    query = select(ClaimType).order_by(ClaimType.name)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.offset((page - 1) * size).limit(size)).all()
    return Page[ClaimTypeRead](items=list(rows), total=total, page=page, size=size)


@router.post(
    "/types", response_model=ClaimTypeRead, status_code=status.HTTP_201_CREATED
)
def create_claim_type(
    payload: ClaimTypeCreate, db: DbSession, actor: HrUser, request: Request
) -> ClaimType:
    """Create a claim type. HR only.

    Args:
        payload: The new claim type's details.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created claim type.

    Raises:
        HTTPException: 409 on a duplicate code.
    """
    if db.scalar(select(ClaimType).where(ClaimType.code == payload.code)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Claim type code {payload.code} is already in use",
        )
    data = payload.model_dump()
    data["annual_cap"] = from_cents(data["annual_cap"])
    claim_type = ClaimType(**data)
    db.add(claim_type)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="ClaimType",
        entity_id=claim_type.id,
        after=audit.snapshot(claim_type, AUDIT_CLAIM_TYPE_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(claim_type)
    return claim_type


@router.patch("/types/{claim_type_id}", response_model=ClaimTypeRead)
def update_claim_type(
    claim_type_id: int,
    payload: ClaimTypeUpdate,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> ClaimType:
    """Update a claim type. HR only.

    Args:
        claim_type_id: The claim type to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated claim type.
    """
    claim_type = _get_claim_type_or_404(db, claim_type_id)
    before = audit.snapshot(claim_type, AUDIT_CLAIM_TYPE_FIELDS)
    changes = payload.model_dump(exclude_unset=True)
    if "annual_cap" in changes and changes["annual_cap"] is not None:
        changes["annual_cap"] = from_cents(changes["annual_cap"])
    for field, value in changes.items():
        setattr(claim_type, field, value)
    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="ClaimType",
        entity_id=claim_type.id,
        before=before,
        after=audit.snapshot(claim_type, AUDIT_CLAIM_TYPE_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(claim_type)
    return claim_type


# --- Claims --------------------------------------------------------------------------


@router.post("", response_model=ClaimRead, status_code=status.HTTP_201_CREATED)
def create_claim(
    payload: ClaimCreate, db: DbSession, actor: AnyUser, request: Request
) -> ClaimRead:
    """Submit an expense claim.

    Any authenticated employee may submit for themselves. HR may submit on behalf of
    another employee via ``employee_id``.

    Args:
        payload: The claim details.
        db: The request database session.
        actor: The authenticated user submitting the claim.
        request: The incoming request, for audit context.

    Returns:
        The created claim.

    Raises:
        HTTPException: 403 when a non-HR caller names another employee or has no linked
            employee record; 404 for an unknown employee or claim type; 409 when the
            claim would exceed the claim type's annual cap (naming the cap).
    """
    is_hr = actor.role in _HR_ROLE_VALUES
    if (
        payload.employee_id is not None
        and payload.employee_id != actor.employee_id
        and not is_hr
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You may only submit claims for yourself",
        )
    employee_id = (
        payload.employee_id if (payload.employee_id and is_hr) else actor.employee_id
    )
    if employee_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is not linked to an employee record",
        )
    _get_employee_or_404(db, employee_id)
    claim_type = _get_claim_type_or_404(db, payload.claim_type_id)

    amount = from_cents(payload.amount)
    if claim_type.annual_cap and claim_type.annual_cap > 0:
        year_start = date(payload.claim_date.year, 1, 1)
        year_end = date(payload.claim_date.year, 12, 31)
        existing_total = db.scalar(
            select(func.coalesce(func.sum(Claim.amount), 0)).where(
                Claim.employee_id == employee_id,
                Claim.claim_type_id == claim_type.id,
                Claim.claim_date >= year_start,
                Claim.claim_date <= year_end,
                Claim.status.in_(
                    [
                        ClaimStatus.PENDING.value,
                        ClaimStatus.APPROVED.value,
                        ClaimStatus.PAID.value,
                    ]
                ),
            )
        )
        projected_total = Decimal(existing_total or 0) + amount
        if projected_total > claim_type.annual_cap:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Claim would bring {payload.claim_date.year} {claim_type.name} claims "
                    f"to ${projected_total:.2f}, exceeding the annual cap of "
                    f"${claim_type.annual_cap:.2f}"
                ),
            )

    claim = Claim(
        employee_id=employee_id,
        claim_type_id=claim_type.id,
        claim_date=payload.claim_date,
        amount=amount,
        description=payload.description,
        receipt_reference=payload.receipt_reference,
        status=ClaimStatus.PENDING.value,
    )
    db.add(claim)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="Claim",
        entity_id=claim.id,
        after=audit.snapshot(claim, AUDIT_CLAIM_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(claim)
    return _serialise_claim(db, claim)


@router.get("", response_model=Page[ClaimRead])
def list_claims(
    db: DbSession,
    viewer: CurrentUser,
    employee_id: int | None = None,
    claim_status: Annotated[str | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[ClaimRead]:
    """List claims, scoped by role.

    EMPLOYEE sees only their own claims. MANAGER sees their own plus their direct
    reports'. HR sees all.

    Args:
        db: The request database session.
        viewer: The authenticated user.
        employee_id: Restrict to one employee (HR: any; MANAGER: must be visible).
        claim_status: Restrict to one claim status.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of claims.

    Raises:
        HTTPException: 403 when a MANAGER names an employee outside their team, or the
            viewer has no linked employee record.
    """
    is_hr = viewer.role in _HR_ROLE_VALUES
    query = select(Claim)

    if is_hr:
        if employee_id is not None:
            query = query.where(Claim.employee_id == employee_id)
    elif viewer.role == Role.MANAGER.value:
        visible = _visible_employee_ids(db, viewer)
        if employee_id is not None:
            if employee_id not in visible:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Employee {employee_id} is not one of your direct reports",
                )
            visible = {employee_id}
        query = query.where(Claim.employee_id.in_(visible))
    else:
        if viewer.employee_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account is not linked to an employee record",
            )
        query = query.where(Claim.employee_id == viewer.employee_id)

    if claim_status:
        query = query.where(Claim.status == claim_status)

    query = query.order_by(Claim.created_at.desc())
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.offset((page - 1) * size).limit(size)).all()
    return Page[ClaimRead](
        items=[_serialise_claim(db, row) for row in rows],
        total=total,
        page=page,
        size=size,
    )


@router.get("/me", response_model=list[ClaimRead])
def get_my_claims(db: DbSession, actor: CurrentUser) -> list[ClaimRead]:
    """Return the authenticated user's own claims.

    Args:
        db: The request database session.
        actor: The authenticated user.

    Returns:
        The caller's claims, newest first.

    Raises:
        HTTPException: 403 when the account has no linked employee record.
    """
    if actor.employee_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is not linked to an employee record",
        )
    rows = db.scalars(
        select(Claim)
        .where(Claim.employee_id == actor.employee_id)
        .order_by(Claim.created_at.desc())
    ).all()
    return [_serialise_claim(db, row) for row in rows]


@router.post("/{claim_id}/approve", response_model=ClaimRead)
def approve_claim(
    claim_id: int,
    payload: ClaimDecisionRequest,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> ClaimRead:
    """Approve a pending claim.

    Args:
        claim_id: The claim to approve.
        payload: The decision payload (an optional reason).
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The approved claim.

    Raises:
        HTTPException: 403 when approving one's own claim or lacking approval authority
            over the employee; 409 when the claim is not PENDING.
    """
    claim = _get_claim_or_404(db, claim_id)
    if claim.status != ClaimStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Claim {claim_id} is already {claim.status} and cannot be approved",
        )
    if actor.employee_id is not None and actor.employee_id == claim.employee_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot approve your own claim",
        )
    _authorise_decision(db, actor, claim)

    before = audit.snapshot(claim, AUDIT_CLAIM_FIELDS)
    claim.status = ClaimStatus.APPROVED.value
    claim.approver_id = actor.employee_id
    claim.decision_reason = payload.reason
    claim.decided_at = datetime.now(timezone.utc)
    audit.record(
        db,
        actor=actor,
        action="APPROVE",
        entity="Claim",
        entity_id=claim.id,
        before=before,
        after=audit.snapshot(claim, AUDIT_CLAIM_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(claim)
    return _serialise_claim(db, claim)


@router.post("/{claim_id}/reject", response_model=ClaimRead)
def reject_claim(
    claim_id: int,
    payload: ClaimDecisionRequest,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> ClaimRead:
    """Reject a pending claim, capturing a reason.

    Args:
        claim_id: The claim to reject.
        payload: The decision payload, carrying the rejection reason.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The rejected claim.

    Raises:
        HTTPException: 403 when rejecting one's own claim or lacking approval authority
            over the employee; 409 when the claim is not PENDING.
    """
    claim = _get_claim_or_404(db, claim_id)
    if claim.status != ClaimStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Claim {claim_id} is already {claim.status} and cannot be rejected",
        )
    if actor.employee_id is not None and actor.employee_id == claim.employee_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot reject your own claim",
        )
    _authorise_decision(db, actor, claim)

    before = audit.snapshot(claim, AUDIT_CLAIM_FIELDS)
    claim.status = ClaimStatus.REJECTED.value
    claim.approver_id = actor.employee_id
    claim.decision_reason = payload.reason
    claim.decided_at = datetime.now(timezone.utc)
    audit.record(
        db,
        actor=actor,
        action="REJECT",
        entity="Claim",
        entity_id=claim.id,
        before=before,
        after=audit.snapshot(claim, AUDIT_CLAIM_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(claim)
    return _serialise_claim(db, claim)


@router.get("/summary", response_model=ClaimSummary)
def get_claims_summary(
    db: DbSession,
    viewer: ManagerOrHrUser,
    employee_id: int | None = None,
    year: int | None = None,
) -> ClaimSummary:
    """Return an aggregated claims report.

    HR may report across everyone or one employee; MANAGER is restricted to their own
    direct reports.

    Args:
        db: The request database session.
        viewer: The authenticated manager or HR user.
        employee_id: Restrict the report to one employee.
        year: Restrict the report to one claim year.

    Returns:
        Totals by claim type and by status.

    Raises:
        HTTPException: 403 when a MANAGER names an employee outside their team.
    """
    is_hr = viewer.role in _HR_ROLE_VALUES
    query = select(Claim)
    if employee_id is not None:
        if not is_hr and employee_id not in _visible_employee_ids(db, viewer):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Employee {employee_id} is not one of your direct reports",
            )
        query = query.where(Claim.employee_id == employee_id)
    elif not is_hr:
        query = query.where(Claim.employee_id.in_(_visible_employee_ids(db, viewer)))
    if year is not None:
        query = query.where(
            Claim.claim_date >= date(year, 1, 1), Claim.claim_date <= date(year, 12, 31)
        )

    claims = list(db.scalars(query))
    type_names: dict[int, str] = {}
    type_totals: dict[int, Decimal] = {}
    type_counts: dict[int, int] = {}
    by_status: dict[str, int] = {}
    total_amount = Decimal("0")
    for claim in claims:
        total_amount += Decimal(claim.amount)
        by_status[claim.status] = by_status.get(claim.status, 0) + 1
        type_totals[claim.claim_type_id] = type_totals.get(
            claim.claim_type_id, Decimal("0")
        ) + Decimal(claim.amount)
        type_counts[claim.claim_type_id] = type_counts.get(claim.claim_type_id, 0) + 1
        if claim.claim_type_id not in type_names:
            claim_type = db.get(ClaimType, claim.claim_type_id)
            type_names[claim.claim_type_id] = claim_type.name if claim_type else ""

    by_type = [
        ClaimSummaryRow(
            claim_type_id=claim_type_id,
            claim_type_name=type_names[claim_type_id],
            count=type_counts[claim_type_id],
            total_amount=type_totals[claim_type_id],
        )
        for claim_type_id in type_totals
    ]

    return ClaimSummary(
        total_count=len(claims),
        total_amount=total_amount,
        by_type=by_type,
        by_status=by_status,
    )


# --- Benefit plans and enrolments -----------------------------------------------------


def _get_plan_or_404(db: DbSession, plan_id: int) -> BenefitPlan:
    """Fetch a benefit plan or raise a 404 naming the id.

    Args:
        db: The request database session.
        plan_id: The benefit plan to fetch.

    Returns:
        The benefit plan.

    Raises:
        HTTPException: 404 when no such plan exists.
    """
    plan = db.get(BenefitPlan, plan_id)
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Benefit plan {plan_id} not found",
        )
    return plan


def _serialise_enrolment(
    db: DbSession, enrolment: BenefitEnrolment
) -> BenefitEnrolmentRead:
    """Serialise a benefit enrolment with joined display names.

    Args:
        db: The request database session.
        enrolment: The enrolment to serialise.

    Returns:
        The serialised enrolment.
    """
    plan = db.get(BenefitPlan, enrolment.benefit_plan_id)
    return BenefitEnrolmentRead(
        id=enrolment.id,
        employee_id=enrolment.employee_id,
        employee_name=_employee_name(db, enrolment.employee_id) or "",
        benefit_plan_id=enrolment.benefit_plan_id,
        benefit_plan_name=plan.name if plan else "",
        enrolled_on=enrolment.enrolled_on,
        ends_on=enrolment.ends_on,
        is_active=enrolment.is_active,
    )


@benefits_router.get("/plans", response_model=Page[BenefitPlanRead])
def list_benefit_plans(
    db: DbSession,
    _viewer: CurrentUser,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[BenefitPlanRead]:
    """List benefit plans. Every authenticated role may read.

    Args:
        db: The request database session.
        _viewer: The authenticated user.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of benefit plans.
    """
    query = select(BenefitPlan).order_by(BenefitPlan.name)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.offset((page - 1) * size).limit(size)).all()
    return Page[BenefitPlanRead](items=list(rows), total=total, page=page, size=size)


@benefits_router.post(
    "/plans", response_model=BenefitPlanRead, status_code=status.HTTP_201_CREATED
)
def create_benefit_plan(
    payload: BenefitPlanCreate, db: DbSession, actor: HrUser, request: Request
) -> BenefitPlan:
    """Create a benefit plan. HR only.

    Args:
        payload: The new plan's details.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created benefit plan.

    Raises:
        HTTPException: 409 on a duplicate code.
    """
    if db.scalar(select(BenefitPlan).where(BenefitPlan.code == payload.code)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Benefit plan code {payload.code} is already in use",
        )
    data = payload.model_dump()
    data["annual_value"] = from_cents(data["annual_value"])
    data["employee_contribution"] = from_cents(data["employee_contribution"])
    plan = BenefitPlan(**data)
    db.add(plan)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="BenefitPlan",
        entity_id=plan.id,
        after=audit.snapshot(plan, AUDIT_PLAN_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(plan)
    return plan


@benefits_router.patch("/plans/{plan_id}", response_model=BenefitPlanRead)
def update_benefit_plan(
    plan_id: int,
    payload: BenefitPlanUpdate,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> BenefitPlan:
    """Update a benefit plan. HR only.

    Args:
        plan_id: The benefit plan to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated benefit plan.
    """
    plan = _get_plan_or_404(db, plan_id)
    before = audit.snapshot(plan, AUDIT_PLAN_FIELDS)
    changes = payload.model_dump(exclude_unset=True)
    for field in ("annual_value", "employee_contribution"):
        if field in changes and changes[field] is not None:
            changes[field] = from_cents(changes[field])
    for field, value in changes.items():
        setattr(plan, field, value)
    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="BenefitPlan",
        entity_id=plan.id,
        before=before,
        after=audit.snapshot(plan, AUDIT_PLAN_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(plan)
    return plan


@benefits_router.post(
    "/enrol", response_model=BenefitEnrolmentRead, status_code=status.HTTP_201_CREATED
)
def enrol_in_benefit(
    payload: BenefitEnrolmentCreate, db: DbSession, actor: AnyUser, request: Request
) -> BenefitEnrolmentRead:
    """Enrol in a benefit plan.

    Any authenticated employee may enrol themselves. HR may enrol on behalf of another
    employee via ``employee_id``.

    Args:
        payload: The enrolment details.
        db: The request database session.
        actor: The authenticated user.
        request: The incoming request, for audit context.

    Returns:
        The created enrolment.

    Raises:
        HTTPException: 403 when a non-HR caller names another employee or has no linked
            employee record; 404 for an unknown employee or an inactive/unknown plan;
            409 when already actively enrolled in the plan.
    """
    is_hr = actor.role in _HR_ROLE_VALUES
    if (
        payload.employee_id is not None
        and payload.employee_id != actor.employee_id
        and not is_hr
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You may only enrol yourself in a benefit plan",
        )
    employee_id = (
        payload.employee_id if (payload.employee_id and is_hr) else actor.employee_id
    )
    if employee_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is not linked to an employee record",
        )
    _get_employee_or_404(db, employee_id)
    plan = _get_plan_or_404(db, payload.benefit_plan_id)
    if not plan.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Benefit plan {plan.name} is not currently active",
        )

    existing = db.scalar(
        select(BenefitEnrolment).where(
            BenefitEnrolment.employee_id == employee_id,
            BenefitEnrolment.benefit_plan_id == plan.id,
            BenefitEnrolment.is_active.is_(True),
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Already actively enrolled in {plan.name}",
        )

    enrolment = BenefitEnrolment(
        employee_id=employee_id,
        benefit_plan_id=plan.id,
        enrolled_on=payload.enrolled_on or date.today(),
        is_active=True,
    )
    db.add(enrolment)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="BenefitEnrolment",
        entity_id=enrolment.id,
        after=audit.snapshot(enrolment, AUDIT_ENROLMENT_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(enrolment)
    return _serialise_enrolment(db, enrolment)


@benefits_router.get("/enrolments/me", response_model=list[BenefitEnrolmentRead])
def get_my_enrolments(db: DbSession, actor: CurrentUser) -> list[BenefitEnrolmentRead]:
    """Return the authenticated user's own benefit enrolments.

    Args:
        db: The request database session.
        actor: The authenticated user.

    Returns:
        The caller's enrolments.

    Raises:
        HTTPException: 403 when the account has no linked employee record.
    """
    if actor.employee_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is not linked to an employee record",
        )
    rows = db.scalars(
        select(BenefitEnrolment).where(
            BenefitEnrolment.employee_id == actor.employee_id
        )
    ).all()
    return [_serialise_enrolment(db, row) for row in rows]


@benefits_router.post(
    "/enrolments/{enrolment_id}/withdraw", response_model=BenefitEnrolmentRead
)
def withdraw_enrolment(
    enrolment_id: int, db: DbSession, actor: CurrentUser, request: Request
) -> BenefitEnrolmentRead:
    """Withdraw from a benefit plan.

    The enrolled employee, or HR, may withdraw. Delete-style: the enrolment is closed
    (``is_active=False``, ``ends_on`` set to today) rather than removed, preserving
    history.

    Args:
        enrolment_id: The enrolment to withdraw.
        db: The request database session.
        actor: The authenticated user.
        request: The incoming request, for audit context.

    Returns:
        The closed enrolment.

    Raises:
        HTTPException: 403 when the actor is neither the enrolled employee nor HR;
            404 when no such enrolment exists; 409 when already withdrawn.
    """
    enrolment = db.get(BenefitEnrolment, enrolment_id)
    if enrolment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Benefit enrolment {enrolment_id} not found",
        )
    is_hr = actor.role in _HR_ROLE_VALUES
    if not is_hr and actor.employee_id != enrolment.employee_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You may only withdraw your own benefit enrolment",
        )
    if not enrolment.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Benefit enrolment {enrolment_id} has already been withdrawn",
        )

    before = audit.snapshot(enrolment, AUDIT_ENROLMENT_FIELDS)
    enrolment.is_active = False
    enrolment.ends_on = date.today()
    audit.record(
        db,
        actor=actor,
        action="WITHDRAW",
        entity="BenefitEnrolment",
        entity_id=enrolment.id,
        before=before,
        after=audit.snapshot(enrolment, AUDIT_ENROLMENT_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(enrolment)
    return _serialise_enrolment(db, enrolment)
