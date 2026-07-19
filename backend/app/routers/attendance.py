"""Time and attendance routes: shifts, roster, clock-in/out and overtime.

Every mutating endpoint declares an explicit role guard per docs/CONTRACT.md §3. Clock-in,
clock-out and overtime requests are self-service by default (any authenticated user acting
on their own linked employee record); rostering, shift management and overtime
approval/rejection are restricted to ``ManagerOrHrUser``.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select

from app.deps import AnyUser, CurrentUser, DbSession, ManagerOrHrUser, manager_or_hr
from app.models.attendance import (
    AttendanceRecord,
    OvertimeClass,
    OvertimeRequest,
    OvertimeStatus,
    RosterAssignment,
    Shift,
)
from app.models.employee import Employee, EmployeeStatus
from app.schemas.attendance import (
    AttendanceRecordRead,
    ClockInRequest,
    ClockOutRequest,
    OvertimeRejectRequest,
    OvertimeRequestCreate,
    OvertimeRequestRead,
    RosterAssignmentCreate,
    RosterAssignmentRead,
    RosterDayCell,
    RosterWeekRead,
    RosterWeekRow,
    ShiftCreate,
    ShiftRead,
    ShiftUpdate,
)
from app.schemas.common import Page
from app.security import Role
from app.services import audit
from app.services.employee import can_view_employee
from app.services.money import ZERO, round_sgd
from app.services.overtime import compute_overtime

router = APIRouter(prefix="/attendance", tags=["attendance"])

#: Roles permitted to submit an overtime claim or clock event on someone else's behalf.
_DELEGATE_ROLES = {
    Role.ADMIN.value,
    Role.HR_MANAGER.value,
    Role.HR_EXEC.value,
    Role.MANAGER.value,
}

#: Minutes in an hour, used only for converting whole-day scheduling arithmetic — not a
#: statutory constant.
_MINUTES_PER_HOUR = 60
_MINUTES_PER_DAY = 24 * _MINUTES_PER_HOUR
_SECONDS_PER_HOUR = 3600

#: Attributes captured in audit snapshots for a shift.
SHIFT_AUDIT_FIELDS = [
    "name",
    "code",
    "start_time",
    "end_time",
    "break_minutes",
    "is_active",
]


def _client_ip(request: Request) -> str | None:
    """Return the caller's IP address for audit context.

    Args:
        request: The incoming request.

    Returns:
        The client host, or None when unavailable.
    """
    return request.client.host if request.client else None


def _ensure_aware(value: datetime) -> datetime:
    """Make a datetime timezone-aware in UTC.

    SQLite returns naive datetimes; comparing them with timezone-aware values raises
    ``TypeError``. This helper treats a naive datetime as UTC so clock-in/clock-out
    comparisons are always valid.

    Args:
        value: A datetime that may be naive or aware.

    Returns:
        The same instant as a UTC-aware datetime.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _get_shift_or_404(db: DbSession, shift_id: int) -> Shift:
    """Fetch a shift or raise a 404 naming the id.

    Args:
        db: The request database session.
        shift_id: The shift to fetch.

    Returns:
        The shift.

    Raises:
        HTTPException: 404 when no such shift exists.
    """
    shift = db.get(Shift, shift_id)
    if shift is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Shift {shift_id} not found"
        )
    return shift


def _get_overtime_or_404(db: DbSession, overtime_id: int) -> OvertimeRequest:
    """Fetch an overtime request or raise a 404 naming the id.

    Args:
        db: The request database session.
        overtime_id: The overtime request to fetch.

    Returns:
        The overtime request.

    Raises:
        HTTPException: 404 when no such request exists.
    """
    ot = db.get(OvertimeRequest, overtime_id)
    if ot is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Overtime request {overtime_id} not found",
        )
    return ot


