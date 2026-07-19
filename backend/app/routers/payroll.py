"""Payroll routes: groups, runs, payslips and statutory file generation.

Every mutating endpoint declares an explicit ``PayrollUser`` (PAYROLL_OFFICER, HR_MANAGER,
ADMIN) guard per docs/CONTRACT.md §3. ``/payslips/me`` is the one caller-scoped exception —
any authenticated user may read their own payslips, and ``/payslips/{id}`` extends that same
self-or-privileged rule to a single payslip.
"""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select

from app.deps import (
    CurrentUser,
    DbSession,
    PayrollUser,
    can_view_sensitive,
    payroll_only,
)
from app.models.employee import Employee
from app.models.payroll import (
    FilingType,
    PayrollGroup,
    PayrollRun,
    PayrollRunStatus,
    Payslip,
    StatutoryFiling,
)
from app.schemas.common import Page
from app.schemas.payroll import (
    PayrollGroupCreate,
    PayrollGroupRead,
    PayrollGroupUpdate,
    PayrollRunCreate,
    PayrollRunRead,
    PayrollSummary,
    PayslipLineRead,
    PayslipRead,
    StatutoryFilingRead,
)
from app.services import audit, giro, iras
from app.services.money import ZERO
from app.services.payroll_engine import (
    EmptyPayrollGroupError,
    ImmutablePayrollRunError,
    PayrollGroupNotFoundError,
    run_payroll,
)

router = APIRouter(prefix="/payroll", tags=["payroll"])

#: Attributes captured in audit snapshots for a payroll group.
GROUP_AUDIT_FIELDS = ["name", "code", "description", "pay_day_of_month", "is_active"]

#: The recognised ``kind`` values for POST /runs/{id}/files/{kind}.
_FILE_KINDS = {"giro", "ir8a", "ir21"}


def _client_ip(request: Request) -> str | None:
    """Return the caller's IP address for audit context.

    Args:
        request: The incoming request.

    Returns:
        The client host, or None when unavailable (e.g. in a test client).
    """
    return request.client.host if request.client else None


def _get_group_or_404(db: DbSession, group_id: int) -> PayrollGroup:
    """Fetch a payroll group or raise a 404 naming the id.

    Args:
        db: The request database session.
        group_id: The payroll group to fetch.

    Returns:
        The payroll group.

    Raises:
        HTTPException: 404 when no such group exists.
    """
    group = db.get(PayrollGroup, group_id)
    if group is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Payroll group {group_id} not found",
        )
    return group


def _get_run_or_404(db: DbSession, run_id: int) -> PayrollRun:
    """Fetch a payroll run or raise a 404 naming the id.

    Args:
        db: The request database session.
        run_id: The payroll run to fetch.

    Returns:
        The payroll run.

    Raises:
        HTTPException: 404 when no such run exists.
    """
    run = db.get(PayrollRun, run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Payroll run {run_id} not found",
        )
    return run


def _serialise_group(db: DbSession, group: PayrollGroup) -> PayrollGroupRead:
    """Serialise a payroll group, including its live member count.

    Args:
        db: The request database session.
        group: The payroll group to serialise.

    Returns:
        The serialised group.
    """
    member_count = (
        db.scalar(
            select(func.count(Employee.id)).where(Employee.payroll_group_id == group.id)
        )
        or 0
    )
    return PayrollGroupRead(
        id=group.id,
        name=group.name,
        code=group.code,
        description=group.description,
        pay_day_of_month=group.pay_day_of_month,
        is_active=group.is_active,
        member_count=member_count,
    )


