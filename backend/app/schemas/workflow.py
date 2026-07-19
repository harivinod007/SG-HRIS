"""Workflow automation schemas: alert rules, notifications and the at-risk dashboard feed."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.workflow import NotificationSeverity, TriggerType


class AlertRuleBase(BaseModel):
    """Fields common to alert rule create and update."""

    name: str = Field(min_length=1, max_length=160)
    trigger_type: TriggerType
    lead_days: int = Field(default=30, ge=0, description="0 means 'on the day'.")
    recipient_roles: str = Field(
        default="HR_MANAGER",
        min_length=1,
        max_length=200,
        description="Comma-separated roles.",
    )
    is_active: bool = True
    description: str | None = None


class AlertRuleCreate(AlertRuleBase):
    """Payload for creating an alert rule."""


class AlertRuleUpdate(BaseModel):
    """Partial update for an alert rule. Every field is optional."""

    name: str | None = Field(default=None, min_length=1, max_length=160)
    trigger_type: TriggerType | None = None
    lead_days: int | None = Field(default=None, ge=0)
    recipient_roles: str | None = Field(default=None, min_length=1, max_length=200)
    is_active: bool | None = None
    description: str | None = None


class AlertRuleRead(AlertRuleBase):
    """An alert rule as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int


class NotificationRead(BaseModel):
    """A raised notification as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    alert_rule_id: int | None = None
    recipient_role: str | None = None
    recipient_employee_id: int | None = None
    entity_type: str
    entity_id: int
    title: str
    message: str
    severity: str
    due_date: date | None = None
    is_read: bool
    created_at: datetime


class EvaluateResult(BaseModel):
    """The outcome of running the alert-rule sweep."""

    created: int
    skipped_duplicates: int
    notifications: list[NotificationRead] = Field(default_factory=list)


class UpcomingItem(BaseModel):
    """One entry in the consolidated at-risk list, independent of any alert rule."""

    trigger_type: TriggerType
    entity_type: str
    entity_id: int
    employee_id: int
    employee_name: str
    title: str
    due_date: date
    days_remaining: int
    severity: NotificationSeverity


class WorkflowSummary(BaseModel):
    """Counts backing the WorkflowAlerts page header."""

    unread_notifications: int
    overdue_items: int
    due_soon_items: int
    active_rules: int