def _get_own_employee(db: DbSession, viewer: CurrentUser) -> Employee:
    """Fetch the authenticated user's own linked employee record.

    Args:
        db: The request database session.
        viewer: The authenticated user.

    Returns:
        The linked employee.

    Raises:
        HTTPException: 403 when the account has no linked employee record; 404 when the
            link is stale.
    """
    if viewer.employee_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is not linked to an employee record",
        )
    employee = db.get(Employee, viewer.employee_id)
    if employee is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Linked employee {viewer.employee_id} not found",
        )
    return employee


def _shift_duration_hours(shift: Shift) -> Decimal:
    """Return a shift's scheduled duration in hours, net of its break.

    Handles a shift that crosses midnight (``end_time <= start_time``) by adding a full
    day's minutes before subtracting the break, so the result is never negative.

    Args:
        shift: The shift to measure.

    Returns:
        The scheduled duration in hours, floored at zero.
    """
    start_minutes = shift.start_time.hour * _MINUTES_PER_HOUR + shift.start_time.minute
    end_minutes = shift.end_time.hour * _MINUTES_PER_HOUR + shift.end_time.minute
    span_minutes = end_minutes - start_minutes
    if shift.crosses_midnight:
        span_minutes += _MINUTES_PER_DAY
    net_minutes = max(span_minutes - shift.break_minutes, 0)
    return round_sgd(Decimal(net_minutes) / Decimal(_MINUTES_PER_HOUR))


def _compute_worked_hours(clock_in: datetime, clock_out: datetime) -> Decimal:
    """Compute hours worked between a clock-in and clock-out instant.

    Full timestamps (not just times of day) are stored, so a shift crossing midnight is
    handled automatically by plain datetime subtraction — the result is never negative
    because callers reject a clock-out before its clock-in.

    Args:
        clock_in: The clock-in instant.
        clock_out: The clock-out instant.

    Returns:
        The worked duration in hours, rounded to 2dp.
    """
    seconds = Decimal(str((clock_out - clock_in).total_seconds()))
    return round_sgd(seconds / Decimal(_SECONDS_PER_HOUR))


def _serialise_roster_assignment(
    db: DbSession, assignment: RosterAssignment
) -> RosterAssignmentRead:
    """Serialise a roster assignment, enriching it with employee and shift labels.

    Args:
        db: The request database session.
        assignment: The assignment to serialise.

    Returns:
        The serialised assignment.
    """
    employee = db.get(Employee, assignment.employee_id)
    shift = db.get(Shift, assignment.shift_id)
    return RosterAssignmentRead(
        id=assignment.id,
        employee_id=assignment.employee_id,
        employee_name=employee.full_name if employee else None,
        staff_no=employee.staff_no if employee else None,
        shift_id=assignment.shift_id,
        shift_name=shift.name if shift else None,
        shift_code=shift.code if shift else None,
        roster_date=assignment.roster_date,
        notes=assignment.notes,
    )


def _serialise_attendance(
    db: DbSession, record: AttendanceRecord
) -> AttendanceRecordRead:
    """Serialise an attendance record, enriching it with the employee's identity.

    Args:
        db: The request database session.
        record: The attendance record to serialise.

    Returns:
        The serialised record.
    """
    employee = db.get(Employee, record.employee_id)
    return AttendanceRecordRead(
        id=record.id,
        employee_id=record.employee_id,
        employee_name=employee.full_name if employee else None,
        staff_no=employee.staff_no if employee else None,
        work_date=record.work_date,
        clock_in=record.clock_in,
        clock_out=record.clock_out,
        worked_hours=record.worked_hours,
        late_minutes=record.late_minutes,
        is_absent=record.is_absent,
        remarks=record.remarks,
    )


