"""Performance management request/response schemas.

Weightage and ratings are not monetary values, so they are plain ``Decimal``/``int``
fields rather than :data:`app.schemas.common.MoneyCents`.
"""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.performance import CycleType


class PerformanceCycleBase(BaseModel):
    """Fields common to performance cycle create and read."""

    name: str = Field(min_length=1, max_length=120)
    cycle_type: CycleType
    year: int = Field(ge=2000, le=2100)
    opens_on: date
    closes_on: date
    is_open: bool = True

    @model_validator(mode="after")
    def _validate_window(self) -> "PerformanceCycleBase":
        """Reject a window whose close date precedes its open date.

        Returns:
            The validated model.

        Raises:
            ValueError: Naming both dates when the window is inverted.
        """
        if self.closes_on < self.opens_on:
            raise ValueError(
                f"closes_on {self.closes_on.isoformat()} is before opens_on "
                f"{self.opens_on.isoformat()}"
            )
        return self


class PerformanceCycleCreate(PerformanceCycleBase):
    """Payload for creating a performance cycle."""


class PerformanceCycleUpdate(BaseModel):
    """Partial update for a performance cycle. Every field is optional."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    opens_on: date | None = None
    closes_on: date | None = None
    is_open: bool | None = None


class PerformanceCycleRead(BaseModel):
    """A performance cycle as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    cycle_type: str
    year: int
    opens_on: date
    closes_on: date
    is_open: bool


class GoalCreate(BaseModel):
    """Payload for setting a goal within a cycle."""

    employee_id: int
    performance_cycle_id: int
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    weightage: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    target: str | None = None


class GoalUpdate(BaseModel):
    """Partial update for a goal. Every field is optional."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    weightage: Decimal | None = Field(default=None, ge=0, le=100)
    target: str | None = None
    achievement: str | None = None
    self_score: int | None = Field(default=None, ge=1, le=5)
    manager_score: int | None = Field(default=None, ge=1, le=5)


class GoalRead(BaseModel):
    """A goal as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    performance_cycle_id: int
    title: str
    description: str | None = None
    weightage: Decimal
    target: str | None = None
    achievement: str | None = None
    self_score: int | None = None
    manager_score: int | None = None


class ReviewRatingRead(BaseModel):
    """A per-competency score within a review."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    competency: str
    score: int
    comments: str | None = None


class ReviewCreate(BaseModel):
    """Payload for opening a review within a cycle."""

    employee_id: int
    performance_cycle_id: int
    reviewer_id: int | None = None


class ReviewUpdate(BaseModel):
    """Partial update for a review. Field-level write access is role-scoped by the router."""

    self_comments: str | None = None
    self_rating: int | None = Field(default=None, ge=1, le=5)
    manager_comments: str | None = None
    manager_rating: int | None = Field(default=None, ge=1, le=5)
    calibration_notes: str | None = None
    final_rating: int | None = Field(default=None, ge=1, le=5)


class ReviewTransitionRequest(BaseModel):
    """Payload for advancing a review's workflow state."""

    to_state: str


class ReviewRead(BaseModel):
    """A review as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    employee_name: str
    performance_cycle_id: int
    cycle_name: str
    reviewer_id: int | None = None
    reviewer_name: str | None = None
    state: str
    self_comments: str | None = None
    self_rating: int | None = None
    manager_comments: str | None = None
    manager_rating: int | None = None
    calibration_notes: str | None = None
    final_rating: int | None = None
    final_rating_label: str | None = None
    created_at: datetime
    finalised_at: datetime | None = None
    ratings: list[ReviewRatingRead] = Field(default_factory=list)


class RankingEntry(BaseModel):
    """One employee's position within a department ranking."""

    rank_position: int
    employee_id: int
    employee_name: str
    final_rating: int | None = None
    final_rating_label: str | None = None


class RankingResponse(BaseModel):
    """A department's ranked, finalised reviews for one cycle.

    ``rankings`` and ``distribution`` are both empty — never an error — when no employee
    in the department has a rated, finalised review for the cycle.
    """

    department_id: int
    cycle_id: int
    rankings: list[RankingEntry]
    distribution: dict[int, int]


class ReviewHistoryEntry(BaseModel):
    """One finalised review in an employee's history."""

    review_id: int
    performance_cycle_id: int
    cycle_name: str
    cycle_type: str
    year: int
    final_rating: int | None = None
    final_rating_label: str | None = None
    finalised_at: datetime | None = None
