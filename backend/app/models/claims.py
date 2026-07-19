"""Claims and benefits models."""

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


class ClaimStatus(str, enum.Enum):
    """Claim lifecycle."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    PAID = "PAID"


class ClaimType(Base):
    """A claimable expense category with its cap."""

    __tablename__ = "claim_types"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    annual_cap: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0, doc="Zero means no cap."
    )
    requires_receipt: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    claims: Mapped[list["Claim"]] = relationship("Claim", back_populates="claim_type")


class Claim(Base):
    """An expense claim submitted by an employee."""

    __tablename__ = "claims"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    claim_type_id: Mapped[int] = mapped_column(
        ForeignKey("claim_types.id", ondelete="RESTRICT"), nullable=False
    )
    claim_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    amount: Mapped[Numeric] = mapped_column(Numeric(12, 2), nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    receipt_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=ClaimStatus.PENDING.value, index=True
    )
    approver_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True
    )
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    claim_type: Mapped["ClaimType"] = relationship("ClaimType", back_populates="claims")
    employee: Mapped["Employee"] = relationship(  # noqa: F821
        "Employee", foreign_keys=[employee_id]
    )
    approver: Mapped["Employee | None"] = relationship(  # noqa: F821
        "Employee", foreign_keys=[approver_id]
    )


class BenefitPlan(Base):
    """A benefit plan employees may enrol in."""

    __tablename__ = "benefit_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    provider: Mapped[str | None] = mapped_column(String(120), nullable=True)
    coverage_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    annual_value: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    employee_contribution: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    enrolments: Mapped[list["BenefitEnrolment"]] = relationship(
        "BenefitEnrolment", back_populates="plan"
    )


class BenefitEnrolment(Base):
    """An employee's enrolment in a benefit plan."""

    __tablename__ = "benefit_enrolments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    benefit_plan_id: Mapped[int] = mapped_column(
        ForeignKey("benefit_plans.id", ondelete="RESTRICT"), nullable=False
    )
    enrolled_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    plan: Mapped["BenefitPlan"] = relationship(
        "BenefitPlan", back_populates="enrolments"
    )