def _serialise_overtime(db: DbSession, ot: OvertimeRequest) -> OvertimeRequestRead:
    """Serialise an overtime request, enriching it with employee and approver names.

    Args:
        db: The request database session.
        ot: The overtime request to serialise.

    Returns:
        The serialised request.
    """
    employee = db.get(Employee, ot.employee_id)
    approver = db.get(Employee, ot.approver_id) if ot.approver_id else None
    return OvertimeRequestRead(
        id=ot.id,
        employee_id=ot.employee_id,
        employee_name=employee.full_name if employee else None,
        staff_no=employee.staff_no if employee else None,
        work_date=ot.work_date,
        hours=ot.hours,
        overtime_class=ot.overtime_class,
        rate_multiplier=ot.rate_multiplier,
        hourly_rate=ot.hourly_rate,
        amount=ot.amount,
        status=ot.status,
        approver_id=ot.approver_id,
        approver_name=approver.full_name if approver else None,
        payroll_run_id=ot.payroll_run_id,
        reason=ot.reason,
        created_at=ot.created_at,
    )


# ---------------------------------------------------------------------------
# Shifts
# ---------------------------------------------------------------------------


@router.post("/shifts", response_model=ShiftRead, status_code=status.HTTP_201_CREATED)
def create_shift(
    payload: ShiftCreate, db: DbSession, actor: ManagerOrHrUser, request: Request
) -> Shift:
    """Create a shift pattern.

    Args:
        payload: The new shift's details.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The created shift.

    Raises:
        HTTPException: 409 on a duplicate name or code.
    """
    if db.scalar(select(Shift).where(Shift.name == payload.name)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Shift name {payload.name!r} is already in use",
        )
    if db.scalar(select(Shift).where(Shift.code == payload.code)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Shift code {payload.code!r} is already in use",
        )
    shift = Shift(**payload.model_dump())
    db.add(shift)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="Shift",
        entity_id=shift.id,
        after=audit.snapshot(shift, SHIFT_AUDIT_FIELDS),
        ip_address=_client_ip(request),
    )
    db.commit()
    db.refresh(shift)
    return shift


@router.get("/shifts", response_model=Page[ShiftRead])
def list_shifts(
    db: DbSession,
    _viewer: CurrentUser,
    active_only: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[ShiftRead]:
    """List shift patterns.

    Args:
        db: The request database session.
        _viewer: The authenticated user (any role may view the shift catalogue).
        active_only: Restrict to active shifts only.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of shifts.
    """
    query = select(Shift)
    if active_only:
        query = query.where(Shift.is_active.is_(True))
    rows = list(db.scalars(query.order_by(Shift.name)))
    total = len(rows)
    page_rows = rows[(page - 1) * size : (page - 1) * size + size]
    return Page[ShiftRead](
        items=[ShiftRead.model_validate(row) for row in page_rows],
        total=total,
        page=page,
        size=size,
    )


@router.get("/shifts/{shift_id}", response_model=ShiftRead)
def get_shift(shift_id: int, db: DbSession, _viewer: CurrentUser) -> Shift:
    """Return one shift.

    Args:
        shift_id: The shift to fetch.
        db: The request database session.
        _viewer: The authenticated user.

    Returns:
        The shift.
    """
    return _get_shift_or_404(db, shift_id)


@router.patch("/shifts/{shift_id}", response_model=ShiftRead)
def update_shift(
    shift_id: int,
    payload: ShiftUpdate,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> Shift:
    """Update a shift pattern.

    Args:
        shift_id: The shift to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated shift.
    """
    shift = _get_shift_or_404(db, shift_id)
    before = audit.snapshot(shift, SHIFT_AUDIT_FIELDS)
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(shift, field, value)
    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="Shift",
        entity_id=shift.id,
        before=before,
        after=audit.snapshot(shift, SHIFT_AUDIT_FIELDS),
        ip_address=_client_ip(request),
    )
    db.commit()
    db.refresh(shift)
    return shift


# ---------------------------------------------------------------------------
# Roster
# ---------------------------------------------------------------------------


@router.post(
    "/roster", response_model=RosterAssignmentRead, status_code=status.HTTP_201_CREATED
)
def create_roster_assignment(
    payload: RosterAssignmentCreate,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> RosterAssignmentRead:
    """Roster an employee onto a shift for a date.

    Args:
        payload: The employee, shift and date to roster.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The created assignment.

    Raises:
        HTTPException: 422 when the employee or shift does not exist; 409 when the employee
            is already rostered on that date.
    """
    employee = db.get(Employee, payload.employee_id)
    if employee is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Employee {payload.employee_id} does not exist",
        )
    shift = db.get(Shift, payload.shift_id)
    if shift is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Shift {payload.shift_id} does not exist",
        )
    existing = db.scalar(
        select(RosterAssignment).where(
            RosterAssignment.employee_id == payload.employee_id,
            RosterAssignment.roster_date == payload.roster_date,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Employee {payload.employee_id} is already rostered on "
                f"{payload.roster_date.isoformat()} (assignment #{existing.id})"
            ),
        )

    assignment = RosterAssignment(**payload.model_dump())
    db.add(assignment)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="RosterAssignment",
        entity_id=assignment.id,
        after=audit.snapshot(assignment, ["employee_id", "shift_id", "roster_date"]),
        ip_address=_client_ip(request),
    )
    db.commit()
    db.refresh(assignment)
    return _serialise_roster_assignment(db, assignment)


