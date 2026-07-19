"""IRAS statutory return exports: IR8A (annual employee remuneration) and IR21 (non-citizen
cessation notification).

Every reportable field comes from the field sets defined in
:mod:`app.services.statutory_config` (``IR8A_FIELDS`` / ``IR21_FIELDS``), so the set of
fields lives in exactly one place. This module only maps each field's ``source_attr`` onto
the payslip/employee data this schema actually captures; several IRAS fields — bonus,
director's fees, itemised transport/meal allowances, commission, donations, pension
contributions — have no dedicated column yet and are reported as zero rather than guessed
at. That gap is intentional and documented here rather than hidden.

Every generated export is written under ``backend/exports/`` (gitignored — see
docs/CONTRACT.md and .gitignore) as both a CSV and an XLSX workbook. The XLSX is the
canonical, downloadable artefact tracked on the resulting
:class:`~app.models.payroll.StatutoryFiling` row.
"""

import csv
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.payroll import PayrollRun, Payslip
from app.services.money import ZERO
from app.services.statutory_config import IR8A_FIELDS, IR21_FIELDS, IrasField

#: Directory every generated statutory export is written to. Gitignored.
EXPORTS_DIR = Path(__file__).resolve().parents[2] / "exports"

#: Identity columns written ahead of the statutory field codes in every export.
_IDENTITY_HEADERS = ["staff_no", "full_name", "nric_fin"]

#: Maps an IR8A field's source_attr to how it is read off a Payslip. Fields absent from
#: this mapping have no dedicated data source and are reported as zero.
_IR8A_SOURCE = {
    "gross": lambda payslip: payslip.gross,
    "cpf_employee": lambda payslip: payslip.cpf_employee,
    "cpf_employer": lambda payslip: payslip.cpf_employer,
    "allowance_other": lambda payslip: payslip.allowances,
}


class GeneratedFile(NamedTuple):
    """One generated statutory export.

    Attributes:
        file_name: The XLSX file's name — the canonical, downloadable artefact.
        file_path: The XLSX file's absolute path on disk.
        record_count: The number of employee rows written.
    """

    file_name: str
    file_path: str
    record_count: int


def _ensure_exports_dir() -> None:
    """Create the exports directory if it does not already exist."""
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)


def _write_export(
    prefix: str, fields: list[IrasField], rows: list[dict[str, str]]
) -> GeneratedFile:
    """Write a CSV and an XLSX workbook for a set of IRAS rows.

    Args:
        prefix: File name prefix, e.g. ``"IR8A"``.
        fields: The IRAS field definitions supplying the column order.
        rows: One dict per employee, keyed by the identity headers and field codes.

    Returns:
        The generated XLSX file's :class:`GeneratedFile` descriptor.
    """
    _ensure_exports_dir()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    headers = [*_IDENTITY_HEADERS, *[field.code for field in fields]]

    csv_path = EXPORTS_DIR / f"{prefix}_{stamp}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)

    xlsx_path = EXPORTS_DIR / f"{prefix}_{stamp}.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = prefix
    sheet.append(headers)
    for row in rows:
        sheet.append([row.get(header, "") for header in headers])
    workbook.save(xlsx_path)

    return GeneratedFile(
        file_name=xlsx_path.name, file_path=str(xlsx_path), record_count=len(rows)
    )


def _payslip_field_value(payslip: Payslip, source_attr: str) -> Decimal:
    """Resolve one IR8A field's value from a payslip.

    Args:
        payslip: The payslip to read.
        source_attr: The field's ``source_attr``.

    Returns:
        The value in dollars, or zero when the field has no dedicated data source.
    """
    resolver = _IR8A_SOURCE.get(source_attr)
    if resolver is None:
        return ZERO
    value = resolver(payslip)
    return value if value is not None else ZERO


def _identity_row(employee: Employee) -> dict[str, str]:
    """Build the identity columns common to every export row.

    Args:
        employee: The employee the row describes.

    Returns:
        A dict of the identity header values.
    """
    return {
        "staff_no": employee.staff_no,
        "full_name": employee.full_name,
        "nric_fin": employee.nric_fin or "",
    }


def generate_ir8a(db: Session, run: PayrollRun) -> GeneratedFile:
    """Generate the IR8A export for every payslip in a payroll run.

    Args:
        db: The active database session.
        run: The payroll run to export.

    Returns:
        The generated file's descriptor.

    Raises:
        ValueError: If the run has no payslips to export.
    """
    payslips = list(
        db.scalars(
            select(Payslip)
            .where(Payslip.payroll_run_id == run.id)
            .order_by(Payslip.employee_id)
        )
    )
    if not payslips:
        raise ValueError(f"Payroll run {run.id} has no payslips to export for IR8A")

    rows: list[dict[str, str]] = []
    for payslip in payslips:
        employee = db.get(Employee, payslip.employee_id)
        if employee is None:
            continue
        row = _identity_row(employee)
        for field in IR8A_FIELDS:
            row[field.code] = str(_payslip_field_value(payslip, field.source_attr))
        rows.append(row)

    return _write_export("IR8A", IR8A_FIELDS, rows)


def generate_ir21(db: Session, employee: Employee) -> GeneratedFile:
    """Generate the IR21 cessation export for one non-citizen employee.

    Aggregates gross pay and CPF contributions across every payslip the employee has ever
    received. Fields with no dedicated data source (bonus, gratuity, leave encashment,
    amount withheld) are reported as zero.

    Args:
        db: The active database session.
        employee: The cessating employee.

    Returns:
        The generated file's descriptor.

    Raises:
        ValueError: If the employee has no recorded exit date.
    """
    if employee.exit_date is None:
        raise ValueError(
            f"Employee {employee.staff_no} has no exit date recorded for IR21"
        )

    payslips = list(
        db.scalars(select(Payslip).where(Payslip.employee_id == employee.id))
    )
    total_gross = sum((payslip.gross for payslip in payslips), ZERO)
    total_cpf_employee = sum((payslip.cpf_employee for payslip in payslips), ZERO)
    total_cpf_employer = sum((payslip.cpf_employer for payslip in payslips), ZERO)

    values = {
        "cessation_date": employee.exit_date.isoformat(),
        "gross": str(total_gross),
        "bonus": str(ZERO),
        "allowances": str(ZERO),
        "gratuity": str(ZERO),
        "leave_encashment": str(ZERO),
        "cpf_employee": str(total_cpf_employee),
        "cpf_employer": str(total_cpf_employer),
        "amount_withheld": str(ZERO),
    }
    row = _identity_row(employee)
    for field in IR21_FIELDS:
        row[field.code] = values.get(field.source_attr, str(ZERO))

    return _write_export("IR21", IR21_FIELDS, [row])
