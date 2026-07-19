"""Leave accrual, balance and overlap logic.

No FastAPI imports here (docs/CONTRACT.md's model -> schema -> service -> router
layering): every function returns plain data or booleans, and the router translates
that into the appropriate HTTP status and message.
"""

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.employee import Employee, EmploymentType
from app.models.leave import (
    LeaveBalance,
    LeaveEntitlement,
    LeaveRequest,
    LeaveRequestStatus,
    LeaveType,
)

#: Fraction of a full leave-type entitlement each employment type accrues per year.
ACCRUAL_FACTORS: dict[str, Decimal] = {
    EmploymentType.FULL_TIME.value: Decimal("1.0"),
    EmploymentType.PART_TIME.value: Decimal("0.5"),
    EmploymentType.CONTRACT.value: Decimal("0.5"),
    EmploymentType.INTERN.value: Decimal("0.0"),
}

#: Statuses that occupy a day on the calendar for overlap and balance purposes.
ACTIVE_STATUSES = (LeaveRequestStatus.APPROVED.value, LeaveRequestStatus.PENDING.value)


def count_working_days(start: date, end: date) -> Decimal:
    """Count weekdays (Monday-Friday) between two dates, inclusive of both ends.

    Args:
        start: The first day of leave.
        end: The last day of leave.

    Returns:
        The number of weekdays as a Decimal. Zero when ``end`` precedes ``start``.
    """
    if end < start:
        return Decimal("0")
    days = 0
    current = start
    one_day = timedelta(days=1)
    while current <= end:
        if current.weekday() < 5:
            days += 1
        current += one_day
    return Decimal(days)


def compute_days_requested(start: date, end: date, is_half_day: bool) -> Decimal:
    """Compute the number of leave days a request represents.

    Args:
        start: The first day of leave.
        end: The last day of leave.
        is_half_day: Whether this is a half-day request. Callers must have already
            validated that a half-day request spans a single date.

    Returns:
        ``Decimal("0.5")`` for a half-day request, otherwise the count of working days
        excluding weekends.
    """
    if is_half_day:
        return Decimal("0.5")
    return count_working_days(start, end)


def has_overlap(
    db: Session,
    employee_id: int,
    start: date,
    end: date,
    exclude_request_id: int | None = None,
) -> bool:
    """Return whether a date range collides with an existing active leave request.

    An APPROVED or PENDING request for the same employee, of any leave type, that shares
    at least one calendar day with ``[start, end]`` counts as a collision.

    Args:
        db: The active database session.
        employee_id: The employee to check.
        start: The candidate request's first day.
        end: The candidate request's last day.
        exclude_request_id: A request id to ignore (used when re-checking on update).

    Returns:
        True when a colliding request exists.
    """
    query = select(LeaveRequest.id).where(
        LeaveRequest.employee_id == employee_id,
        LeaveRequest.status.in_(ACTIVE_STATUSES),
        LeaveRequest.start_date <= end,
        LeaveRequest.end_date >= start,
    )
    if exclude_request_id is not None:
        query = query.where(LeaveRequest.id != exclude_request_id)
    return db.scalar(query.limit(1)) is not None


def get_or_create_entitlement(
    db: Session, employee: Employee, leave_type: LeaveType, year: int
) -> LeaveEntitlement:
    """Fetch an employee's entitlement for a leave type and year, creating it if absent.

    A new entitlement accrues ``leave_type.default_days_per_year`` scaled by the
    employee's employment-type accrual factor (see :data:`ACCRUAL_FACTORS`).

    Args:
        db: The active database session.
        employee: The employee.
        leave_type: The leave type.
        year: The entitlement year.

    Returns:
        The existing or newly created entitlement.
    """
    entitlement = db.scalar(
        select(LeaveEntitlement).where(
            LeaveEntitlement.employee_id == employee.id,
            LeaveEntitlement.leave_type_id == leave_type.id,
            LeaveEntitlement.year == year,
        )
    )
    if entitlement is not None:
        return entitlement

    factor = ACCRUAL_FACTORS.get(employee.employment_type, Decimal("1.0"))
    entitled_days = (Decimal(leave_type.default_days_per_year) * factor).quantize(
        Decimal("0.1")
    )
    entitlement = LeaveEntitlement(
        employee_id=employee.id,
        leave_type_id=leave_type.id,
        year=year,
        entitled_days=entitled_days,
        carried_forward_days=Decimal("0.0"),
    )
    db.add(entitlement)
    db.flush()
    return entitlement


def recompute_balance(
    db: Session, employee_id: int, leave_type_id: int, year: int
) -> LeaveBalance:
    """Recompute and persist an employee's materialised leave balance.

    ``balance.entitled_days`` stores the combined opening balance (entitled plus any
    carried-forward days); ``available_days`` therefore reduces to
    ``entitled_days - taken_days - pending_days``.

    Args:
        db: The active database session.
        employee_id: The employee.
        leave_type_id: The leave type.
        year: The balance year.

    Returns:
        The refreshed :class:`LeaveBalance` row.

    Raises:
        ValueError: If the employee or leave type does not exist.
    """
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise ValueError(f"Employee {employee_id} not found")
    leave_type = db.get(LeaveType, leave_type_id)
    if leave_type is None:
        raise ValueError(f"Leave type {leave_type_id} not found")

    entitlement = get_or_create_entitlement(db, employee, leave_type, year)

    year_start = date(year, 1, 1)
    year_end = date(year, 12, 31)

    taken = db.scalar(
        select(func.coalesce(func.sum(LeaveRequest.days_requested), 0)).where(
            LeaveRequest.employee_id == employee_id,
            LeaveRequest.leave_type_id == leave_type_id,
            LeaveRequest.status == LeaveRequestStatus.APPROVED.value,
            LeaveRequest.start_date >= year_start,
            LeaveRequest.start_date <= year_end,
        )
    )
    pending = db.scalar(
        select(func.coalesce(func.sum(LeaveRequest.days_requested), 0)).where(
            LeaveRequest.employee_id == employee_id,
            LeaveRequest.leave_type_id == leave_type_id,
            LeaveRequest.status == LeaveRequestStatus.PENDING.value,
            LeaveRequest.start_date >= year_start,
            LeaveRequest.start_date <= year_end,
        )
    )

    balance = db.scalar(
        select(LeaveBalance).where(
            LeaveBalance.employee_id == employee_id,
            LeaveBalance.leave_type_id == leave_type_id,
            LeaveBalance.year == year,
        )
    )
    if balance is None:
        balance = LeaveBalance(
            employee_id=employee_id, leave_type_id=leave_type_id, year=year
        )
        db.add(balance)

    balance.entitled_days = Decimal(entitlement.entitled_days) + Decimal(
        entitlement.carried_forward_days
    )
    balance.taken_days = Decimal(taken or 0)
    balance.pending_days = Decimal(pending or 0)
    db.flush()
    return balance


def available_days(balance: LeaveBalance) -> Decimal:
    """Return the days still available against a balance.

    Args:
        balance: The materialised leave balance.

    Returns:
        ``entitled_days - taken_days - pending_days``.
    """
    return (
        Decimal(balance.entitled_days)
        - Decimal(balance.taken_days)
        - Decimal(balance.pending_days)
    )