def _week_bounds(week: date | None) -> tuple[date, date]:
    """Return the Monday–Sunday bounds of the week containing an anchor date.

    Args:
        week: Any date within the target week. Defaults to today when None.

    Returns:
        A ``(week_start, week_end)`` pair, Monday first.
    """
    anchor = week or date.today()
    week_start = anchor - timedelta(days=anchor.weekday())
    return week_start, week_start + timedelta(days=6)


def _roster_week_row(
    employee: Employee, day_map: dict[date, RosterAssignment], week_start: date
) -> RosterWeekRow:
    """Build one employee's seven-day roster row.

    Args:
        employee: The employee the row belongs to.
        day_map: That employee's assignments for the week, keyed by roster date.
        week_start: The Monday the row starts on.

    Returns:
        The employee's row, always seven cells wide; unrostered days carry nulls.
    """
    days: list[RosterDayCell] = []
    for offset in range(7):
        day = week_start + timedelta(days=offset)
        assignment = day_map.get(day)
        shift = assignment.shift if assignment else None
        days.append(
            RosterDayCell(
                date=day,
                assignment_id=assignment.id if assignment else None,
                shift_id=assignment.shift_id if assignment else None,
                shift_code=shift.code if shift else None,
                scheduled_hours=_shift_duration_hours(shift) if shift else None,
                notes=assignment.notes if assignment else None,
            )
        )
    return RosterWeekRow(
        employee_id=employee.id,
        staff_no=employee.staff_no,
        employee_name=employee.full_name,
        days=days,
    )


# Registered ahead of the manager grid so path matching can never shadow the literal
# ``/roster/me`` segment.
@router.get("/roster/me", response_model=RosterWeekRead)
def get_my_roster(
    db: DbSession,
    viewer: CurrentUser,
    week: Annotated[
        date | None,
        Query(description="Any date within the target week; defaults to today"),
    ] = None,
) -> RosterWeekRead:
    """Return the caller's own row of the weekly roster.

    Any authenticated user may call this. Unlike ``GET /attendance/roster`` — the
    manager grid — it never discloses another employee's schedule.

    Args:
        db: The request database session.
        viewer: The authenticated user.
        week: Any date within the target week. Defaults to the current week.

    Returns:
        The weekly roster containing exactly one row: the caller's.

    Raises:
        HTTPException: 403 when the account is not linked to an employee record.
    """
    if viewer.employee_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is not linked to an employee record",
        )
    employee = db.get(Employee, viewer.employee_id)
    if employee is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is not linked to an employee record",
        )

    week_start, week_end = _week_bounds(week)
    assignments = db.scalars(
        select(RosterAssignment).where(
            RosterAssignment.employee_id == employee.id,
            RosterAssignment.roster_date >= week_start,
            RosterAssignment.roster_date <= week_end,
        )
    )
    day_map = {assignment.roster_date: assignment for assignment in assignments}
    return RosterWeekRead(
        week_start=week_start,
        week_end=week_end,
        rows=[_roster_week_row(employee, day_map, week_start)],
    )


