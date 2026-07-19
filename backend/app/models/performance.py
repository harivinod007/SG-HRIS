"""Performance management models: cycles, goals, reviews and rankings."""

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


class CycleType(str, enum.Enum):
    """The three review types the specification requires."""

    CONFIRMATION = "CONFIRMATION"
    MID_YEAR = "MID_YEAR"
    YEAR_END = "YEAR_END"


class ReviewState(str, enum.Enum):
    """Review workflow states.

    Legal transitions are declared in :data:`ALLOWED_REVIEW_TRANSITIONS`; anything else is
    rejected with a 409 rather than being silently permitted.
    """

    DRAFT = "DRAFT"
    SELF_ASSESSED = "SELF_ASSESSED"
    MANAGER_REVIEWED = "MANAGER_REVIEWED"
    CALIBRATED = "CALIBRATED"
    FINALISED = "FINALISED"


#: The only permitted review state transitions. A FINALISED review is terminal.
ALLOWED_REVIEW_TRANSITIONS: dict[str, list[str]] = {
    ReviewState.DRAFT.value: [ReviewState.SELF_ASSESSED.value],
    ReviewState.SELF_ASSESSED.value: [ReviewState.MANAGER_REVIEWED.value],
    ReviewState.MANAGER_REVIEWED.value: [ReviewState.CALIBRATED.value],
    ReviewState.CALIBRATED.value: [ReviewState.FINALISED.value],
    ReviewState.FINALISED.value: [],
}

#: Rating scale labels, 1 (lowest) to 5 (highest).
RATING_LABELS: dict[int, str] = {
    1: "Below Expectations",
    2: "Partially Meets Expectations",
    3: "Meets Expectations",
    4: "Exceeds Expectations",
    5: "Outstanding",
}


class PerformanceCycle(Base):
    """A review cycle with an open/close window."""

    __tablename__ = "performance_cycles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    cycle_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    opens_on: Mapped[date] = mapped_column(Date, nullable=False)
    closes_on: Mapped[date] = mapped_column(Date, nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    goals: Mapped[list["Goal"]] = relationship("Goal", back_populates="cycle")
    reviews: Mapped[list["Review"]] = relationship("Review", back_populates="cycle")


class Goal(Base):
    """A weighted objective set for an employee within a cycle."""

    __tablename__ = "goals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    performance_cycle_id: Mapped[int] = mapped_column(
        ForeignKey("performance_cycles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    weightage: Mapped[Numeric] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=0,
        doc="Percentage; all goals must sum to 100.",
    )
    target: Mapped[str | None] = mapped_column(String(300), nullable=True)
    achievement: Mapped[str | None] = mapped_column(Text, nullable=True)
    self_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    manager_score: Mapped[int | None] = mapped_column(Integer, nullable=True)

    cycle: Mapped["PerformanceCycle"] = relationship(
        "PerformanceCycle", back_populates="goals"
    )


class Review(Base):
    """An employee's review within a cycle, carrying both assessment sections."""

    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    performance_cycle_id: Mapped[int] = mapped_column(
        ForeignKey("performance_cycles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reviewer_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True
    )
    state: Mapped[str] = mapped_column(
        String(24), nullable=False, default=ReviewState.DRAFT.value, index=True
    )

    self_comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    self_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    manager_comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    manager_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    calibration_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    final_rating: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    finalised_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    cycle: Mapped["PerformanceCycle"] = relationship(
        "PerformanceCycle", back_populates="reviews"
    )
    employee: Mapped["Employee"] = relationship(  # noqa: F821
        "Employee", foreign_keys=[employee_id]
    )
    reviewer: Mapped["Employee | None"] = relationship(  # noqa: F821
        "Employee", foreign_keys=[reviewer_id]
    )
    ratings: Mapped[list["ReviewRating"]] = relationship(
        "ReviewRating", back_populates="review", cascade="all, delete-orphan"
    )


class ReviewRating(Base):
    """A per-competency score within a review."""

    __tablename__ = "review_ratings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    review_id: Mapped[int] = mapped_column(
        ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False, index=True
    )
    competency: Mapped[str] = mapped_column(String(120), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)

    review: Mapped["Review"] = relationship("Review", back_populates="ratings")


class DepartmentRanking(Base):
    """A calibrated ranking position for an employee within a department and cycle."""

    __tablename__ = "department_rankings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    performance_cycle_id: Mapped[int] = mapped_column(
        ForeignKey("performance_cycles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False
    )
    rank_position: Mapped[int] = mapped_column(Integer, nullable=False)
    final_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    calibration_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
