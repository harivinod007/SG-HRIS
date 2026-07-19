"""Employee lifecycle models: onboarding, offboarding, clearance and assets."""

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


class CaseType(str, enum.Enum):
    """Which lifecycle process a case represents."""

    ONBOARDING = "ONBOARDING"
    OFFBOARDING = "OFFBOARDING"


class CaseStatus(str, enum.Enum):
    """Lifecycle case status."""

    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class TaskStatus(str, enum.Enum):
    """Status of an individual checklist task."""

    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    DONE = "DONE"
    BLOCKED = "BLOCKED"


class OwningDepartment(str, enum.Enum):
    """Departments that own checklist items, per the multi-department requirement."""

    IT = "IT"
    HR = "HR"
    FINANCE = "FINANCE"
    FACILITIES = "FACILITIES"
    MANAGER = "MANAGER"


class AssetStatus(str, enum.Enum):
    """Where an asset currently sits."""

    AVAILABLE = "AVAILABLE"
    ISSUED = "ISSUED"
    RETIRED = "RETIRED"
    LOST = "LOST"


class LifecycleChecklistTemplate(Base):
    """A reusable checklist item for a case type."""

    __tablename__ = "lifecycle_checklist_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    case_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    owning_department: Mapped[str] = mapped_column(String(24), nullable=False)
    due_day_offset: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, doc="Days from the case start date."
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class LifecycleCase(Base):
    """An onboarding or offboarding case for one employee."""

    __tablename__ = "lifecycle_cases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    case_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=CaseStatus.OPEN.value, index=True
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    employee: Mapped["Employee"] = relationship("Employee")  # noqa: F821
    tasks: Mapped[list["LifecycleTask"]] = relationship(
        "LifecycleTask", back_populates="case", cascade="all, delete-orphan"
    )
    clearance_items: Mapped[list["ExitClearanceItem"]] = relationship(
        "ExitClearanceItem", back_populates="case", cascade="all, delete-orphan"
    )


class LifecycleTask(Base):
    """A checklist task materialised from a template onto a case."""

    __tablename__ = "lifecycle_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lifecycle_case_id: Mapped[int] = mapped_column(
        ForeignKey("lifecycle_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    owning_department: Mapped[str] = mapped_column(
        String(24), nullable=False, index=True
    )
    assignee_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True
    )
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=TaskStatus.PENDING.value, index=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    case: Mapped["LifecycleCase"] = relationship(
        "LifecycleCase", back_populates="tasks"
    )


class ExitClearanceItem(Base):
    """A departmental sign-off required before an offboarding case may close."""

    __tablename__ = "exit_clearance_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lifecycle_case_id: Mapped[int] = mapped_column(
        ForeignKey("lifecycle_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    department: Mapped[str] = mapped_column(String(24), nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    is_cleared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cleared_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True
    )
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    case: Mapped["LifecycleCase"] = relationship(
        "LifecycleCase", back_populates="clearance_items"
    )


class Asset(Base):
    """A company asset that may be issued to an employee."""

    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    asset_tag: Mapped[str] = mapped_column(
        String(40), unique=True, nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    serial_no: Mapped[str | None] = mapped_column(String(80), nullable=True)
    purchase_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    purchase_cost: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=AssetStatus.AVAILABLE.value, index=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    assignments: Mapped[list["AssetAssignment"]] = relationship(
        "AssetAssignment", back_populates="asset", cascade="all, delete-orphan"
    )


class AssetAssignment(Base):
    """The issue and return of an asset to an employee.

    An assignment with ``returned_at`` still null is an outstanding item that blocks
    offboarding closure.
    """

    __tablename__ = "asset_assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    asset_id: Mapped[int] = mapped_column(
        ForeignKey("assets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    issued_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    due_return_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    returned_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, index=True
    )
    condition_on_issue: Mapped[str | None] = mapped_column(String(120), nullable=True)
    condition_on_return: Mapped[str | None] = mapped_column(String(120), nullable=True)

    asset: Mapped["Asset"] = relationship("Asset", back_populates="assignments")
    employee: Mapped["Employee"] = relationship("Employee")  # noqa: F821