@router.get(
    "/roster", response_model=RosterWeekRead, dependencies=[Depends(manager_or_hr)]
)
def get_roster(
    db: DbSession,
    week: Annotated[
        date | None,
        Query(description="Any date within the target week; defaults to today"),
    ] = None,
    department_id: int | None = None,
) -> RosterWeekRead:
    """Return the weekly roster grid.

    Args:
        db: The request database session.
        week: Any date within the target week. Defaults to the current week.
        department_id: Restrict the grid to one department.

    Returns:
        The weekly roster grid, one row per active employee.
    """
    week_start, week_end = _week_bounds(week)

    employees_query = select(Employee).where(
        Employee.status != EmployeeStatus.INACTIVE.value
    )
    if department_id is not None:
        employees_query = employees_query.where(Employee.department_id == department_id)
    employees = list(db.scalars(employees_query.order_by(Employee.staff_no)))

    assignments = list(
        db.scalars(
            select(RosterAssignment).where(
                RosterAssignment.roster_date >= week_start,
                RosterAssignment.roster_date <= week_end,
            )
        )
    )
    by_employee: dict[int, dict[date, RosterAssignment]] = {}
    for assignment in assignments:
        by_employee.setdefault(assignment.employee_id, {})[
            assignment.roster_date
        ] = assignment

    rows = [
        _roster_week_row(employee, by_employee.get(employee.id, {}), week_start)
        for employee in employees
    ]

    return RosterWeekRead(week_start=week_start, week_end=week_end, rows=rows)


# ---------------------------------------------------------------------------
# Clock-in / clock-out / records
# ---------------------------------------------------------------------------


@router.post(
    "/clock-in",
    response_model=AttendanceRecordRead,
    status_code=status.HTTP_201_CREATED,
)
def clock_in(
    payload: ClockInRequest, db: DbSession, actor: AnyUser, request: Request
) -> AttendanceRecordRead:
    """Clock the caller in for today.

    Args:
        payload: The clock-in payload, optionally carrying an explicit timestamp.
        db: The request database session.
        actor: The authenticated user.
        request: The incoming request, for audit context.

    Returns:
        The day's attendance record.

    Raises:
        HTTPException: 409 when the employee has already clocked in today.
    """
    employee = _get_own_employee(db, actor)
    when = payload.timestamp or datetime.now(timezone.utc)
    work_date = when.date()

    record = db.scalar(
        select(AttendanceRecord).where(
            AttendanceRecord.employee_id == employee.id,
            AttendanceRecord.work_date == work_date,
        )
    )
    if record is not None and record.clock_in is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Employee {employee.staff_no} has already clocked in on {work_date.isoformat()}",
        )

    late_minutes = 0
    assignment = db.scalar(
        select(RosterAssignment).where(
            RosterAssignment.employee_id == employee.id,
            RosterAssignment.roster_date == work_date,
        )
    )
    if assignment is not None:
        scheduled_minutes = assignment.shift.start_time.hour * _MINUTES_PER_HOUR + (
            assignment.shift.start_time.minute
        )
        actual_minutes = when.hour * _MINUTES_PER_HOUR + when.minute
        late_minutes = max(actual_minutes - scheduled_minutes, 0)

    if record is None:
        record = AttendanceRecord(
            employee_id=employee.id,
            work_date=work_date,
            clock_in=when,
            late_minutes=late_minutes,
        )
        db.add(record)
    else:
        record.clock_in = when
        record.late_minutes = late_minutes
        record.is_absent = False
    db.flush()

    audit.record(
        db,
        actor=actor,
        action="CLOCK_IN",
        entity="AttendanceRecord",
        entity_id=record.id,
        after={"work_date": work_date.isoformat(), "clock_in": when.isoformat()},
        ip_address=_client_ip(request),
    )
    db.commit()
    db.refresh(record)
    return _serialise_attendance(db, record)


