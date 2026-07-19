"""Leave management models: types, entitlements, requests and balances."""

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


class LeaveRequestStatus(str, enum.Enum):
    """Leave request lifecycle."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class LeaveType(Base):
    """A category of leave with its default entitlement."""

    __tablename__ = "leave_types"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    default_days_per_year: Mapped[Numeric] = mapped_column(
        Numeric(5, 1), nullable=False, default=0
    )
    requires_attachment: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    is_paid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    entitlements: Mapped[list["LeaveEntitlement"]] = relationship(
        "LeaveEntitlement", back_populates="leave_type"
    )
    requests: Mapped[list["LeaveRequest"]] = relationship(
        "LeaveRequest", back_populates="leave_type"
    )


class LeaveEntitlement(Base):
    """An employee's entitlement to one leave type for one year."""

    __tablename__ = "leave_entitlements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    leave_type_id: Mapped[int] = mapped_column(
        ForeignKey("leave_types.id", ondelete="RESTRICT"), nullable=False
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    entitled_days: Mapped[Numeric] = mapped_column(
        Numeric(5, 1), nullable=False, default=0
    )
    carried_forward_days: Mapped[Numeric] = mapped_column(
        Numeric(5, 1), nullable=False, default=0
    )

    leave_type: Mapped["LeaveType"] = relationship(
        "LeaveType", back_populates="entitlements"
    )


class LeaveRequest(Base):
    """A leave application and its approval outcome."""

    __tablename__ = "leave_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    leave_type_id: Mapped[int] = mapped_column(
        ForeignKey("leave_types.id", ondelete="RESTRICT"), nullable=False
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_half_day: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    days_requested: Mapped[Numeric] = mapped_column(
        Numeric(5, 1), nullable=False, default=0
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=LeaveRequestStatus.PENDING.value, index=True
    )
    approver_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True
    )
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    leave_type: Mapped["LeaveType"] = relationship(
        "LeaveType", back_populates="requests"
    )
    employee: Mapped["Employee"] = relationship(  # noqa: F821
        "Employee", foreign_keys=[employee_id]
    )
    approver: Mapped["Employee | None"] = relationship(  # noqa: F821
        "Employee", foreign_keys=[approver_id]
    )


class LeaveBalance(Base):
    """A materialised leave balance, refreshed on each approval."""

    __tablename__ = "leave_balances"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    leave_type_id: Mapped[int] = mapped_column(
        ForeignKey("leave_types.id", ondelete="RESTRICT"), nullable=False
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    entitled_days: Mapped[Numeric] = mapped_column(
        Numeric(5, 1), nullable=False, default=0
    )
    taken_days: Mapped[Numeric] = mapped_column(
        Numeric(5, 1), nullable=False, default=0
    )
    pending_days: Mapped[Numeric] = mapped_column(
        Numeric(5, 1), nullable=False, default=0
    )

    leave_type: Mapped["LeaveType"] = relationship("LeaveType")
