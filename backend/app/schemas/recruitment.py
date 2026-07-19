"""Recruitment schemas: requisitions, vacancies, candidates, interviews and offers."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.recruitment import ApplicationStage
from app.schemas.common import MoneyCents


class ManpowerRequisitionBase(BaseModel):
    """Fields common to requisition create and update."""

    department_id: int
    job_title: str = Field(min_length=1, max_length=120)
    headcount: int = Field(default=1, ge=1)
    employment_type: str = Field(min_length=1, max_length=24)
    justification: str = Field(min_length=1)
    budget_min: MoneyCents = 0
    budget_max: MoneyCents = 0


class ManpowerRequisitionCreate(ManpowerRequisitionBase):
    """Payload for raising a manpower requisition."""


class ManpowerRequisitionUpdate(BaseModel):
    """Partial update for a requisition. Status changes go through approve/reject."""

    job_title: str | None = Field(default=None, min_length=1, max_length=120)
    headcount: int | None = Field(default=None, ge=1)
    employment_type: str | None = None
    justification: str | None = None
    budget_min: MoneyCents | None = None
    budget_max: MoneyCents | None = None


class ManpowerRequisitionRead(BaseModel):
    """A manpower requisition as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    reference: str
    department_id: int
    department_name: str | None = None
    job_title: str
    headcount: int
    employment_type: str
    justification: str
    budget_min: MoneyCents
    budget_max: MoneyCents
    status: str
    raised_by_id: int | None = None
    approved_by_id: int | None = None
    created_at: datetime


class RequisitionRejectRequest(BaseModel):
    """Payload for rejecting a requisition."""

    reason: str = Field(min_length=1)


class VacancyBase(BaseModel):
    """Fields common to vacancy create and update."""

    manpower_requisition_id: int
    title: str = Field(min_length=1, max_length=160)
    location: str = Field(default="Singapore", max_length=120)
    description: str = Field(min_length=1)
    requirements: str | None = None
    closes_on: date | None = None


class VacancyCreate(VacancyBase):
    """Payload for creating a vacancy against an OPEN requisition."""


class VacancyUpdate(BaseModel):
    """Partial update for a vacancy."""

    title: str | None = Field(default=None, min_length=1, max_length=160)
    location: str | None = None
    description: str | None = None
    requirements: str | None = None
    closes_on: date | None = None


class VacancyRead(BaseModel):
    """A vacancy as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    manpower_requisition_id: int
    title: str
    location: str
    description: str
    requirements: str | None = None
    status: str
    published_on: date | None = None
    closes_on: date | None = None


class CandidateBase(BaseModel):
    """Fields common to candidate create and update."""

    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    email: EmailStr
    phone: str | None = None
    current_employer: str | None = None
    years_experience: int = Field(default=0, ge=0)
    resume_reference: str | None = None
    notes: str | None = None


class CandidateCreate(CandidateBase):
    """Payload for registering a candidate. Email is the dedupe key."""


class CandidateUpdate(BaseModel):
    """Partial update for a candidate."""

    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    phone: str | None = None
    current_employer: str | None = None
    years_experience: int | None = Field(default=None, ge=0)
    resume_reference: str | None = None
    notes: str | None = None


class CandidateRead(BaseModel):
    """A candidate as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    last_name: str
    full_name: str
    email: str
    phone: str | None = None
    current_employer: str | None = None
    years_experience: int
    resume_reference: str | None = None
    notes: str | None = None
    created_at: datetime


class ApplicationCreate(BaseModel):
    """Payload for registering a candidate's application to a vacancy."""

    candidate_id: int
    vacancy_id: int
    applied_on: date
    notes: str | None = None


class ApplicationStageUpdate(BaseModel):
    """Payload for moving an application to a new pipeline stage."""

    stage: ApplicationStage
    notes: str | None = None


class ApplicationRead(BaseModel):
    """An application as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    candidate_id: int
    candidate_name: str | None = None
    vacancy_id: int
    vacancy_title: str | None = None
    stage: str
    applied_on: date
    notes: str | None = None


class InterviewCreate(BaseModel):
    """Payload for scheduling an interview. ``scheduled_at`` must be in the future."""

    application_id: int
    scheduled_at: datetime
    duration_minutes: int = Field(default=60, ge=1)
    mode: str = Field(default="IN_PERSON", max_length=24)
    location: str | None = None
    round_number: int = Field(default=1, ge=1)
    panel_member_ids: str | None = Field(
        default=None,
        max_length=200,
        description="Comma-separated employee ids on the panel.",
    )


class InterviewUpdate(BaseModel):
    """Partial update for an interview: rescheduling or status change."""

    scheduled_at: datetime | None = None
    duration_minutes: int | None = Field(default=None, ge=1)
    mode: str | None = None
    location: str | None = None
    status: str | None = None
    panel_member_ids: str | None = None


class InterviewRead(BaseModel):
    """An interview as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    scheduled_at: datetime
    duration_minutes: int
    mode: str
    location: str | None = None
    round_number: int
    panel_member_ids: str | None = None
    status: str


class InterviewEvaluationCreate(BaseModel):
    """Payload for a panel member's scored evaluation of an interview."""

    evaluator_id: int | None = None
    technical_score: int = Field(ge=0, le=10)
    communication_score: int = Field(ge=0, le=10)
    culture_fit_score: int = Field(ge=0, le=10)
    overall_score: int = Field(ge=0, le=10)
    recommendation: str = Field(default="HOLD", max_length=24)
    comments: str | None = None


class InterviewEvaluationRead(InterviewEvaluationCreate):
    """An interview evaluation as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    interview_id: int


class OfferCreate(BaseModel):
    """Payload for drafting an offer against an application."""

    application_id: int
    job_title: str = Field(min_length=1, max_length=120)
    department_id: int | None = None
    offered_salary: MoneyCents = 0
    employment_type: str = Field(min_length=1, max_length=24)
    proposed_start_date: date
    notes: str | None = None


class OfferUpdate(BaseModel):
    """Partial update for an offer while it remains in DRAFT."""

    job_title: str | None = Field(default=None, min_length=1, max_length=120)
    department_id: int | None = None
    offered_salary: MoneyCents | None = None
    employment_type: str | None = None
    proposed_start_date: date | None = None
    notes: str | None = None


class OfferRead(BaseModel):
    """An offer as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    job_title: str
    department_id: int | None = None
    offered_salary: MoneyCents
    employment_type: str
    proposed_start_date: date
    status: str
    sent_at: datetime | None = None
    responded_at: datetime | None = None
    created_employee_id: int | None = None
    notes: str | None = None


class OfferAcceptResult(BaseModel):
    """The result of accepting an offer: the offer, the new employee and their case."""

    offer: OfferRead
    employee_id: int
    lifecycle_case_id: int
