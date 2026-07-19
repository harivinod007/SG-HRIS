"""Workflow automation models: alert rules and notifications.

The four trigger types are exactly those named in the specification's Workflow Automation
requirement: probation confirmation, contract expiry, work pass expiry and certification
renewal.
"""

import enum
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class TriggerType(str, enum.Enum):
    """The events that raise an automated alert."""

    PROBATION_CONFIRMATION = "PROBATION_CONFIRMATION"
    CONTRACT_EXPIRY = "CONTRACT_EXPIRY"
    WORK_PASS_EXPIRY = "WORK_PASS_EXPIRY"
    CERTIFICATION_RENEWAL = "CERTIFICATION_RENEWAL"


class NotificationSeverity(str, enum.Enum):
    """How urgent a notification is.

    ``OVERDUE`` is used when the due date has already passed — such items are raised once
    and flagged, never silently dropped.
    """

    INFO = "INFO"
    DUE_SOON = "DUE_SOON"
    OVERDUE = "OVERDUE"


class AlertRule(Base):
    """A configurable rule that raises notifications ahead of a dated event."""

    __tablename__ = "alert_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    trigger_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    lead_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=30, doc="Zero means 'on the day'."
    )
    recipient_roles: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        default="HR_MANAGER",
        doc="Comma-separated role names.",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, index=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class Notification(Base):
    """A raised alert.

    The natural key ``(alert_rule_id, entity_type, entity_id, due_date)`` makes the sweep
    idempotent: re-running it never duplicates an existing notification.
    """

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alert_rule_id: Mapped[int | None] = mapped_column(
        ForeignKey("alert_rules.id", ondelete="CASCADE"), nullable=True, index=True
    )
    recipient_role: Mapped[str | None] = mapped_column(
        String(40), nullable=True, index=True
    )
    recipient_employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(
        String(16), nullable=False, default=NotificationSeverity.INFO.value
    )
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
