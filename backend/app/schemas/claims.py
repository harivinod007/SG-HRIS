"""Claims and benefits request/response schemas.

All monetary fields cross the API boundary as integer cents via
:data:`app.schemas.common.MoneyCents`, per docs/CONTRACT.md §4.
"""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import MoneyCents


class ClaimTypeBase(BaseModel):
    """Fields common to claim type create and read."""

    name: str = Field(min_length=1, max_length=80)
    code: str = Field(min_length=1, max_length=16)
    annual_cap: MoneyCents = 0
    requires_receipt: bool = True
    description: str | None = None


class ClaimTypeCreate(ClaimTypeBase):
    """Payload for creating a claim type."""


class ClaimTypeUpdate(BaseModel):
    """Partial update for a claim type. Every field is optional."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    annual_cap: MoneyCents | None = None
    requires_receipt: bool | None = None
    description: str | None = None


class ClaimTypeRead(ClaimTypeBase):
    """A claim type as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int


class ClaimCreate(BaseModel):
    """Payload for submitting an expense claim.

    HR may submit on behalf of another employee via ``employee_id``; every other role is
    restricted by the router to their own record.
    """

    employee_id: int | None = None
    claim_type_id: int
    claim_date: date
    amount: MoneyCents
    description: str = Field(min_length=1, max_length=300)
    receipt_reference: str | None = None

    @field_validator("amount")
    @classmethod
    def _amount_positive(cls, value: int) -> int:
        """Reject a non-positive claim amount.

        Args:
            value: The claim amount in cents.

        Returns:
            The validated amount.

        Raises:
            ValueError: If the amount is zero or negative, naming the offending value.
        """
        if value <= 0:
            raise ValueError(
                f"Claim amount must be greater than zero, got {value} cents"
            )
        return value


class ClaimDecisionRequest(BaseModel):
    """Payload for approving or rejecting a claim."""

    reason: str | None = None


class ClaimRead(BaseModel):
    """An expense claim as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    employee_name: str
    claim_type_id: int
    claim_type_name: str
    claim_date: date
    amount: MoneyCents
    description: str
    receipt_reference: str | None = None
    status: str
    approver_id: int | None = None
    approver_name: str | None = None
    decision_reason: str | None = None
    decided_at: datetime | None = None
    created_at: datetime


class ClaimSummaryRow(BaseModel):
    """One claim-type row within a claims summary."""

    claim_type_id: int
    claim_type_name: str
    count: int
    total_amount: MoneyCents


class ClaimSummary(BaseModel):
    """An aggregated claims report."""

    total_count: int
    total_amount: MoneyCents
    by_type: list[ClaimSummaryRow]
    by_status: dict[str, int]


class BenefitPlanBase(BaseModel):
    """Fields common to benefit plan create and read."""

    name: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=1, max_length=16)
    provider: str | None = None
    coverage_summary: str | None = None
    annual_value: MoneyCents = 0
    employee_contribution: MoneyCents = 0
    is_active: bool = True


class BenefitPlanCreate(BenefitPlanBase):
    """Payload for creating a benefit plan."""


class BenefitPlanUpdate(BaseModel):
    """Partial update for a benefit plan. Every field is optional."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    provider: str | None = None
    coverage_summary: str | None = None
    annual_value: MoneyCents | None = None
    employee_contribution: MoneyCents | None = None
    is_active: bool | None = None


class BenefitPlanRead(BenefitPlanBase):
    """A benefit plan as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int


class BenefitEnrolmentCreate(BaseModel):
    """Payload for enrolling in a benefit plan.

    HR may enrol on behalf of another employee via ``employee_id``; every other role is
    restricted by the router to their own record.
    """

    employee_id: int | None = None
    benefit_plan_id: int
    enrolled_on: date | None = None


class BenefitEnrolmentRead(BaseModel):
    """A benefit enrolment as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    employee_name: str
    benefit_plan_id: int
    benefit_plan_name: str
    enrolled_on: date
    ends_on: date | None = None
    is_active: bool
