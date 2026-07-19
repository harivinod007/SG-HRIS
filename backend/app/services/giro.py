"""GIRO bank credit file export: a fixed-width header record, one detail record per paid
employee, and a trailer record.

Every field's offset, width and justification come from
``app.services.statutory_config.GIRO_RECORD_LAYOUT`` (docs/CONTRACT.md §5) — this module
contains no statutory numeric literal. Every assembled record is verified to be exactly
``GIRO_RECORD_WIDTH`` characters, and the trailer's ``hash_total_cents`` is computed as the
exact sum of every detail record's amount so the two can never drift apart.
"""

from datetime import date, datetime, timezone
from pathlib import Path
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.payroll import PayrollRun, Payslip
from app.services.money import ZERO, to_cents
from app.services.statutory_config import (
    GIRO_DETAIL_TYPE,
    GIRO_HEADER_TYPE,
    GIRO_ORIGINATOR,
    GIRO_RECORD_LAYOUT,
    GIRO_RECORD_WIDTH,
    GIRO_TRAILER_TYPE,
    GiroField,
)

#: Directory every generated GIRO file is written to. Gitignored.
EXPORTS_DIR = Path(__file__).resolve().parents[2] / "exports"


class GeneratedFile(NamedTuple):
    """One generated GIRO bank file.

    Attributes:
        file_name: The file's name.
        file_path: The file's absolute path on disk.
        record_count: The number of detail (payee) records written.
        hash_total_cents: The sum of every detail amount, in cents — matches the trailer.
    """

    file_name: str
    file_path: str
    record_count: int
    hash_total_cents: int


def _format_field(value: str, field: GiroField) -> str:
    """Pad or zero-pad a value to its fixed field width.

    Args:
        value: The raw, unpadded value.
        field: The field definition supplying width and justification.

    Returns:
        The value padded to exactly ``field.width`` characters.

    Raises:
        ValueError: If the value is longer than the field's width — naming the field and
            the offending value rather than silently truncating a bank account number.
    """
    text = value or ""
    if len(text) > field.width:
        raise ValueError(
            f"GIRO field {field.name!r} value {text!r} exceeds its {field.width}-character "
            "width"
        )
    return (
        text.rjust(field.width, "0")
        if field.justify == "R"
        else text.ljust(field.width)
    )


def _build_record(layout: list[GiroField], values: dict[str, str]) -> str:
    """Assemble one fixed-width record from a layout and its field values.

    Args:
        layout: The ordered field definitions for this record type.
        values: A mapping of field name to raw (unpadded) value.

    Returns:
        The assembled record, exactly ``GIRO_RECORD_WIDTH`` characters long.

    Raises:
        ValueError: If the assembled record is not exactly ``GIRO_RECORD_WIDTH`` characters.
    """
    record = "".join(
        _format_field(values.get(field.name, ""), field) for field in layout
    )
    if len(record) != GIRO_RECORD_WIDTH:
        raise ValueError(
            f"Assembled GIRO record is {len(record)} characters, expected {GIRO_RECORD_WIDTH}"
        )
    return record


def _ensure_exports_dir() -> None:
    """Create the exports directory if it does not already exist."""
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)


def generate_giro_file(db: Session, run: PayrollRun) -> GeneratedFile:
    """Generate the GIRO bank credit file for every eligible payslip in a payroll run.

    Only payslips with a strictly positive net pay and a bank account on file become detail
    records — a negative or zero net pay cannot be credited through a standard GIRO batch.

    Args:
        db: The active database session.
        run: The payroll run to export.

    Returns:
        The generated file's descriptor.

    Raises:
        ValueError: If no payslip in the run is eligible for a GIRO credit.
    """
    payslips = list(
        db.scalars(
            select(Payslip)
            .where(Payslip.payroll_run_id == run.id)
            .order_by(Payslip.employee_id)
        )
    )

    detail_records: list[str] = []
    amounts_cents: list[int] = []
    for payslip in payslips:
        if payslip.net_pay is None or payslip.net_pay <= ZERO:
            continue
        employee = db.get(Employee, payslip.employee_id)
        if employee is None or not employee.bank_account_no:
            continue
        amount_cents = to_cents(payslip.net_pay)
        detail_records.append(
            _build_record(
                GIRO_RECORD_LAYOUT["detail"],
                {
                    "record_type": GIRO_DETAIL_TYPE,
                    "receiving_bank_code": employee.bank_code or "",
                    "receiving_branch_code": employee.bank_branch_code or "",
                    "receiving_account_no": employee.bank_account_no,
                    "amount_cents": str(amount_cents),
                    "payee_reference": f"PAYRUN{run.id}E{employee.id}",
                    "payee_name": employee.full_name,
                    "filler": "",
                },
            )
        )
        amounts_cents.append(amount_cents)

    if not detail_records:
        raise ValueError(
            f"Payroll run {run.id} has no payee eligible for a GIRO credit"
        )

    record_count = len(detail_records)
    hash_total_cents = sum(amounts_cents)

    header = _build_record(
        GIRO_RECORD_LAYOUT["header"],
        {
            "record_type": GIRO_HEADER_TYPE,
            "originating_bank_code": GIRO_ORIGINATOR["bank_code"],
            "originating_branch_code": GIRO_ORIGINATOR["branch_code"],
            "originating_account_no": GIRO_ORIGINATOR["account_no"],
            "value_date": date.today().strftime("%Y%m%d"),
            "batch_reference": f"PAYRUN{run.id}",
            "originator_name": GIRO_ORIGINATOR["originator_name"],
            "filler": "",
        },
    )
    trailer = _build_record(
        GIRO_RECORD_LAYOUT["trailer"],
        {
            "record_type": GIRO_TRAILER_TYPE,
            "record_count": str(record_count),
            "hash_total_cents": str(hash_total_cents),
            "filler": "",
        },
    )

    _ensure_exports_dir()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    file_name = f"GIRO_{run.id}_{stamp}.txt"
    file_path = EXPORTS_DIR / file_name
    file_path.write_text(
        "\n".join([header, *detail_records, trailer]) + "\n", encoding="utf-8"
    )

    return GeneratedFile(
        file_name=file_name,
        file_path=str(file_path),
        record_count=record_count,
        hash_total_cents=hash_total_cents,
    )
