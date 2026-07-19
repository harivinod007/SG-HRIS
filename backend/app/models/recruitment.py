"""Recruitment models: requisitions, vacancies, candidates, interviews and offers."""

import enum
from datetime import date, datetime, timezone

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class RequisitionStatus(str, enum.Enum):
    """Manpower requisition approval chain. Only OPEN requisitions may spawn a vacancy."""

    RAISED = "RAISED"
    MANAGER_APPROVED = "MANAGER_APPROVED"
    HR_APPROVED = "HR_APPROVED"
    OPEN = "OPEN"
    REJECTED = "REJECTED"
    CLOSED = "CLOSED"


class VacancyStatus(str, enum.Enum):
    """Whether a vacancy is visible to candidates."""

    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    CLOSED = "CLOSED"


class ApplicationStage(str, enum.Enum):
    """Candidate pipeline stages."""

    APPLIED = "APPLIED"
    SHORTLISTED = "SHORTLISTED"
    INTERVIEW = "INTERVIEW"
    OFFER = "OFFER"
    HIRED = "HIRED"
    REJECTED = "REJECTED"


class OfferStatus(str, enum.Enum):
    """Offer lifecycle. Acceptance converts the candidate into an employee."""

    DRAFT = "DRAFT"
    SENT = "SENT"
    ACCEPTED = "ACCEPTED"
    DECLINED = "DECLINED"
    WITHDRAWN = "WITHDRAWN"


class ManpowerRequisition(Base):
    """A request to recruit, moving through a two-stage approval chain."""

    __tablename__ = "manpower_requisitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reference: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    job_title: Mapped[str] = mapped_column(String(120), nullable=False)
    headcount: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    employment_type: Mapped[str] = mapped_column(String(24), nullable=False)
    justification: Mapped[str] = mapped_column(Text, nullable=False)
    budget_min: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    budget_max: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=RequisitionStatus.RAISED.value, index=True
    )
    raised_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True
    )
    approved_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    vacancies: Mapped[list["Vacancy"]] = relationship(
        "Vacancy", back_populates="requisition"
    )


class Vacancy(Base):
    """A published or draft job posting against an approved requisition."""

    __tablename__ = "vacancies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    manpower_requisition_id: Mapped[int] = mapped_column(
        ForeignKey("manpower_requisitions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    location: Mapped[str] = mapped_column(
        String(120), nullable=False, default="Singapore"
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    requirements: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=VacancyStatus.DRAFT.value, index=True
    )
    published_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    closes_on: Mapped[date | None] = mapped_column(Date, nullable=True)

    requisition: Mapped["ManpowerRequisition"] = relationship(
        "ManpowerRequisition", back_populates="vacancies"
    )
    applications: Mapped[list["Application"]] = relationship(
        "Application", back_populates="vacancy"
    )


class Candidate(Base):
    """A person in the candidate database. Email is the natural dedupe key."""

    __tablename__ = "candidates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    first_name: Mapped[str] = mapped_column(String(80), nullable=False)
    last_name: Mapped[str] = mapped_column(String(80), nullable=False)
    email: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False, index=True
    )
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    current_employer: Mapped[str | None] = mapped_column(String(160), nullable=True)
    years_experience: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    resume_reference: Mapped[str | None] = mapped_column(String(300), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    applications: Mapped[list["Application"]] = relationship(
        "Application", back_populates="candidate"
    )

    @property
    def full_name(self) -> str:
        """Return the candidate's display name."""
        return f"{self.first_name} {self.last_name}"


class Application(Base):
    """A candidate's application to a vacancy, tracked through the pipeline."""

    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    candidate_id: Mapped[int] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    vacancy_id: Mapped[int] = mapped_column(
        ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage: Mapped[str] = mapped_column(
        String(24), nullable=False, default=ApplicationStage.APPLIED.value, index=True
    )
    applied_on: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    candidate: Mapped["Candidate"] = relationship(
        "Candidate", back_populates="applications"
    )
    vacancy: Mapped["Vacancy"] = relationship("Vacancy", back_populates="applications")
    interviews: Mapped[list["Interview"]] = relationship(
        "Interview", back_populates="application", cascade="all, delete-orphan"
    )
    offers: Mapped[list["Offer"]] = relationship(
        "Offer", back_populates="application", cascade="all, delete-orphan"
    )


class Interview(Base):
    """A scheduled interview with a panel."""

    __tablename__ = "interviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scheduled_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    mode: Mapped[str] = mapped_column(String(24), nullable=False, default="IN_PERSON")
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    round_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    panel_member_ids: Mapped[str | None] = mapped_column(
        String(200), nullable=True, doc="Comma-separated employee ids on the panel."
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="SCHEDULED")

    application: Mapped["Application"] = relationship(
        "Application", back_populates="interviews"
    )
    evaluations: Mapped[list["InterviewEvaluation"]] = relationship(
        "InterviewEvaluation", back_populates="interview", cascade="all, delete-orphan"
    )


class InterviewEvaluation(Base):
    """A panel member's scored evaluation of an interview."""

    __tablename__ = "interview_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    interview_id: Mapped[int] = mapped_column(
        ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evaluator_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True
    )
    technical_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    communication_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    culture_fit_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    overall_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    recommendation: Mapped[str] = mapped_column(
        String(24), nullable=False, default="HOLD"
    )
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)

    interview: Mapped["Interview"] = relationship(
        "Interview", back_populates="evaluations"
    )


class Offer(Base):
    """An employment offer. Acceptance creates the employee and fires onboarding."""

    __tablename__ = "offers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_title: Mapped[str] = mapped_column(String(120), nullable=False)
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=True
    )
    offered_salary: Mapped[Numeric] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    employment_type: Mapped[str] = mapped_column(String(24), nullable=False)
    proposed_start_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=OfferStatus.DRAFT.value, index=True
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    application: Mapped["Application"] = relationship(
        "Application", back_populates="offers"
    )
