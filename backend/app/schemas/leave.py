"""Leave management request/response schemas.

Money is never involved here — leave is denominated in days (``Decimal``, one decimal
place, to support half-day requests), so :class:`app.schemas.common.MoneyCents` is not
used in this module.
"""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class LeaveTypeBase(BaseModel):
    """Fields common to leave type create and read."""

    name: str = Field(min_length=1, max_length=80)
    code: str = Field(min_length=1, max_length=16)
    default_days_per_year: Decimal = Field(default=Decimal("0"), ge=0)
    requires_attachment: bool = False
    is_paid: bool = True
    description: str | None = None


class LeaveTypeCreate(LeaveTypeBase):
    """Payload for creating a leave type."""


class LeaveTypeUpdate(BaseModel):
    """Partial update for a leave type. Every field is optional."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    default_days_per_year: Decimal | None = Field(default=None, ge=0)
    requires_attachment: bool | None = None
    is_paid: bool | None = None
    description: str | None = None


class LeaveTypeRead(LeaveTypeBase):
    """A leave type as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int


class LeaveRequestCreate(BaseModel):
    """Payload for submitting a leave request.

    HR may submit on behalf of another employee via ``employee_id``; every other role is
    restricted by the router to their own record.
    """

    employee_id: int | None = None
    leave_type_id: int
    start_date: date
    end_date: date
    is_half_day: bool = False
    reason: str | None = None

    @model_validator(mode="after")
    def _validate_dates(self) -> "LeaveRequestCreate":
        """Reject an inverted date range or a multi-day half-day request.

        Returns:
            The validated model.

        Raises:
            ValueError: Naming the offending date(s) when invalid.
        """
        if self.end_date < self.start_date:
            raise ValueError(
                f"End date {self.end_date.isoformat()} is before start date "
                f"{self.start_date.isoformat()}"
            )
        if self.is_half_day and self.end_date != self.start_date:
            raise ValueError("A half-day request must have the same start and end date")
        return self


class LeaveDecisionRequest(BaseModel):
    """Payload for approving, rejecting or cancelling a leave request."""

    reason: str | None = None


class LeaveRequestRead(BaseModel):
    """A leave request as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    employee_name: str
    leave_type_id: int
    leave_type_name: str
    start_date: date
    end_date: date
    is_half_day: bool
    days_requested: Decimal
    reason: str | None = None
    status: str
    approver_id: int | None = None
    approver_name: str | None = None
    decision_reason: str | None = None
    decided_at: datetime | None = None
    created_at: datetime


class LeaveBalanceRead(BaseModel):
    """A materialised leave balance for one employee, leave type and year."""

    employee_id: int
    employee_name: str
    leave_type_id: int
    leave_type_name: str
    year: int
    entitled_days: Decimal
    carried_forward_days: Decimal
    taken_days: Decimal
    pending_days: Decimal
    available_days: Decimal


class LeaveCalendarEntry(BaseModel):
    """One row of team leave for the calendar grid."""

    employee_id: int
    employee_name: str
    leave_type_id: int
    leave_type_name: str
    start_date: date
    end_date: date
    is_half_day: bool
    status: str


class LeavePendingCount(BaseModel):
    """The count of leave requests awaiting the viewer's decision."""

    pending_count: int
