"""Time and attendance models: shifts, rosters, attendance and overtime."""

import enum
from datetime import date, datetime, time, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Time,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class OvertimeClass(str, enum.Enum):
    """Overtime classification, selecting the pay multiplier."""

    NORMAL = "NORMAL"
    REST_DAY = "REST_DAY"
    PUBLIC_HOLIDAY = "PUBLIC_HOLIDAY"


class OvertimeStatus(str, enum.Enum):
    """Overtime approval lifecycle.

    Once overtime has been consumed by an approved payroll run it is locked, so payroll
    cannot be altered retroactively.
    """

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    PAID = "PAID"


class Shift(Base):
    """A named working pattern. A shift may cross midnight."""

    __tablename__ = "shifts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    break_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    assignments: Mapped[list["RosterAssignment"]] = relationship(
        "RosterAssignment", back_populates="shift"
    )

    @property
    def crosses_midnight(self) -> bool:
        """Return whether this shift ends on the day after it starts."""
        return self.end_time <= self.start_time


class RosterAssignment(Base):
    """An employee rostered to a shift on a date.

    One assignment per employee per date; a second insert is rejected with 409.
    """

    __tablename__ = "roster_assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    shift_id: Mapped[int] = mapped_column(
        ForeignKey("shifts.id", ondelete="RESTRICT"), nullable=False
    )
    roster_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    notes: Mapped[str | None] = mapped_column(String(200), nullable=True)

    shift: Mapped["Shift"] = relationship("Shift", back_populates="assignments")
    employee: Mapped["Employee"] = relationship("Employee")  # noqa: F821


class AttendanceRecord(Base):
    """A day's clock-in/clock-out for an employee."""

    __tablename__ = "attendance_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    work_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    clock_in: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    clock_out: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    worked_hours: Mapped[Numeric] = mapped_column(
        Numeric(6, 2), nullable=False, default=0
    )
    late_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_absent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    employee: Mapped["Employee"] = relationship("Employee")  # noqa: F821


class OvertimeRequest(Base):
    """A claim for overtime hours, approved by a manager and paid through payroll."""

    __tablename__ = "overtime_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    work_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    hours: Mapped[Numeric] = mapped_column(Numeric(6, 2), nullable=False, default=0)
    overtime_class: Mapped[str] = mapped_column(
        String(24), nullable=False, default=OvertimeClass.NORMAL.value
    )
    rate_multiplier: Mapped[Numeric] = mapped_column(
        Numeric(4, 2), nullable=False, default=0
    )
    hourly_rate: Mapped[Numeric] = mapped_column(
        Numeric(12, 4), nullable=False, default=0
    )
    amount: Mapped[Numeric] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=OvertimeStatus.PENDING.value, index=True
    )
    approver_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True
    )
    payroll_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("payroll_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    employee: Mapped["Employee"] = relationship(  # noqa: F821
        "Employee", foreign_keys=[employee_id]
    )
