"""Payroll models: groups, runs, payslips and statutory filings.

Every monetary column is ``Numeric(12, 2)``. ``Float`` is forbidden — see
docs/CONTRACT.md §4.
"""

import enum
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class PayrollRunStatus(str, enum.Enum):
    """Payroll run lifecycle. Only DRAFT and CALCULATED runs are mutable."""

    DRAFT = "DRAFT"
    CALCULATED = "CALCULATED"
    APPROVED = "APPROVED"
    PAID = "PAID"


class PayslipLineType(str, enum.Enum):
    """Classification of a payslip line, driving how it affects gross and net."""

    EARNING = "EARNING"
    ALLOWANCE = "ALLOWANCE"
    OVERTIME = "OVERTIME"
    DEDUCTION = "DEDUCTION"
    EMPLOYER_CONTRIBUTION = "EMPLOYER_CONTRIBUTION"


class FilingType(str, enum.Enum):
    """Statutory file types generated from an approved payroll run."""

    IR8A = "IR8A"
    IR21 = "IR21"
    GIRO = "GIRO"


class PayrollGroup(Base):
    """A group of employees paid on a common cycle.

    The specification calls for multiple employee groups; a group carries its own pay day
    and may be run independently of the others.
    """

    __tablename__ = "payroll_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    pay_day_of_month: Mapped[int] = mapped_column(Integer, nullable=False, default=25)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    runs: Mapped[list["PayrollRun"]] = relationship(
        "PayrollRun", back_populates="group"
    )


class PayrollRun(Base):
    """One payroll cycle for one group over one period."""

    __tablename__ = "payroll_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payroll_group_id: Mapped[int] = mapped_column(
        ForeignKey("payroll_groups.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    period_year: Mapped[int] = mapped_column(Integer, nullable=False)
    period_month: Mapped[int] = mapped_column(Integer, nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=PayrollRunStatus.DRAFT.value, index=True
    )

    total_gross: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    total_deductions: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    total_net: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    total_cpf_employee: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    total_cpf_employer: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    employee_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    calculation_errors: Mapped[str | None] = mapped_column(
        Text, nullable=True, doc="JSON list of per-employee calculation problems."
    )
    has_negative_net: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, doc="Flags a run needing manual review."
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    calculated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    approved_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True
    )

    group: Mapped["PayrollGroup"] = relationship("PayrollGroup", back_populates="runs")
    payslips: Mapped[list["Payslip"]] = relationship(
        "Payslip", back_populates="run", cascade="all, delete-orphan"
    )
    filings: Mapped[list["StatutoryFiling"]] = relationship(
        "StatutoryFiling", back_populates="run", cascade="all, delete-orphan"
    )

    @property
    def period_label(self) -> str:
        """Return the run period as ``YYYY-MM``."""
        return f"{self.period_year:04d}-{self.period_month:02d}"


class Payslip(Base):
    """One employee's pay for one run."""

    __tablename__ = "payslips"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payroll_run_id: Mapped[int] = mapped_column(
        ForeignKey("payroll_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    basic_salary: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    allowances: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    overtime_pay: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    gross: Mapped[Numeric] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    cpf_employee: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    cpf_employer: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    other_deductions: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    total_deductions: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    net_pay: Mapped[Numeric] = mapped_column(Numeric(12, 2), nullable=False, default=0)

    ordinary_wages: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    additional_wages: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    prorated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    run: Mapped["PayrollRun"] = relationship("PayrollRun", back_populates="payslips")
    lines: Mapped[list["PayslipLine"]] = relationship(
        "PayslipLine", back_populates="payslip", cascade="all, delete-orphan"
    )


class PayslipLine(Base):
    """An itemised line on a payslip."""

    __tablename__ = "payslip_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payslip_id: Mapped[int] = mapped_column(
        ForeignKey("payslips.id", ondelete="CASCADE"), nullable=False, index=True
    )
    line_type: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    amount: Mapped[Numeric] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    quantity: Mapped[Numeric | None] = mapped_column(Numeric(10, 2), nullable=True)
    rate: Mapped[Numeric | None] = mapped_column(Numeric(12, 4), nullable=True)

    payslip: Mapped["Payslip"] = relationship("Payslip", back_populates="lines")


class StatutoryFiling(Base):
    """A generated IR8A, IR21 or GIRO file."""

    __tablename__ = "statutory_filings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payroll_run_id: Mapped[int] = mapped_column(
        ForeignKey("payroll_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    filing_type: Mapped[str] = mapped_column(String(16), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    record_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hash_total_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    run: Mapped["PayrollRun"] = relationship("PayrollRun", back_populates="filings")