@router.post("/clock-out", response_model=AttendanceRecordRead)
def clock_out(
    payload: ClockOutRequest, db: DbSession, actor: AnyUser, request: Request
) -> AttendanceRecordRead:
    """Clock the caller out for today.

    Args:
        payload: The clock-out payload, optionally carrying an explicit timestamp.
        db: The request database session.
        actor: The authenticated user.
        request: The incoming request, for audit context.

    Returns:
        The day's attendance record, with worked hours computed.

    Raises:
        HTTPException: 409 when there is no prior clock-in today, or the employee has
            already clocked out; 422 when the clock-out instant precedes the clock-in.
    """
    employee = _get_own_employee(db, actor)
    when = payload.timestamp or datetime.now(timezone.utc)
    work_date = when.date()

    record = db.scalar(
        select(AttendanceRecord).where(
            AttendanceRecord.employee_id == employee.id,
            AttendanceRecord.work_date == work_date,
        )
    )
    if record is None or record.clock_in is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Employee {employee.staff_no} has not clocked in on {work_date.isoformat()}",
        )
    if record.clock_out is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Employee {employee.staff_no} has already clocked out on {work_date.isoformat()}",
        )
    if when < _ensure_aware(record.clock_in):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Clock-out time {when.isoformat()} is before the clock-in time "
                f"{_ensure_aware(record.clock_in).isoformat()}"
            ),
        )

    record.clock_out = when
    record.worked_hours = _compute_worked_hours(_ensure_aware(record.clock_in), when)
    db.flush()

    audit.record(
        db,
        actor=actor,
        action="CLOCK_OUT",
        entity="AttendanceRecord",
        entity_id=record.id,
        after={"work_date": work_date.isoformat(), "clock_out": when.isoformat()},
        ip_address=_client_ip(request),
    )
    db.commit()
    db.refresh(record)
    return _serialise_attendance(db, record)


@router.get("/records", response_model=Page[AttendanceRecordRead])
def list_attendance_records(
    db: DbSession,
    viewer: CurrentUser,
    employee_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[AttendanceRecordRead]:
    """List attendance records, defaulting to the caller's own.

    Args:
        db: The request database session.
        viewer: The authenticated user.
        employee_id: View another employee's records — requires visibility of that
            employee (HR/ADMIN see everyone, a MANAGER sees their direct reports).
        date_from: Restrict to records on or after this date.
        date_to: Restrict to records on or before this date.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of attendance records, most recent first.

    Raises:
        HTTPException: 403 when the caller has no linked employee and no explicit
            employee_id, or requests another employee they may not view; 404 when the
            requested employee does not exist.
    """
    target_id = employee_id if employee_id is not None else viewer.employee_id
    if target_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is not linked to an employee record",
        )
    if employee_id is not None and employee_id != viewer.employee_id:
        target = db.get(Employee, employee_id)
        if target is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Employee {employee_id} not found",
            )
        if not can_view_employee(viewer, target):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You may only view your own attendance records",
            )

    query = select(AttendanceRecord).where(AttendanceRecord.employee_id == target_id)
    if date_from is not None:
        query = query.where(AttendanceRecord.work_date >= date_from)
    if date_to is not None:
        query = query.where(AttendanceRecord.work_date <= date_to)

    rows = list(db.scalars(query.order_by(AttendanceRecord.work_date.desc())))
    total = len(rows)
    page_rows = rows[(page - 1) * size : (page - 1) * size + size]
    return Page[AttendanceRecordRead](
        items=[_serialise_attendance(db, row) for row in page_rows],
        total=total,
        page=page,
        size=size,
    )


# ---------------------------------------------------------------------------
# Overtime
# ---------------------------------------------------------------------------


