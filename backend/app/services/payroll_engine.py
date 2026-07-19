"""The payroll calculation engine.

``run_payroll`` is find-or-create-and-calculate for a group's period, and is deliberately
idempotent: calling it again for the same ``(payroll_group_id, year, month)`` while the run
is still DRAFT or CALCULATED wipes and rebuilds every payslip and payslip line from current
employee, salary and approved-overtime data. An APPROVED (or PAID) run refuses to be
recalculated — payroll history must not change out from under an approval — and the caller
gets :class:`ImmutablePayrollRunError` rather than a silently no-op'd or corrupted run.
Distinguishing a fresh "create" call from a deliberate "recalculate" call (so that a true
duplicate can be rejected with 409 rather than treated as a recalculation) is the router's
job: it queries for an existing run before calling this function on the create path.

**Pro-ration rule.** An employee who joins or exits partway through the period is paid
their basic salary times the fraction of *calendar days* in the period they were actually
employed for: ``worked_days / period_days``, where ``worked_days`` spans
``max(period_start, join_date)`` to ``min(period_end, exit_date or period_end)`` inclusive
of both ends. Overtime pay is never pro-rated — it is already dated pay for hours actually
worked on specific days.

**Wage classification for CPF.** Basic salary (pro-rated) plus allowances are treated as
Ordinary Wages; overtime pay is treated as Additional Wages. This is a simplification
appropriate to demonstration configuration (``statutory_config.REVIEW_BEFORE_PRODUCTION``)
and is recorded here rather than left implicit.

**Failure handling.** An employee with no salary configured, or no date of birth on file
(CPF cannot be computed without one), is never given a silent zero-value payslip. They are
skipped and recorded by staff number and message in ``PayrollRun.calculation_errors`` (a
JSON list), and the run still completes for everyone else. A payroll group with zero
employees eligible for the period is a harder failure — :class:`EmptyPayrollGroupError` —
because a "successful" run over nobody would silently hide a configuration mistake.
"""

import calendar
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.models.attendance import OvertimeRequest, OvertimeStatus
from app.models.employee import Employee
from app.models.payroll import (
    PayrollGroup,
    PayrollRun,
    PayrollRunStatus,
    Payslip,
    PayslipLine,
    PayslipLineType,
)
from app.services.cpf import compute_cpf
from app.services.money import ZERO, round_sgd


class PayrollEngineError(Exception):
    """Base class for payroll-engine domain errors the router translates to HTTP responses."""


class PayrollGroupNotFoundError(PayrollEngineError):
    """Raised when the payroll group referenced by a run does not exist."""


class EmptyPayrollGroupError(PayrollEngineError):
    """Raised when a payroll group has no employee eligible for the requested period."""


class ImmutablePayrollRunError(PayrollEngineError):
    """Raised when calculating a run whose status forbids recalculation."""


class PayslipCalculationError(PayrollEngineError):
    """Raised for one employee's calculation failure; collected, never fatal to the run."""


def _period_bounds(year: int, month: int) -> tuple[date, date]:
    """Return the first and last calendar date of a year/month period.

    Args:
        year: The calendar year.
        month: The calendar month (1-12).

    Returns:
        A ``(period_start, period_end)`` tuple.
    """
    period_start = date(year, month, 1)
    days_in_month = calendar.monthrange(year, month)[1]
    period_end = date(year, month, days_in_month)
    return period_start, period_end


def _resolve_members(
    db: Session, group: PayrollGroup, period_start: date, period_end: date
) -> list[Employee]:
    """Return the employees in a group who were employed at any point during a period.

    Args:
        db: The active database session.
        group: The payroll group.
        period_start: The first date of the period.
        period_end: The last date of the period.

    Returns:
        The eligible employees, ordered by staff number.
    """
    return list(
        db.scalars(
            select(Employee)
            .where(
                Employee.payroll_group_id == group.id,
                Employee.join_date <= period_end,
                or_(Employee.exit_date.is_(None), Employee.exit_date >= period_start),
            )
            .order_by(Employee.staff_no)
        )
    )


def _reset_run(db: Session, run: PayrollRun) -> None:
    """Clear a DRAFT/CALCULATED run's payslips and release any overtime it had consumed.

    Args:
        db: The active database session.
        run: The run to reset in place.
    """
    db.execute(
        update(OvertimeRequest)
        .where(OvertimeRequest.payroll_run_id == run.id)
        .values(payroll_run_id=None)
    )
    for payslip in list(run.payslips):
        db.delete(payslip)
    db.flush()
    run.calculation_errors = None
    run.has_negative_net = False