def _serialise_run(run: PayrollRun) -> PayrollRunRead:
    """Serialise a payroll run.

    Args:
        run: The payroll run to serialise.

    Returns:
        The serialised run.
    """
    return PayrollRunRead(
        id=run.id,
        payroll_group_id=run.payroll_group_id,
        payroll_group_name=run.group.name if run.group else None,
        period_year=run.period_year,
        period_month=run.period_month,
        period_label=run.period_label,
        period_start=run.period_start,
        period_end=run.period_end,
        status=run.status,
        total_gross=run.total_gross,
        total_deductions=run.total_deductions,
        total_net=run.total_net,
        total_cpf_employee=run.total_cpf_employee,
        total_cpf_employer=run.total_cpf_employer,
        employee_count=run.employee_count,
        has_negative_net=run.has_negative_net,
        calculation_errors=run.calculation_errors,
        created_at=run.created_at,
        calculated_at=run.calculated_at,
        approved_at=run.approved_at,
    )


def _serialise_payslip(db: DbSession, payslip: Payslip) -> PayslipRead:
    """Serialise a payslip, enriching it with the employee's name and staff number.

    Args:
        db: The request database session.
        payslip: The payslip to serialise.

    Returns:
        The serialised payslip.
    """
    employee = db.get(Employee, payslip.employee_id)
    return PayslipRead(
        id=payslip.id,
        payroll_run_id=payslip.payroll_run_id,
        employee_id=payslip.employee_id,
        employee_name=employee.full_name if employee else None,
        staff_no=employee.staff_no if employee else None,
        basic_salary=payslip.basic_salary,
        allowances=payslip.allowances,
        overtime_pay=payslip.overtime_pay,
        gross=payslip.gross,
        cpf_employee=payslip.cpf_employee,
        cpf_employer=payslip.cpf_employer,
        other_deductions=payslip.other_deductions,
        total_deductions=payslip.total_deductions,
        net_pay=payslip.net_pay,
        ordinary_wages=payslip.ordinary_wages,
        additional_wages=payslip.additional_wages,
        prorated=payslip.prorated,
        remarks=payslip.remarks,
        lines=[PayslipLineRead.model_validate(line) for line in payslip.lines],
    )


def _resolve_ir21_employee(
    db: DbSession, run: PayrollRun, employee_id: int | None
) -> Employee:
    """Resolve which employee an IR21 export should target.

    Args:
        db: The request database session.
        run: The payroll run whose payslips are candidates.
        employee_id: An explicitly requested employee, or None to auto-detect.

    Returns:
        The resolved employee.

    Raises:
        HTTPException: 404 when an explicit employee does not exist; 422 when the explicit
            employee has no payslip in the run, or when auto-detection finds zero or more
            than one cessating employee and needs disambiguation.
    """
    if employee_id is not None:
        payslip = db.scalar(
            select(Payslip).where(
                Payslip.payroll_run_id == run.id, Payslip.employee_id == employee_id
            )
        )
        if payslip is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Employee {employee_id} has no payslip in payroll run {run.id}",
            )
        employee = db.get(Employee, employee_id)
        if employee is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Employee {employee_id} not found",
            )
        return employee

    employees = [
        db.get(Employee, payslip.employee_id)
        for payslip in db.scalars(
            select(Payslip).where(Payslip.payroll_run_id == run.id)
        )
    ]
    cessating = [
        employee
        for employee in employees
        if employee is not None
        and employee.exit_date is not None
        and run.period_start <= employee.exit_date <= run.period_end
    ]
    if len(cessating) == 1:
        return cessating[0]
    if not cessating:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Payroll run {run.id} has no cessating employee for IR21; pass "
                "employee_id explicitly"
            ),
        )
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=(
            f"Payroll run {run.id} has {len(cessating)} cessating employees; pass "
            "employee_id to select one"
        ),
    )


# ---------------------------------------------------------------------------
# Payroll groups
# ---------------------------------------------------------------------------


