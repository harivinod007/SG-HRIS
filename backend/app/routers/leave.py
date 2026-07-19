"""Leave management routes: types, requests, approvals, balances and calendar.

Follows app/routers/employees.py: an explicit role guard on every endpoint, explicit
audit calls at every mutation, and edge cases answered with a specific status code and a
message naming the offending value.
"""

from calendar import monthrange
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select

from app.deps import (
    AnyUser,
    CurrentUser,
    DbSession,
    HrUser,
    ManagerOrHrUser,
    get_current_active_employee,
)
from app.models.employee import Employee
from app.models.leave import LeaveBalance, LeaveRequest, LeaveRequestStatus, LeaveType
from app.models.user import User
from app.schemas.common import Page
from app.schemas.leave import (
    LeaveBalanceRead,
    LeaveCalendarEntry,
    LeaveDecisionRequest,
    LeavePendingCount,
    LeaveRequestCreate,
    LeaveRequestRead,
    LeaveTypeCreate,
    LeaveTypeRead,
    LeaveTypeUpdate,
)
from app.security import HR_ROLES, Role
from app.services import audit, leave_engine

router = APIRouter(prefix="/leave", tags=["leave"])

#: A user guaranteed to carry an ``employee_id``, for self-service endpoints.
EmployeeUser = Annotated[User, Depends(get_current_active_employee)]

AUDIT_TYPE_FIELDS = [
    "name",
    "code",
    "default_days_per_year",
    "requires_attachment",
    "is_paid",
]
AUDIT_REQUEST_FIELDS = [
    "employee_id",
    "leave_type_id",
    "start_date",
    "end_date",
    "is_half_day",
    "days_requested",
    "status",
    "approver_id",
    "decision_reason",
]

_HR_ROLE_VALUES = {role.value for role in HR_ROLES}


def _get_type_or_404(db: DbSession, leave_type_id: int) -> LeaveType:
    """Fetch a leave type or raise a 404 naming the id.

    Args:
        db: The request database session.
        leave_type_id: The leave type to fetch.

    Returns:
        The leave type.

    Raises:
        HTTPException: 404 when no such leave type exists.
    """
    leave_type = db.get(LeaveType, leave_type_id)
    if leave_type is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Leave type {leave_type_id} not found",
        )
    return leave_type