def _ytd_ordinary_wages(
    db: Session, employee_id: int, year: int, month: int
) -> Decimal:
    """Return an employee's Ordinary Wages already subject to CPF earlier this calendar year.

    Args:
        db: The active database session.
        employee_id: The employee.
        year: The current contribution year.
        month: The current contribution month — prior months only are summed.

    Returns:
        The year-to-date Ordinary Wages, in dollars.
    """
    completed_statuses = {
        PayrollRunStatus.CALCULATED.value,
        PayrollRunStatus.APPROVED.value,
        PayrollRunStatus.PAID.value,
    }
    total = db.scalar(
        select(func.sum(Payslip.ordinary_wages))
        .select_from(Payslip)
        .join(PayrollRun, PayrollRun.id == Payslip.payroll_run_id)
        .where(
            Payslip.employee_id == employee_id,
            PayrollRun.period_year == year,
            PayrollRun.period_month < month,
            PayrollRun.status.in_(completed_statuses),
        )
    )
    return total if total is not None else ZERO


def _calculate_payslip(db: Session, run: PayrollRun, employee: Employee) -> Payslip:
    """Calculate and persist one employee's payslip for a run.

    Args:
        db: The active database session.
        run: The run being calculated. Must already be flushed (have an id).
        employee: The employee to calculate.

    Returns:
        The created, flushed :class:`Payslip`.

    Raises:
        PayslipCalculationError: If the employee has no salary configured, or no date of
            birth on file.
    """
    if employee.basic_salary is None or employee.basic_salary <= ZERO:
        raise PayslipCalculationError(
            f"Employee {employee.staff_no} has no salary configured"
        )
    if employee.date_of_birth is None:
        raise PayslipCalculationError(
            f"Employee {employee.staff_no} has no date of birth on file; CPF cannot be computed"
        )

    period_days = (run.period_end - run.period_start).days + 1
    effective_start = max(run.period_start, employee.join_date)
    effective_end = (
        min(run.period_end, employee.exit_date)
        if employee.exit_date
        else run.period_end
    )
    worked_days = (effective_end - effective_start).days + 1
    prorated = worked_days < period_days

    if prorated:
        factor = Decimal(worked_days) / Decimal(period_days)
        basic = round_sgd(employee.basic_salary * factor)
    else:
        basic = round_sgd(employee.basic_salary)

    allowances = ZERO

    ot_requests = list(
        db.scalars(
            select(OvertimeRequest).where(
                OvertimeRequest.employee_id == employee.id,
                OvertimeRequest.work_date >= run.period_start,
                OvertimeRequest.work_date <= run.period_end,
                OvertimeRequest.status == OvertimeStatus.APPROVED.value,
                OvertimeRequest.payroll_run_id.is_(None),
            )
        )
    )
    overtime_pay = round_sgd(sum((request.amount for request in ot_requests), ZERO))

    gross = round_sgd(basic + allowances + overtime_pay)
    ordinary_wages = round_sgd(basic + allowances)
    additional_wages = overtime_pay

    ordinary_wages_ytd = _ytd_ordinary_wages(
        db, employee.id, run.period_year, run.period_month
    )
    cpf_result = compute_cpf(
        ordinary_wages=ordinary_wages,
        additional_wages=additional_wages,
        dob=employee.date_of_birth,
        on_date=run.period_end,
        ordinary_wages_ytd=ordinary_wages_ytd,
    )

    other_deductions = ZERO
    total_deductions = round_sgd(cpf_result.employee + other_deductions)
    net_pay = round_sgd(gross - total_deductions)

    payslip = Payslip(
        payroll_run_id=run.id,
        employee_id=employee.id,
        basic_salary=basic,
        allowances=allowances,
        overtime_pay=overtime_pay,
        gross=gross,
        cpf_employee=cpf_result.employee,
        cpf_employer=cpf_result.employer,
        other_deductions=other_deductions,
        total_deductions=total_deductions,
        net_pay=net_pay,
        ordinary_wages=ordinary_wages,
        additional_wages=additional_wages,
        prorated=prorated,
        remarks=f"Pro-rated {worked_days}/{period_days} days" if prorated else None,
    )
    db.add(payslip)
    db.flush()

    lines: list[PayslipLine] = [
        PayslipLine(
            payslip_id=payslip.id,
            line_type=PayslipLineType.EARNING.value,
            description="Basic salary" + (" (pro-rated)" if prorated else ""),
            amount=basic,
        )
    ]
    if overtime_pay > ZERO:
        lines.append(
            PayslipLine(
                payslip_id=payslip.id,
                line_type=PayslipLineType.OVERTIME.value,
                description="Overtime pay",
                amount=overtime_pay,
                quantity=sum((request.hours for request in ot_requests), ZERO),
            )
        )
    if cpf_result.employee > ZERO:
        lines.append(
            PayslipLine(
                payslip_id=payslip.id,
                line_type=PayslipLineType.DEDUCTION.value,
                description="CPF contribution — employee",
                amount=cpf_result.employee,
            )
        )
    if cpf_result.employer > ZERO:
        lines.append(
            PayslipLine(
                payslip_id=payslip.id,
                line_type=PayslipLineType.EMPLOYER_CONTRIBUTION.value,
                description="CPF contribution — employer",
                amount=cpf_result.employer,
            )
        )
    for line in lines:
        db.add(line)

    for request in ot_requests:
        request.payroll_run_id = run.id

    db.flush()
    return payslip