@router.post(
    "/groups", response_model=PayrollGroupRead, status_code=status.HTTP_201_CREATED
)
def create_group(
    payload: PayrollGroupCreate, db: DbSession, actor: PayrollUser, request: Request
) -> PayrollGroupRead:
    """Create a payroll group.

    Args:
        payload: The new group's details.
        db: The request database session.
        actor: The authenticated payroll-capable user.
        request: The incoming request, for audit context.

    Returns:
        The created group.

    Raises:
        HTTPException: 409 on a duplicate name or code.
    """
    if db.scalar(select(PayrollGroup).where(PayrollGroup.name == payload.name)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Payroll group name {payload.name!r} is already in use",
        )
    if db.scalar(select(PayrollGroup).where(PayrollGroup.code == payload.code)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Payroll group code {payload.code!r} is already in use",
        )
    group = PayrollGroup(**payload.model_dump())
    db.add(group)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="PayrollGroup",
        entity_id=group.id,
        after=audit.snapshot(group, GROUP_AUDIT_FIELDS),
        ip_address=_client_ip(request),
    )
    db.commit()
    db.refresh(group)
    return _serialise_group(db, group)


@router.get(
    "/groups",
    response_model=Page[PayrollGroupRead],
    dependencies=[Depends(payroll_only)],
)
def list_groups(
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[PayrollGroupRead]:
    """List payroll groups.

    Args:
        db: The request database session.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of payroll groups.
    """
    query = select(PayrollGroup)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(PayrollGroup.name).offset((page - 1) * size).limit(size)
    ).all()
    return Page[PayrollGroupRead](
        items=[_serialise_group(db, row) for row in rows],
        total=total,
        page=page,
        size=size,
    )


@router.patch("/groups/{group_id}", response_model=PayrollGroupRead)
def update_group(
    group_id: int,
    payload: PayrollGroupUpdate,
    db: DbSession,
    actor: PayrollUser,
    request: Request,
) -> PayrollGroupRead:
    """Update a payroll group.

    Args:
        group_id: The group to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated payroll-capable user.
        request: The incoming request, for audit context.

    Returns:
        The updated group.
    """
    group = _get_group_or_404(db, group_id)
    before = audit.snapshot(group, GROUP_AUDIT_FIELDS)
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(group, field, value)
    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="PayrollGroup",
        entity_id=group.id,
        before=before,
        after=audit.snapshot(group, GROUP_AUDIT_FIELDS),
        ip_address=_client_ip(request),
    )
    db.commit()
    db.refresh(group)
    return _serialise_group(db, group)


# ---------------------------------------------------------------------------
# Payroll runs
# ---------------------------------------------------------------------------


@router.post(
    "/runs", response_model=PayrollRunRead, status_code=status.HTTP_201_CREATED
)
def create_run(
    payload: PayrollRunCreate, db: DbSession, actor: PayrollUser, request: Request
) -> PayrollRunRead:
    """Create and immediately calculate a payroll run for a group's period.

    Args:
        payload: The target group and period.
        db: The request database session.
        actor: The authenticated payroll-capable user.
        request: The incoming request, for audit context.

    Returns:
        The calculated run.

    Raises:
        HTTPException: 404 when the group does not exist; 409 when a run already exists for
            this group and period; 422 when the group has no employee eligible for the
            period.
    """
    group = _get_group_or_404(db, payload.payroll_group_id)
    existing = db.scalar(
        select(PayrollRun).where(
            PayrollRun.payroll_group_id == payload.payroll_group_id,
            PayrollRun.period_year == payload.year,
            PayrollRun.period_month == payload.month,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"A payroll run already exists for group {group.name} "
                f"{payload.year:04d}-{payload.month:02d} (run #{existing.id}, "
                f"status {existing.status})"
            ),
        )

    try:
        run = run_payroll(db, payload.payroll_group_id, payload.year, payload.month)
    except PayrollGroupNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except EmptyPayrollGroupError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except ImmutablePayrollRunError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc

    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="PayrollRun",
        entity_id=run.id,
        after={
            "payroll_group_id": run.payroll_group_id,
            "period": run.period_label,
            "status": run.status,
            "employee_count": run.employee_count,
        },
        ip_address=_client_ip(request),
    )
    db.commit()
    db.refresh(run)
    return _serialise_run(run)