@router.post(
    "/overtime", response_model=OvertimeRequestRead, status_code=status.HTTP_201_CREATED
)
def create_overtime_request(
    payload: OvertimeRequestCreate, db: DbSession, actor: AnyUser, request: Request
) -> OvertimeRequestRead:
    """Submit an overtime claim.

    Args:
        payload: The claim details.
        db: The request database session.
        actor: The authenticated user.
        request: The incoming request, for audit context.

    Returns:
        The created, PENDING overtime request.

    Raises:
        HTTPException: 403 when submitting on behalf of someone else without a manager/HR
            role; 422 when the target employee does not exist or has no salary configured.
    """
    if payload.employee_id is not None and payload.employee_id != actor.employee_id:
        if actor.role not in _DELEGATE_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only a manager or HR user may submit overtime on behalf of another employee",
            )
        employee = db.get(Employee, payload.employee_id)
        if employee is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Employee {payload.employee_id} does not exist",
            )
    else:
        employee = _get_own_employee(db, actor)

    if employee.basic_salary is None or employee.basic_salary <= ZERO:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Employee {employee.staff_no} has no salary configured",
        )

    if payload.overtime_class is not None:
        overtime_class = payload.overtime_class.value
    else:
        has_shift = (
            db.scalar(
                select(RosterAssignment).where(
                    RosterAssignment.employee_id == employee.id,
                    RosterAssignment.roster_date == payload.work_date,
                )
            )
            is not None
        )
        overtime_class = (
            OvertimeClass.NORMAL.value if has_shift else OvertimeClass.REST_DAY.value
        )

    result = compute_overtime(payload.hours, overtime_class, employee.basic_salary)

    ot = OvertimeRequest(
        employee_id=employee.id,
        work_date=payload.work_date,
        hours=payload.hours,
        overtime_class=overtime_class,
        rate_multiplier=result.multiplier,
        hourly_rate=result.hourly_rate,
        amount=result.amount,
        status=OvertimeStatus.PENDING.value,
        reason=payload.reason,
    )
    db.add(ot)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="OvertimeRequest",
        entity_id=ot.id,
        after=audit.snapshot(
            ot,
            ["employee_id", "work_date", "hours", "overtime_class", "amount", "status"],
        ),
        ip_address=_client_ip(request),
    )
    db.commit()
    db.refresh(ot)
    return _serialise_overtime(db, ot)


@router.get("/overtime/pending", response_model=Page[OvertimeRequestRead])
def list_pending_overtime(
    db: DbSession,
    _actor: ManagerOrHrUser,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[OvertimeRequestRead]:
    """List overtime requests awaiting approval.

    Args:
        db: The request database session.
        _actor: The authenticated manager or HR user.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of PENDING overtime requests, oldest first.
    """
    query = select(OvertimeRequest).where(
        OvertimeRequest.status == OvertimeStatus.PENDING.value
    )
    rows = list(db.scalars(query.order_by(OvertimeRequest.work_date)))
    total = len(rows)
    page_rows = rows[(page - 1) * size : (page - 1) * size + size]
    return Page[OvertimeRequestRead](
        items=[_serialise_overtime(db, row) for row in page_rows],
        total=total,
        page=page,
        size=size,
    )


@router.get("/overtime", response_model=Page[OvertimeRequestRead])
def list_overtime_requests(
    db: DbSession,
    viewer: CurrentUser,
    employee_id: int | None = None,
    overtime_status: Annotated[str | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[OvertimeRequestRead]:
    """List overtime requests, defaulting to the caller's own.

    Mirrors :func:`list_attendance_records`: a manager or HR viewer keeps the wider
    organisation-level view (optionally narrowed with ``employee_id``), while every
    other role is scoped to their own claims regardless of the query string.

    Args:
        db: The request database session.
        viewer: The authenticated user.
        employee_id: Restrict to one employee — requires visibility of that employee
            (HR/ADMIN see everyone, a MANAGER sees their direct reports).
        overtime_status: Restrict to one status.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of overtime requests, most recent first.

    Raises:
        HTTPException: 403 when an unprivileged caller has no linked employee record, or
            requests another employee they may not view; 404 when the requested employee
            does not exist.
    """
    is_delegate = viewer.role in _DELEGATE_ROLES
    if employee_id is not None and employee_id != viewer.employee_id:
        target = db.get(Employee, employee_id)
        if target is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Employee {employee_id} not found",
            )
        if not can_view_employee(viewer, target):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You may only view your own overtime requests",
            )
    elif employee_id is None and not is_delegate:
        # An unprivileged caller never sees the organisation-wide set.
        employee_id = viewer.employee_id
        if employee_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account is not linked to an employee record",
            )

    query = select(OvertimeRequest)
    if employee_id is not None:
        query = query.where(OvertimeRequest.employee_id == employee_id)
    if overtime_status:
        query = query.where(OvertimeRequest.status == overtime_status)
    rows = list(db.scalars(query.order_by(OvertimeRequest.created_at.desc())))
    total = len(rows)
    page_rows = rows[(page - 1) * size : (page - 1) * size + size]
    return Page[OvertimeRequestRead](
        items=[_serialise_overtime(db, row) for row in page_rows],
        total=total,
        page=page,
        size=size,
    )


