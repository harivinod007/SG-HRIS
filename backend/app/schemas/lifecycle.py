"""Employee lifecycle schemas: checklist templates, cases, tasks, clearance and assets."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.lifecycle import AssetStatus, CaseType, OwningDepartment, TaskStatus
from app.schemas.common import MoneyCents


class LifecycleChecklistTemplateBase(BaseModel):
    """Fields common to checklist template create and update."""

    case_type: CaseType
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    owning_department: OwningDepartment
    due_day_offset: int = Field(default=0, description="Days from the case start date.")
    sort_order: int = 0
    is_active: bool = True


class LifecycleChecklistTemplateCreate(LifecycleChecklistTemplateBase):
    """Payload for creating a checklist template."""


class LifecycleChecklistTemplateUpdate(BaseModel):
    """Partial update for a checklist template."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    owning_department: OwningDepartment | None = None
    due_day_offset: int | None = None
    sort_order: int | None = None
    is_active: bool | None = None


class LifecycleChecklistTemplateRead(LifecycleChecklistTemplateBase):
    """A checklist template as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int


class LifecycleCaseCreate(BaseModel):
    """Payload for manually opening a lifecycle case.

    Employee creation and offer acceptance open onboarding cases automatically via
    ``app.services.lifecycle.open_onboarding_case``; this endpoint covers the manual path
    (for example re-opening an offboarding case) for HR users.
    """

    employee_id: int
    case_type: CaseType
    target_date: date | None = None
    notes: str | None = None


class LifecycleTaskRead(BaseModel):
    """A checklist task materialised onto a case."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    lifecycle_case_id: int
    title: str
    description: str | None = None
    owning_department: str
    assignee_id: int | None = None
    due_date: date | None = None
    status: str
    completed_at: datetime | None = None
    sort_order: int


class LifecycleTaskUpdate(BaseModel):
    """Partial update for a checklist task: status and/or assignee."""

    status: TaskStatus | None = None
    assignee_id: int | None = None


class LifecycleCaseRead(BaseModel):
    """A lifecycle case with its materialised tasks.

    ``is_empty`` is computed, not stored: it flags a case whose case type had zero active
    checklist templates at the time it was opened, which is a valid (never a failure) state.
    """

    id: int
    employee_id: int
    employee_name: str | None = None
    case_type: str
    status: str
    start_date: date
    target_date: date | None = None
    completed_at: datetime | None = None
    notes: str | None = None
    task_count: int
    is_empty: bool
    tasks: list[LifecycleTaskRead] = Field(default_factory=list)


class ClearanceDepartmentStatus(BaseModel):
    """One department's sign-off progress within an offboarding case."""

    department: str
    total: int
    cleared: int
    pending: int
    is_clear: bool


class ClearanceRead(BaseModel):
    """The clearance state of a lifecycle case."""

    case_id: int
    case_status: str
    is_clear: bool
    departments: list[ClearanceDepartmentStatus] = Field(default_factory=list)
    outstanding_items: list[str] = Field(default_factory=list)


class LifecycleSummary(BaseModel):
    """Dashboard-level aggregation across all lifecycle cases."""

    onboarding_open: int
    onboarding_in_progress: int
    offboarding_open: int
    offboarding_in_progress: int
    total_open_cases: int
    overdue_tasks: int
    cases_pending_clearance: int


class AssetBase(BaseModel):
    """Fields common to asset create and update."""

    asset_tag: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=160)
    category: str = Field(min_length=1, max_length=60)
    serial_no: str | None = None
    purchase_date: date | None = None
    purchase_cost: MoneyCents = 0
    notes: str | None = None


class AssetCreate(AssetBase):
    """Payload for registering a new asset."""


class AssetUpdate(BaseModel):
    """Partial update for an asset. Status changes go through issue/return instead."""

    name: str | None = Field(default=None, min_length=1, max_length=160)
    category: str | None = Field(default=None, min_length=1, max_length=60)
    serial_no: str | None = None
    purchase_date: date | None = None
    purchase_cost: MoneyCents | None = None
    notes: str | None = None
    status: AssetStatus | None = None


class AssetAssignmentRead(BaseModel):
    """One issue/return cycle of an asset."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_id: int
    employee_id: int
    employee_name: str | None = None
    issued_at: datetime
    due_return_date: date | None = None
    returned_at: datetime | None = None
    condition_on_issue: str | None = None
    condition_on_return: str | None = None


class AssetRead(AssetBase):
    """An asset as returned by the API, including its current assignment if issued."""

    id: int
    status: str
    current_assignment: AssetAssignmentRead | None = None


class AssetIssueRequest(BaseModel):
    """Payload for issuing an asset to an employee."""

    employee_id: int
    due_return_date: date | None = None
    condition_on_issue: str | None = None


class AssetReturnRequest(BaseModel):
    """Payload for returning an issued asset."""

    condition_on_return: str | None = None