@router.post("/runs/{run_id}/calculate", response_model=PayrollRunRead)
def calculate_run(
    run_id: int, db: DbSession, actor: PayrollUser, request: Request
) -> PayrollRunRead:
    """Recalculate a DRAFT or CALCULATED run, replacing its payslips.

    Args:
        run_id: The run to recalculate.
        db: The request database session.
        actor: The authenticated payroll-capable user.
        request: The incoming request, for audit context.

    Returns:
        The recalculated run.

    Raises:
        HTTPException: 409 when the run is APPROVED or PAID; 422 when the group no longer
            has an employee eligible for the period.
    """
    run = _get_run_or_404(db, run_id)
    if run.status in {PayrollRunStatus.APPROVED.value, PayrollRunStatus.PAID.value}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Payroll run {run_id} is {run.status} and cannot be recalculated",
        )

    before_status = run.status
    try:
        run = run_payroll(db, run.payroll_group_id, run.period_year, run.period_month)
    except EmptyPayrollGroupError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except ImmutablePayrollRunError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    except PayrollGroupNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc

    audit.record(
        db,
        actor=actor,
        action="CALCULATE",
        entity="PayrollRun",
        entity_id=run.id,
        before={"status": before_status},
        after={
            "status": run.status,
            "employee_count": run.employee_count,
            "has_negative_net": run.has_negative_net,
        },
        ip_address=_client_ip(request),
    )
    db.commit()
    db.refresh(run)
    return _serialise_run(run)


@router.post("/runs/{run_id}/approve", response_model=PayrollRunRead)
def approve_run(
    run_id: int, db: DbSession, actor: PayrollUser, request: Request
) -> PayrollRunRead:
    """Approve a calculated payroll run.

    Args:
        run_id: The run to approve.
        db: The request database session.
        actor: The authenticated payroll-capable user.
        request: The incoming request, for audit context.

    Returns:
        The approved run.

    Raises:
        HTTPException: 409 when the run is already APPROVED or PAID, or has not yet been
            calculated.
    """
    run = _get_run_or_404(db, run_id)
    if run.status == PayrollRunStatus.APPROVED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Payroll run {run_id} is already approved",
        )
    if run.status == PayrollRunStatus.PAID.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Payroll run {run_id} has already been paid",
        )
    if run.status != PayrollRunStatus.CALCULATED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Payroll run {run_id} must be calculated before it can be approved "
                f"(current status {run.status})"
            ),
        )

    before = {"status": run.status}
    run.status = PayrollRunStatus.APPROVED.value
    run.approved_at = datetime.now(timezone.utc)
    run.approved_by_id = actor.employee_id
    audit.record(
        db,
        actor=actor,
        action="APPROVE",
        entity="PayrollRun",
        entity_id=run.id,
        before=before,
        after={"status": run.status},
        ip_address=_client_ip(request),
    )
    db.commit()
    db.refresh(run)
    return _serialise_run(run)


