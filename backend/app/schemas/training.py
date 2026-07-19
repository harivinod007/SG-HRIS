"""Learning and training schemas: courses, enrolments, records and analytics."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import MoneyCents


class TrainingCourseBase(BaseModel):
    """Fields common to course create and update."""

    code: str = Field(min_length=1, max_length=24)
    name: str = Field(min_length=1, max_length=200)
    provider: str | None = None
    category: str = Field(default="General", max_length=60)
    description: str | None = None
    duration_hours: float = Field(default=0, ge=0)
    cost: MoneyCents = 0
    is_mandatory: bool = False
    renewal_months: int | None = Field(
        default=None, gt=0, description="Null means the certification does not expire."
    )


class TrainingCourseCreate(TrainingCourseBase):
    """Payload for adding a course to the catalogue."""


class TrainingCourseUpdate(BaseModel):
    """Partial update for a course."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    provider: str | None = None
    category: str | None = None
    description: str | None = None
    duration_hours: float | None = Field(default=None, ge=0)
    cost: MoneyCents | None = None
    is_mandatory: bool | None = None
    renewal_months: int | None = Field(default=None, gt=0)
    is_active: bool | None = None


class TrainingCourseRead(TrainingCourseBase):
    """A course as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool


class TrainingEnrolmentCreate(BaseModel):
    """Payload for enrolling an active employee in a course."""

    employee_id: int
    training_course_id: int
    enrolled_on: date
    scheduled_on: date | None = None


class TrainingEnrolmentRead(BaseModel):
    """An enrolment as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    employee_name: str | None = None
    training_course_id: int
    course_name: str | None = None
    enrolled_on: date
    scheduled_on: date | None = None
    status: str


class EnrolmentCompleteRequest(BaseModel):
    """Payload for completing an enrolment and recording the training event."""

    completed_on: date
    score: float | None = Field(default=None, ge=0)
    result: str = Field(default="PASS", max_length=24)
    certificate_no: str | None = None


class TrainingRecordRead(BaseModel):
    """A completed training event as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    training_course_id: int
    course_name: str | None = None
    completed_on: date
    score: float | None = None
    result: str
    certificate_no: str | None = None
    expires_on: date | None = None
    created_at: datetime


class CertificationExpiringRead(BaseModel):
    """A training record whose certification is expiring within the queried window."""

    employee_id: int
    employee_name: str
    training_course_id: int
    course_name: str
    certificate_no: str | None = None
    expires_on: date
    days_to_expiry: int


class CourseCompletionStats(BaseModel):
    """Completion statistics for one course."""

    course_id: int
    course_name: str
    enrolled_count: int
    completed_count: int
    completion_rate: float


class MandatoryGapItem(BaseModel):
    """One active employee missing (or overdue for renewal of) a mandatory course."""

    employee_id: int
    employee_name: str
    course_id: int
    course_name: str
    reason: str


class TrainingSummary(BaseModel):
    """Dashboard-level training analytics."""

    total_courses: int
    mandatory_courses: int
    active_enrolments: int
    completions_last_30_days: int
    expiring_within_30_days: int
    mandatory_gaps: int