def _get_request_or_404(db: DbSession, request_id: int) -> LeaveRequest:
    """Fetch a leave request or raise a 404 naming the id.

    Args:
        db: The request database session.
        request_id: The leave request to fetch.

    Returns:
        The leave request.

    Raises:
        HTTPException: 404 when no such request exists.
    """
    leave_request = db.get(LeaveRequest, request_id)
    if leave_request is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Leave request {request_id} not found",
        )
    return leave_request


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
    """Return the employee ids a MANAGER may see leave data for: self plus direct reports.

    Args:
        db: The request database session.
        viewer: The authenticated manager.

    Returns:
        The set of visible employee ids.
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


def _serialise_request(db: DbSession, leave_request: LeaveRequest) -> LeaveRequestRead:
    """Serialise a leave request with joined display names.

    Args:
        db: The request database session.
        leave_request: The leave request to serialise.

    Returns:
        The serialised request.
    """
    leave_type = db.get(LeaveType, leave_request.leave_type_id)
    return LeaveRequestRead(
        id=leave_request.id,
        employee_id=leave_request.employee_id,
        employee_name=_employee_name(db, leave_request.employee_id) or "",
        leave_type_id=leave_request.leave_type_id,
        leave_type_name=leave_type.name if leave_type else "",
        start_date=leave_request.start_date,
        end_date=leave_request.end_date,
        is_half_day=leave_request.is_half_day,
        days_requested=leave_request.days_requested,
        reason=leave_request.reason,
        status=leave_request.status,
        approver_id=leave_request.approver_id,
        approver_name=_employee_name(db, leave_request.approver_id),
        decision_reason=leave_request.decision_reason,
        decided_at=leave_request.decided_at,
        created_at=leave_request.created_at,
    )


def _serialise_balance(
    db: DbSession,
    balance: LeaveBalance,
    leave_type: LeaveType,
    carried_forward: Decimal,
) -> LeaveBalanceRead:
    """Serialise a materialised leave balance.

    Args:
        db: The request database session.
        balance: The materialised balance row.
        leave_type: The leave type the balance belongs to.
        carried_forward: The carried-forward days from the underlying entitlement.

    Returns:
        The serialised balance, including the computed available days.
    """
    return LeaveBalanceRead(
        employee_id=balance.employee_id,
        employee_name=_employee_name(db, balance.employee_id) or "",
        leave_type_id=balance.leave_type_id,
        leave_type_name=leave_type.name,
        year=balance.year,
        entitled_days=balance.entitled_days,
        carried_forward_days=carried_forward,
        taken_days=balance.taken_days,
        pending_days=balance.pending_days,
        available_days=leave_engine.available_days(balance),
    )


def _authorise_decision(
    db: DbSession, actor: User, leave_request: LeaveRequest
) -> None:
    """Raise 403 unless the actor may approve or reject this request.

    HR may decide any request. A MANAGER may decide only their own direct report's
    request. When the employee has no manager assigned, only HR may decide — this is the
    documented fallback for an employee without a manager.

    Args:
        db: The request database session.
        actor: The authenticated approver.
        leave_request: The request being decided.

    Raises:
        HTTPException: 403 when the actor lacks approval authority over the employee.
    """
    if actor.role in _HR_ROLE_VALUES:
        return
    employee = db.get(Employee, leave_request.employee_id)
    if employee is not None and employee.manager_id == actor.employee_id:
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have approval authority over this employee's leave",
    )


@router.get("/types", response_model=Page[LeaveTypeRead])
def list_leave_types(
    db: DbSession,
    _viewer: CurrentUser,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[LeaveTypeRead]:
    """List leave types. Every authenticated role may read.

    Args:
        db: The request database session.
        _viewer: The authenticated user.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of leave types.
    """
    query = select(LeaveType).order_by(LeaveType.name)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.offset((page - 1) * size).limit(size)).all()
    return Page[LeaveTypeRead](items=list(rows), total=total, page=page, size=size)


@router.post(
    "/types", response_model=LeaveTypeRead, status_code=status.HTTP_201_CREATED
)
def create_leave_type(
    payload: LeaveTypeCreate, db: DbSession, actor: HrUser, request: Request
) -> LeaveType:
    """Create a leave type. HR only.

    Args:
        payload: The new leave type's details.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created leave type.

    Raises:
        HTTPException: 409 on a duplicate code.
    """
    if db.scalar(select(LeaveType).where(LeaveType.code == payload.code)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Leave type code {payload.code} is already in use",
        )
    leave_type = LeaveType(**payload.model_dump())
    db.add(leave_type)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="LeaveType",
        entity_id=leave_type.id,
        after=audit.snapshot(leave_type, AUDIT_TYPE_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(leave_type)
    return leave_type


@router.patch("/types/{leave_type_id}", response_model=LeaveTypeRead)
def update_leave_type(
    leave_type_id: int,
    payload: LeaveTypeUpdate,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> LeaveType:
    """Update a leave type. HR only.

    Args:
        leave_type_id: The leave type to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated leave type.
    """
    leave_type = _get_type_or_404(db, leave_type_id)
    before = audit.snapshot(leave_type, AUDIT_TYPE_FIELDS)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(leave_type, field, value)
    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="LeaveType",
        entity_id=leave_type.id,
        before=before,
        after=audit.snapshot(leave_type, AUDIT_TYPE_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(leave_type)
    return leave_type


@router.post(
    "/requests", response_model=LeaveRequestRead, status_code=status.HTTP_201_CREATED
)
def create_leave_request(
    payload: LeaveRequestCreate, db: DbSession, actor: AnyUser, request: Request
) -> LeaveRequestRead:
    """Submit a leave request.

    Any authenticated employee may submit for themselves. HR may submit on behalf of
    another employee via ``employee_id``.

    Args:
        payload: The leave request details.
        db: The request database session.
        actor: The authenticated user submitting the request.
        request: The incoming request, for audit context.

    Returns:
        The created leave request.

    Raises:
        HTTPException: 403 when a non-HR caller names another employee or has no linked
            employee record; 404 for an unknown employee or leave type; 409 on an
            overlapping request or when the request would exceed the available balance
            (naming the shortfall in days).
    """
    is_hr = actor.role in _HR_ROLE_VALUES
    if (
        payload.employee_id is not None
        and payload.employee_id != actor.employee_id
        and not is_hr
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You may only submit leave requests for yourself",
        )
    employee_id = (
        payload.employee_id if (payload.employee_id and is_hr) else actor.employee_id
    )
    if employee_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is not linked to an employee record",
        )
    employee = _get_employee_or_404(db, employee_id)
    leave_type = _get_type_or_404(db, payload.leave_type_id)

    if leave_engine.has_overlap(db, employee_id, payload.start_date, payload.end_date):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Leave dates {payload.start_date.isoformat()} to "
                f"{payload.end_date.isoformat()} overlap an existing leave request"
            ),
        )

    days_requested = leave_engine.compute_days_requested(
        payload.start_date, payload.end_date, payload.is_half_day
    )
    year = payload.start_date.year
    balance = leave_engine.recompute_balance(db, employee.id, leave_type.id, year)
    available = leave_engine.available_days(balance)
    if days_requested > available:
        shortfall = days_requested - available
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Leave request for {days_requested} day(s) exceeds the available "
                f"balance of {available} day(s), short by {shortfall} day(s)"
            ),
        )

    leave_request = LeaveRequest(
        employee_id=employee.id,
        leave_type_id=leave_type.id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        is_half_day=payload.is_half_day,
        days_requested=days_requested,
        reason=payload.reason,
        status=LeaveRequestStatus.PENDING.value,
    )
    db.add(leave_request)
    db.flush()
    leave_engine.recompute_balance(db, employee.id, leave_type.id, year)

    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="LeaveRequest",
        entity_id=leave_request.id,
        after=audit.snapshot(leave_request, AUDIT_REQUEST_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(leave_request)
    return _serialise_request(db, leave_request)


@router.get("/requests", response_model=Page[LeaveRequestRead])
def list_leave_requests(
    db: DbSession,
    viewer: CurrentUser,
    employee_id: int | None = None,
    request_status: Annotated[str | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[LeaveRequestRead]:
    """List leave requests, scoped by role.

    EMPLOYEE sees only their own requests. MANAGER sees their own plus their direct
    reports'. HR sees all.

    Args:
        db: The request database session.
        viewer: The authenticated user.
        employee_id: Restrict to one employee (HR: any; MANAGER: must be visible).
        request_status: Restrict to one request status.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of leave requests.

    Raises:
        HTTPException: 403 when a MANAGER names an employee outside their team, or the
            viewer has no linked employee record; 422 for an unrecognised status filter.
    """
    is_hr = viewer.role in _HR_ROLE_VALUES
    query = select(LeaveRequest)

    if is_hr:
        if employee_id is not None:
            query = query.where(LeaveRequest.employee_id == employee_id)
    elif viewer.role == Role.MANAGER.value:
        visible = _visible_employee_ids(db, viewer)
        if employee_id is not None:
            if employee_id not in visible:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Employee {employee_id} is not one of your direct reports",
                )
            visible = {employee_id}
        query = query.where(LeaveRequest.employee_id.in_(visible))
    else:
        if viewer.employee_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account is not linked to an employee record",
            )
        query = query.where(LeaveRequest.employee_id == viewer.employee_id)

    if request_status:
        valid_statuses = {s.value for s in LeaveRequestStatus}
        if request_status not in valid_statuses:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unrecognised leave status {request_status!r}",
            )
        query = query.where(LeaveRequest.status == request_status)

    query = query.order_by(LeaveRequest.created_at.desc())
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.offset((page - 1) * size).limit(size)).all()
    return Page[LeaveRequestRead](
        items=[_serialise_request(db, row) for row in rows],
        total=total,
        page=page,
        size=size,
    )


@router.post("/requests/{request_id}/approve", response_model=LeaveRequestRead)
def approve_leave_request(
    request_id: int,
    payload: LeaveDecisionRequest,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> LeaveRequestRead:
    """Approve a pending leave request.

    Args:
        request_id: The leave request to approve.
        payload: The decision payload (an optional reason).
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The approved leave request.

    Raises:
        HTTPException: 403 when approving one's own request or lacking approval
            authority over the employee; 409 when the request is not PENDING.
    """
    leave_request = _get_request_or_404(db, request_id)
    if leave_request.status != LeaveRequestStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Leave request {request_id} is already {leave_request.status} "
                "and cannot be approved"
            ),
        )
    if actor.employee_id is not None and actor.employee_id == leave_request.employee_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot approve your own leave request",
        )
    _authorise_decision(db, actor, leave_request)

    before = audit.snapshot(leave_request, AUDIT_REQUEST_FIELDS)
    leave_request.status = LeaveRequestStatus.APPROVED.value
    leave_request.approver_id = actor.employee_id
    leave_request.decision_reason = payload.reason
    leave_request.decided_at = datetime.now(timezone.utc)
    db.flush()
    leave_engine.recompute_balance(
        db,
        leave_request.employee_id,
        leave_request.leave_type_id,
        leave_request.start_date.year,
    )

    audit.record(
        db,
        actor=actor,
        action="APPROVE",
        entity="LeaveRequest",
        entity_id=leave_request.id,
        before=before,
        after=audit.snapshot(leave_request, AUDIT_REQUEST_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(leave_request)
    return _serialise_request(db, leave_request)


@router.post("/requests/{request_id}/reject", response_model=LeaveRequestRead)
def reject_leave_request(
    request_id: int,
    payload: LeaveDecisionRequest,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> LeaveRequestRead:
    """Reject a pending leave request, capturing a reason.

    Args:
        request_id: The leave request to reject.
        payload: The decision payload, carrying the rejection reason.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The rejected leave request.

    Raises:
        HTTPException: 403 when rejecting one's own request or lacking approval
            authority over the employee; 409 when the request is not PENDING.
    """
    leave_request = _get_request_or_404(db, request_id)
    if leave_request.status != LeaveRequestStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Leave request {request_id} is already {leave_request.status} "
                "and cannot be rejected"
            ),
        )
    if actor.employee_id is not None and actor.employee_id == leave_request.employee_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot reject your own leave request",
        )
    _authorise_decision(db, actor, leave_request)

    before = audit.snapshot(leave_request, AUDIT_REQUEST_FIELDS)
    leave_request.status = LeaveRequestStatus.REJECTED.value
    leave_request.approver_id = actor.employee_id
    leave_request.decision_reason = payload.reason
    leave_request.decided_at = datetime.now(timezone.utc)
    db.flush()
    leave_engine.recompute_balance(
        db,
        leave_request.employee_id,
        leave_request.leave_type_id,
        leave_request.start_date.year,
    )

    audit.record(
        db,
        actor=actor,
        action="REJECT",
        entity="LeaveRequest",
        entity_id=leave_request.id,
        before=before,
        after=audit.snapshot(leave_request, AUDIT_REQUEST_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(leave_request)
    return _serialise_request(db, leave_request)


@router.post("/requests/{request_id}/cancel", response_model=LeaveRequestRead)
def cancel_leave_request(
    request_id: int,
    payload: LeaveDecisionRequest,
    db: DbSession,
    actor: CurrentUser,
    request: Request,
) -> LeaveRequestRead:
    """Cancel a leave request.

    The requesting employee, or HR, may cancel a PENDING or APPROVED request.

    Args:
        request_id: The leave request to cancel.
        payload: The decision payload (an optional reason).
        db: The request database session.
        actor: The authenticated user.
        request: The incoming request, for audit context.

    Returns:
        The cancelled leave request.

    Raises:
        HTTPException: 403 when the actor is neither the requester nor HR; 409 when the
            request is already REJECTED or CANCELLED.
    """
    leave_request = _get_request_or_404(db, request_id)
    is_hr = actor.role in _HR_ROLE_VALUES
    if not is_hr and actor.employee_id != leave_request.employee_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You may only cancel your own leave request",
        )
    if leave_request.status not in {
        LeaveRequestStatus.PENDING.value,
        LeaveRequestStatus.APPROVED.value,
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Leave request {request_id} is already {leave_request.status} "
                "and cannot be cancelled"
            ),
        )

    before = audit.snapshot(leave_request, AUDIT_REQUEST_FIELDS)
    leave_request.status = LeaveRequestStatus.CANCELLED.value
    if payload.reason:
        leave_request.decision_reason = payload.reason
    db.flush()
    leave_engine.recompute_balance(
        db,
        leave_request.employee_id,
        leave_request.leave_type_id,
        leave_request.start_date.year,
    )

    audit.record(
        db,
        actor=actor,
        action="CANCEL",
        entity="LeaveRequest",
        entity_id=leave_request.id,
        before=before,
        after=audit.snapshot(leave_request, AUDIT_REQUEST_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(leave_request)
    return _serialise_request(db, leave_request)


@router.get("/balances/me", response_model=list[LeaveBalanceRead])
def get_my_balances(db: DbSession, actor: EmployeeUser) -> list[LeaveBalanceRead]:
    """Return the authenticated employee's leave balances for the current year.

    Args:
        db: The request database session.
        actor: The authenticated employee.

    Returns:
        One balance row per leave type, freshly recomputed.
    """
    year = date.today().year
    leave_types = db.scalars(select(LeaveType).order_by(LeaveType.name)).all()
    employee = _get_employee_or_404(db, actor.employee_id)
    results = []
    for leave_type in leave_types:
        entitlement = leave_engine.get_or_create_entitlement(
            db, employee, leave_type, year
        )
        balance = leave_engine.recompute_balance(db, employee.id, leave_type.id, year)
        results.append(
            _serialise_balance(
                db, balance, leave_type, entitlement.carried_forward_days
            )
        )
    db.commit()
    return results


@router.get("/balances", response_model=list[LeaveBalanceRead])
def get_employee_balances(
    db: DbSession,
    viewer: ManagerOrHrUser,
    employee_id: int,
    year: int | None = None,
) -> list[LeaveBalanceRead]:
    """Return one employee's leave balances. HR may query anyone; MANAGER only their
    direct reports.

    Args:
        db: The request database session.
        viewer: The authenticated manager or HR user.
        employee_id: The employee whose balances are requested.
        year: The balance year; defaults to the current year.

    Returns:
        One balance row per leave type, freshly recomputed.

    Raises:
        HTTPException: 403 when a MANAGER names an employee outside their team; 404 for
            an unknown employee.
    """
    is_hr = viewer.role in _HR_ROLE_VALUES
    if not is_hr and employee_id not in _visible_employee_ids(db, viewer):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Employee {employee_id} is not one of your direct reports",
        )
    employee = _get_employee_or_404(db, employee_id)
    target_year = year or date.today().year
    leave_types = db.scalars(select(LeaveType).order_by(LeaveType.name)).all()
    results = []
    for leave_type in leave_types:
        entitlement = leave_engine.get_or_create_entitlement(
            db, employee, leave_type, target_year
        )
        balance = leave_engine.recompute_balance(
            db, employee.id, leave_type.id, target_year
        )
        results.append(
            _serialise_balance(
                db, balance, leave_type, entitlement.carried_forward_days
            )
        )
    db.commit()
    return results


@router.get("/calendar", response_model=list[LeaveCalendarEntry])
def get_leave_calendar(
    db: DbSession,
    viewer: CurrentUser,
    month: Annotated[str, Query(description="YYYY-MM")],
) -> list[LeaveCalendarEntry]:
    """Return team leave for a calendar month, scoped by role like GET /requests.

    Args:
        db: The request database session.
        viewer: The authenticated user.
        month: The target month as ``YYYY-MM``.

    Returns:
        Approved and pending leave entries overlapping the month.

    Raises:
        HTTPException: 422 when ``month`` is not a valid ``YYYY-MM`` value; 403 when the
            viewer has no linked employee record.
    """
    try:
        year_str, month_str = month.split("-", 1)
        year, month_num = int(year_str), int(month_str)
        first_day = date(year, month_num, 1)
    except (ValueError, IndexError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid month {month!r}: expected YYYY-MM",
        ) from exc
    last_day = date(year, month_num, monthrange(year, month_num)[1])

    query = select(LeaveRequest).where(
        LeaveRequest.status.in_(leave_engine.ACTIVE_STATUSES),
        LeaveRequest.start_date <= last_day,
        LeaveRequest.end_date >= first_day,
    )

    is_hr = viewer.role in _HR_ROLE_VALUES
    if not is_hr:
        if viewer.role == Role.MANAGER.value:
            visible = _visible_employee_ids(db, viewer)
        else:
            if viewer.employee_id is None:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="This account is not linked to an employee record",
                )
            visible = {viewer.employee_id}
        query = query.where(LeaveRequest.employee_id.in_(visible))

    rows = db.scalars(query.order_by(LeaveRequest.start_date)).all()
    entries = []
    for row in rows:
        leave_type = db.get(LeaveType, row.leave_type_id)
        entries.append(
            LeaveCalendarEntry(
                employee_id=row.employee_id,
                employee_name=_employee_name(db, row.employee_id) or "",
                leave_type_id=row.leave_type_id,
                leave_type_name=leave_type.name if leave_type else "",
                start_date=row.start_date,
                end_date=row.end_date,
                is_half_day=row.is_half_day,
                status=row.status,
            )
        )
    return entries


@router.get("/pending-count", response_model=LeavePendingCount)
def get_pending_count(db: DbSession, viewer: ManagerOrHrUser) -> LeavePendingCount:
    """Return the count of leave requests awaiting the viewer's decision.

    HR sees every pending request; a MANAGER sees only their direct reports' pending
    requests (never their own — an approver cannot decide their own request).

    Args:
        db: The request database session.
        viewer: The authenticated manager or HR user.

    Returns:
        The pending count for the dashboard widget.
    """
    is_hr = viewer.role in _HR_ROLE_VALUES
    query = (
        select(func.count())
        .select_from(LeaveRequest)
        .where(LeaveRequest.status == LeaveRequestStatus.PENDING.value)
    )
    if not is_hr:
        visible = _visible_employee_ids(db, viewer)
        visible.discard(viewer.employee_id)
        query = query.where(LeaveRequest.employee_id.in_(visible))
    count = db.scalar(query) or 0
    return LeavePendingCount(pending_count=count)