@router.get(
    "/runs", response_model=Page[PayrollRunRead], dependencies=[Depends(payroll_only)]
)
def list_runs(
    db: DbSession,
    payroll_group_id: int | None = None,
    year: int | None = None,
    run_status: Annotated[str | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[PayrollRunRead]:
    """List payroll runs with optional filters.

    Args:
        db: The request database session.
        payroll_group_id: Restrict to one payroll group.
        year: Restrict to one contribution year.
        run_status: Restrict to one run status.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of payroll runs, most recent period first.
    """
    query = select(PayrollRun)
    if payroll_group_id is not None:
        query = query.where(PayrollRun.payroll_group_id == payroll_group_id)
    if year is not None:
        query = query.where(PayrollRun.period_year == year)
    if run_status:
        query = query.where(PayrollRun.status == run_status)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(PayrollRun.period_year.desc(), PayrollRun.period_month.desc())
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    return Page[PayrollRunRead](
        items=[_serialise_run(row) for row in rows], total=total, page=page, size=size
    )


@router.get(
    "/summary", response_model=PayrollSummary, dependencies=[Depends(payroll_only)]
)
def get_summary(db: DbSession, year: int | None = None) -> PayrollSummary:
    """Return a dashboard cost summary across payroll runs.

    Args:
        db: The request database session.
        year: Restrict the summary to one contribution year.

    Returns:
        The summary statistics.
    """
    query = select(PayrollRun)
    if year is not None:
        query = query.where(PayrollRun.period_year == year)
    runs = list(db.scalars(query))

    total_gross = sum((run.total_gross for run in runs), ZERO)
    total_net = sum((run.total_net for run in runs), ZERO)
    total_cpf_employee = sum((run.total_cpf_employee for run in runs), ZERO)
    total_cpf_employer = sum((run.total_cpf_employer for run in runs), ZERO)
    runs_with_negative_net = sum(1 for run in runs if run.has_negative_net)
    latest = max(
        runs, key=lambda run: (run.period_year, run.period_month), default=None
    )

    return PayrollSummary(
        total_runs=len(runs),
        total_gross_ytd=total_gross,
        total_net_ytd=total_net,
        total_cpf_employee_ytd=total_cpf_employee,
        total_cpf_employer_ytd=total_cpf_employer,
        runs_with_negative_net=runs_with_negative_net,
        latest_run_status=latest.status if latest else None,
    )


@router.get(
    "/runs/{run_id}",
    response_model=PayrollRunRead,
    dependencies=[Depends(payroll_only)],
)
def get_run(run_id: int, db: DbSession) -> PayrollRunRead:
    """Return one payroll run.

    Args:
        run_id: The run to fetch.
        db: The request database session.

    Returns:
        The run.
    """
    return _serialise_run(_get_run_or_404(db, run_id))


@router.get(
    "/runs/{run_id}/payslips",
    response_model=Page[PayslipRead],
    dependencies=[Depends(payroll_only)],
)
def list_run_payslips(
    run_id: int,
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[PayslipRead]:
    """List every payslip in a payroll run.

    Args:
        run_id: The run whose payslips are listed.
        db: The request database session.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of payslips.
    """
    _get_run_or_404(db, run_id)
    query = select(Payslip).where(Payslip.payroll_run_id == run_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Payslip.employee_id).offset((page - 1) * size).limit(size)
    ).all()
    return Page[PayslipRead](
        items=[_serialise_payslip(db, row) for row in rows],
        total=total,
        page=page,
        size=size,
    )


@router.get("/runs/{run_id}/files", response_model=list[StatutoryFilingRead])
def list_run_files(
    run_id: int, db: DbSession, _actor: PayrollUser
) -> list[StatutoryFiling]:
    """Return the statutory files already generated for a run.

    Args:
        run_id: The run whose file history is listed.
        db: The request database session.
        _actor: The authenticated payroll-capable user.

    Returns:
        The generated files, most recent first.
    """
    _get_run_or_404(db, run_id)
    return list(
        db.scalars(
            select(StatutoryFiling)
            .where(StatutoryFiling.payroll_run_id == run_id)
            .order_by(StatutoryFiling.generated_at.desc())
        )
    )


@router.post("/runs/{run_id}/files/{kind}")
def generate_file(
    run_id: int,
    kind: str,
    db: DbSession,
    actor: PayrollUser,
    request: Request,
    employee_id: Annotated[
        int | None,
        Query(description="Required for kind=ir21 when a run has multiple cessations"),
    ] = None,
) -> FileResponse:
    """Generate (and download) a GIRO, IR8A or IR21 statutory file for an approved run.

    Args:
        run_id: The run to generate a file for.
        kind: One of ``giro``, ``ir8a`` or ``ir21``.
        db: The request database session.
        actor: The authenticated payroll-capable user.
        request: The incoming request, for audit context.
        employee_id: For ``kind=ir21``, the cessating employee — required unless exactly
            one employee in the run has an exit date within the period.

    Returns:
        The generated file as a download.

    Raises:
        HTTPException: 422 for an unrecognised ``kind`` or a generation failure (e.g. no
            payee eligible for GIRO, no cessating employee for IR21); 409 when the run is
            not yet approved.
    """
    run = _get_run_or_404(db, run_id)
    if kind not in _FILE_KINDS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown statutory file kind {kind!r}; expected one of {sorted(_FILE_KINDS)}",
        )
    if run.status not in {PayrollRunStatus.APPROVED.value, PayrollRunStatus.PAID.value}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Payroll run {run_id} must be approved before generating statutory files "
                f"(current status {run.status})"
            ),
        )

    try:
        if kind == "giro":
            generated = giro.generate_giro_file(db, run)
            filing_type = FilingType.GIRO.value
            hash_total_cents = generated.hash_total_cents
        elif kind == "ir8a":
            generated = iras.generate_ir8a(db, run)
            filing_type = FilingType.IR8A.value
            hash_total_cents = 0
        else:
            employee = _resolve_ir21_employee(db, run, employee_id)
            generated = iras.generate_ir21(db, employee)
            filing_type = FilingType.IR21.value
            hash_total_cents = 0
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    filing = StatutoryFiling(
        payroll_run_id=run.id,
        filing_type=filing_type,
        file_name=generated.file_name,
        file_path=generated.file_path,
        record_count=generated.record_count,
        hash_total_cents=hash_total_cents,
    )
    db.add(filing)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="GENERATE",
        entity="StatutoryFiling",
        entity_id=filing.id,
        after={
            "payroll_run_id": run.id,
            "filing_type": filing_type,
            "file_name": generated.file_name,
            "record_count": generated.record_count,
        },
        ip_address=_client_ip(request),
    )
    db.commit()

    return FileResponse(
        path=generated.file_path,
        filename=generated.file_name,
        media_type="application/octet-stream",
    )


