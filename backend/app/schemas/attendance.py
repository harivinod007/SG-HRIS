"""Time and attendance request/response schemas: shifts, roster, attendance, overtime."""

from datetime import date, datetime, time
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.attendance import OvertimeClass
from app.schemas.common import MoneyCents


class ShiftBase(BaseModel):
    """Fields common to shift create and update."""

    name: str = Field(min_length=1, max_length=80)
    code: str = Field(min_length=1, max_length=16)
    start_time: time
    end_time: time
    break_minutes: int = Field(default=60, ge=0)
    is_active: bool = True


class ShiftCreate(ShiftBase):
    """Payload for creating a shift."""


class ShiftUpdate(BaseModel):
    """Partial update for a shift."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    start_time: time | None = None
    end_time: time | None = None
    break_minutes: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class ShiftRead(ShiftBase):
    """A shift as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    crosses_midnight: bool


class RosterAssignmentCreate(BaseModel):
    """Payload for rostering an employee onto a shift for a date."""

    employee_id: int
    shift_id: int
    roster_date: date
    notes: str | None = Field(default=None, max_length=200)


class RosterAssignmentRead(BaseModel):
    """One roster assignment as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    employee_name: str | None = None
    staff_no: str | None = None
    shift_id: int
    shift_name: str | None = None
    shift_code: str | None = None
    roster_date: date
    notes: str | None = None


class RosterDayCell(BaseModel):
    """One day's roster entry for one employee in the weekly grid."""

    date: date
    assignment_id: int | None = None
    shift_id: int | None = None
    shift_code: str | None = None
    scheduled_hours: Decimal | None = None
    notes: str | None = None


class RosterWeekRow(BaseModel):
    """One employee's row across a rostered week."""

    employee_id: int
    staff_no: str
    employee_name: str
    days: list[RosterDayCell] = Field(default_factory=list)


class RosterWeekRead(BaseModel):
    """The weekly roster grid returned by ``GET /attendance/roster``."""

    week_start: date
    week_end: date
    rows: list[RosterWeekRow] = Field(default_factory=list)


class ClockInRequest(BaseModel):
    """Payload for clocking in.

    Attributes:
        timestamp: The clock-in instant. Defaults to the server's current time when
            omitted; a caller may supply an explicit device timestamp.
    """

    timestamp: datetime | None = None


class ClockOutRequest(BaseModel):
    """Payload for clocking out.

    Attributes:
        timestamp: The clock-out instant. Defaults to the server's current time when
            omitted; a caller may supply an explicit device timestamp.
    """

    timestamp: datetime | None = None


class AttendanceRecordRead(BaseModel):
    """One day's attendance record as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    employee_name: str | None = None
    staff_no: str | None = None
    work_date: date
    clock_in: datetime | None = None
    clock_out: datetime | None = None
    worked_hours: Decimal
    late_minutes: int
    is_absent: bool
    remarks: str | None = None


class OvertimeRequestCreate(BaseModel):
    """Payload for submitting an overtime claim.

    Attributes:
        employee_id: The claiming employee. Defaults to the caller's own linked employee;
            a manager or HR user may set this explicitly to submit on a report's behalf.
        work_date: The date the overtime was worked.
        hours: Overtime hours claimed. Must be positive.
        overtime_class: The classification. When omitted, it is inferred: REST_DAY when
            the employee had no rostered shift on ``work_date``, otherwise NORMAL.
        reason: Free-text justification.
    """

    employee_id: int | None = None
    work_date: date
    hours: Decimal = Field(gt=0)
    overtime_class: OvertimeClass | None = None
    reason: str | None = None


class OvertimeRejectRequest(BaseModel):
    """Payload for rejecting an overtime claim."""

    reason: str | None = None


class OvertimeRequestRead(BaseModel):
    """One overtime claim as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    employee_name: str | None = None
    staff_no: str | None = None
    work_date: date
    hours: Decimal
    overtime_class: str
    rate_multiplier: Decimal
    hourly_rate: Decimal
    amount: MoneyCents
    status: str
    approver_id: int | None = None
    approver_name: str | None = None
    payroll_run_id: int | None = None
    reason: str | None = None
    created_at: datetime
