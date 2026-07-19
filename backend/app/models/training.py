"""Learning and training models: courses, enrolments and completion records."""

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


class EnrolmentStatus(str, enum.Enum):
    """Where an employee is in a course."""

    ENROLLED = "ENROLLED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    WITHDRAWN = "WITHDRAWN"


class TrainingCourse(Base):
    """A course in the training catalogue.

    ``renewal_months`` drives the certification renewal reminders required by the
    specification (SFA certificates and similar).
    """

    __tablename__ = "training_courses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(160), nullable=True)
    category: Mapped[str] = mapped_column(String(60), nullable=False, default="General")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_hours: Mapped[Numeric] = mapped_column(
        Numeric(6, 2), nullable=False, default=0
    )
    cost: Mapped[Numeric] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    is_mandatory: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    renewal_months: Mapped[int | None] = mapped_column(
        Integer, nullable=True, doc="Null means the certification does not expire."
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    enrolments: Mapped[list["TrainingEnrolment"]] = relationship(
        "TrainingEnrolment", back_populates="course"
    )
    records: Mapped[list["TrainingRecord"]] = relationship(
        "TrainingRecord", back_populates="course"
    )


class TrainingEnrolment(Base):
    """An employee's enrolment in a course."""

    __tablename__ = "training_enrolments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    training_course_id: Mapped[int] = mapped_column(
        ForeignKey("training_courses.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    enrolled_on: Mapped[date] = mapped_column(Date, nullable=False)
    scheduled_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=EnrolmentStatus.ENROLLED.value, index=True
    )

    course: Mapped["TrainingCourse"] = relationship(
        "TrainingCourse", back_populates="enrolments"
    )
    employee: Mapped["Employee"] = relationship("Employee")  # noqa: F821


class TrainingRecord(Base):
    """A completed training event forming part of an employee's learning history."""

    __tablename__ = "training_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    training_course_id: Mapped[int] = mapped_column(
        ForeignKey("training_courses.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    completed_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    score: Mapped[Numeric | None] = mapped_column(Numeric(5, 2), nullable=True)
    result: Mapped[str] = mapped_column(String(24), nullable=False, default="PASS")
    certificate_no: Mapped[str | None] = mapped_column(String(80), nullable=True)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    course: Mapped["TrainingCourse"] = relationship(
        "TrainingCourse", back_populates="records"
    )
    employee: Mapped["Employee"] = relationship("Employee")  # noqa: F821