# ---------------------------------------------------------------------------
# Payslips
# ---------------------------------------------------------------------------


@router.get("/payslips/me", response_model=Page[PayslipRead])
def list_my_payslips(
    db: DbSession,
    viewer: CurrentUser,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[PayslipRead]:
    """Return the authenticated user's own payslips.

    Args:
        db: The request database session.
        viewer: The authenticated user.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of the caller's own payslips.

    Raises:
        HTTPException: 403 when the account has no linked employee record.
    """
    if viewer.employee_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is not linked to an employee record",
        )
    query = select(Payslip).where(Payslip.employee_id == viewer.employee_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Payslip.id.desc()).offset((page - 1) * size).limit(size)
    ).all()
    return Page[PayslipRead](
        items=[_serialise_payslip(db, row) for row in rows],
        total=total,
        page=page,
        size=size,
    )


@router.get("/payslips/{payslip_id}", response_model=PayslipRead)
def get_payslip(payslip_id: int, db: DbSession, viewer: CurrentUser) -> PayslipRead:
    """Return one payslip.

    Args:
        payslip_id: The payslip to fetch.
        db: The request database session.
        viewer: The authenticated user.

    Returns:
        The payslip.

    Raises:
        HTTPException: 404 when no such payslip exists; 403 when the caller is neither a
            payroll-capable role nor the payslip's own employee.
    """
    payslip = db.get(Payslip, payslip_id)
    if payslip is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Payslip {payslip_id} not found",
        )
    if not can_view_sensitive(viewer) and payslip.employee_id != viewer.employee_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You may only view your own payslip",
        )
    return _serialise_payslip(db, payslip)