def run_payroll(
    db: Session, payroll_group_id: int, year: int, month: int
) -> PayrollRun:
    """Calculate payroll for a group's period, creating the run if it does not yet exist.

    Args:
        db: The active database session.
        payroll_group_id: The payroll group to run.
        year: The contribution year.
        month: The contribution month (1-12).

    Returns:
        The calculated :class:`PayrollRun`, flushed but not committed — the caller commits.

    Raises:
        PayrollGroupNotFoundError: If no such payroll group exists.
        EmptyPayrollGroupError: If no employee is eligible for the period.
        ImmutablePayrollRunError: If a run already exists for this group and period and is
            APPROVED or PAID.
    """
    group = db.get(PayrollGroup, payroll_group_id)
    if group is None:
        raise PayrollGroupNotFoundError(f"Payroll group {payroll_group_id} not found")

    period_start, period_end = _period_bounds(year, month)

    existing_run = db.scalar(
        select(PayrollRun).where(
            PayrollRun.payroll_group_id == payroll_group_id,
            PayrollRun.period_year == year,
            PayrollRun.period_month == month,
        )
    )
    if existing_run is not None and existing_run.status in {
        PayrollRunStatus.APPROVED.value,
        PayrollRunStatus.PAID.value,
    }:
        raise ImmutablePayrollRunError(
            f"Payroll run {existing_run.id} for {group.name} {year:04d}-{month:02d} is "
            f"{existing_run.status} and cannot be recalculated"
        )

    members = _resolve_members(db, group, period_start, period_end)
    if not members:
        raise EmptyPayrollGroupError(
            f"Payroll group {payroll_group_id} ({group.name}) has no employee eligible for "
            f"{year:04d}-{month:02d}"
        )

    if existing_run is not None:
        run = existing_run
        _reset_run(db, run)
    else:
        run = PayrollRun(
            payroll_group_id=group.id,
            period_year=year,
            period_month=month,
            period_start=period_start,
            period_end=period_end,
            status=PayrollRunStatus.DRAFT.value,
        )
        db.add(run)
        db.flush()

    errors: list[dict[str, Any]] = []
    totals = {
        "gross": ZERO,
        "deductions": ZERO,
        "net": ZERO,
        "cpf_employee": ZERO,
        "cpf_employer": ZERO,
    }
    employee_count = 0
    has_negative_net = False

    for employee in members:
        try:
            payslip = _calculate_payslip(db, run, employee)
        except PayslipCalculationError as exc:
            errors.append(
                {
                    "employee_id": employee.id,
                    "staff_no": employee.staff_no,
                    "message": str(exc),
                }
            )
            continue

        totals["gross"] += payslip.gross
        totals["deductions"] += payslip.total_deductions
        totals["net"] += payslip.net_pay
        totals["cpf_employee"] += payslip.cpf_employee
        totals["cpf_employer"] += payslip.cpf_employer
        employee_count += 1
        if payslip.net_pay < ZERO:
            has_negative_net = True

    run.total_gross = round_sgd(totals["gross"])
    run.total_deductions = round_sgd(totals["deductions"])
    run.total_net = round_sgd(totals["net"])
    run.total_cpf_employee = round_sgd(totals["cpf_employee"])
    run.total_cpf_employer = round_sgd(totals["cpf_employer"])
    run.employee_count = employee_count
    run.calculation_errors = json.dumps(errors) if errors else None
    run.has_negative_net = has_negative_net
    run.status = PayrollRunStatus.CALCULATED.value
    run.calculated_at = datetime.now(timezone.utc)

    db.flush()
    return run
