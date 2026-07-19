"""Payroll request/response schemas: groups, runs, payslips and statutory filings."""

import json
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import MoneyCents


class PayrollGroupBase(BaseModel):
    """Fields common to payroll group create and update."""

    name: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=1, max_length=16)
    description: str | None = None
    pay_day_of_month: int = Field(default=25, ge=1, le=31)
    is_active: bool = True


class PayrollGroupCreate(PayrollGroupBase):
    """Payload for creating a payroll group."""


class PayrollGroupUpdate(BaseModel):
    """Partial update for a payroll group."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    pay_day_of_month: int | None = Field(default=None, ge=1, le=31)
    is_active: bool | None = None


class PayrollGroupRead(PayrollGroupBase):
    """A payroll group as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    member_count: int = 0


class PayrollRunCreate(BaseModel):
    """Payload for starting a payroll run over a group's period."""

    payroll_group_id: int
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)


class PayslipLineRead(BaseModel):
    """One itemised line on a payslip."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    line_type: str
    description: str
    amount: MoneyCents
    quantity: Decimal | None = None
    rate: Decimal | None = None


class PayslipRead(BaseModel):
    """One employee's payslip for a run."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    payroll_run_id: int
    employee_id: int
    employee_name: str | None = None
    staff_no: str | None = None
    basic_salary: MoneyCents
    allowances: MoneyCents
    overtime_pay: MoneyCents
    gross: MoneyCents
    cpf_employee: MoneyCents
    cpf_employer: MoneyCents
    other_deductions: MoneyCents
    total_deductions: MoneyCents
    net_pay: MoneyCents
    ordinary_wages: MoneyCents
    additional_wages: MoneyCents
    prorated: bool
    remarks: str | None = None
    lines: list[PayslipLineRead] = Field(default_factory=list)


def _parse_calculation_errors(value: object) -> object:
    """Parse a JSON-encoded ``calculation_errors`` column into a list.

    Args:
        value: The raw column value — a JSON string, an already-parsed list, or None.

    Returns:
        A list of per-employee error dicts, defaulting to an empty list when there is
        nothing to parse or the stored text is malformed.
    """
    if value is None:
        return []
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return []
    return value


class PayrollRunRead(BaseModel):
    """A payroll run as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    payroll_group_id: int
    payroll_group_name: str | None = None
    period_year: int
    period_month: int
    period_label: str
    period_start: date
    period_end: date
    status: str
    total_gross: MoneyCents
    total_deductions: MoneyCents
    total_net: MoneyCents
    total_cpf_employee: MoneyCents
    total_cpf_employer: MoneyCents
    employee_count: int
    has_negative_net: bool
    calculation_errors: list[dict] = Field(default_factory=list)
    created_at: datetime
    calculated_at: datetime | None = None
    approved_at: datetime | None = None

    @field_validator("calculation_errors", mode="before")
    @classmethod
    def _coerce_calculation_errors(cls, value: object) -> object:
        """Parse the JSON-text ``calculation_errors`` column into a list.

        Args:
            value: The raw value supplied to the field.

        Returns:
            The parsed list of per-employee error dicts.
        """
        return _parse_calculation_errors(value)


class StatutoryFilingRead(BaseModel):
    """A generated IR8A, IR21 or GIRO file."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    payroll_run_id: int
    filing_type: str
    file_name: str
    record_count: int
    hash_total_cents: int
    generated_at: datetime


class PayrollSummary(BaseModel):
    """Dashboard payroll cost summary across runs."""

    total_runs: int
    total_gross_ytd: MoneyCents
    total_net_ytd: MoneyCents
    total_cpf_employee_ytd: MoneyCents
    total_cpf_employer_ytd: MoneyCents
    runs_with_negative_net: int
    latest_run_status: str | None = None