@router.post("/overtime/{overtime_id}/approve", response_model=OvertimeRequestRead)
def approve_overtime(
    overtime_id: int, db: DbSession, actor: ManagerOrHrUser, request: Request
) -> OvertimeRequestRead:
    """Approve a pending overtime request.

    Args:
        overtime_id: The request to approve.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The approved request.

    Raises:
        HTTPException: 409 when the request has already been consumed by a payroll run, is
            already approved, or was rejected.
    """
    ot = _get_overtime_or_404(db, overtime_id)
    if ot.payroll_run_id is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Overtime request {overtime_id} has already been paid in payroll run "
                f"{ot.payroll_run_id}"
            ),
        )
    if ot.status == OvertimeStatus.APPROVED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Overtime request {overtime_id} is already approved",
        )
    if ot.status == OvertimeStatus.REJECTED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Overtime request {overtime_id} was rejected and cannot be approved",
        )

    before = {"status": ot.status}
    ot.status = OvertimeStatus.APPROVED.value
    ot.approver_id = actor.employee_id
    audit.record(
        db,
        actor=actor,
        action="APPROVE",
        entity="OvertimeRequest",
        entity_id=ot.id,
        before=before,
        after={"status": ot.status},
        ip_address=_client_ip(request),
    )
    db.commit()
    db.refresh(ot)
    return _serialise_overtime(db, ot)


@router.post("/overtime/{overtime_id}/reject", response_model=OvertimeRequestRead)
def reject_overtime(
    overtime_id: int,
    payload: OvertimeRejectRequest,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> OvertimeRequestRead:
    """Reject a pending overtime request.

    Args:
        overtime_id: The request to reject.
        payload: An optional rejection reason.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The rejected request.

    Raises:
        HTTPException: 409 when the request has already been consumed by a payroll run, or
            is not PENDING.
    """
    ot = _get_overtime_or_404(db, overtime_id)
    if ot.payroll_run_id is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Overtime request {overtime_id} has already been paid in payroll run "
                f"{ot.payroll_run_id} and cannot be rejected"
            ),
        )
    if ot.status != OvertimeStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Overtime request {overtime_id} is {ot.status} and cannot be rejected",
        )

    before = {"status": ot.status}
    ot.status = OvertimeStatus.REJECTED.value
    ot.approver_id = actor.employee_id
    if payload.reason:
        ot.reason = payload.reason
    audit.record(
        db,
        actor=actor,
        action="REJECT",
        entity="OvertimeRequest",
        entity_id=ot.id,
        before=before,
        after={"status": ot.status, "reason": ot.reason},
        ip_address=_client_ip(request),
    )
    db.commit()
    db.refresh(ot)
    return _serialise_overtime(db, ot)
