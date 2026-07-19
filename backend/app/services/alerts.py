"""Workflow automation: the alert-rule sweep and the consolidated at-risk feed.

Four trigger types drive every automated alert (see :class:`app.models.workflow.TriggerType`):
``PROBATION_CONFIRMATION`` (``Employee.probation_end_date``), ``CONTRACT_EXPIRY``
(``Employee.contract_end_date``), ``WORK_PASS_EXPIRY`` (``Employee.work_pass_expiry``) and
``CERTIFICATION_RENEWAL`` (``Certification.expires_on``).

The sweep is idempotent: a notification's natural key is
``(alert_rule_id, entity_type, entity_id, due_date, recipient_role)``, so re-running it never
duplicates an existing row. A date already in the past still raises exactly once, flagged
``OVERDUE`` rather than being silently dropped.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.employee import Certification, Employee, EmployeeStatus
from app.models.workflow import (
    AlertRule,
    Notification,
    NotificationSeverity,
    TriggerType,
)
from app.security import Role

logger = logging.getLogger(__name__)

#: Role used when a rule's configured recipients resolve to nothing usable.
FALLBACK_RECIPIENT_ROLE = Role.HR_MANAGER.value

#: Valid role values, used to sanitise ``AlertRule.recipient_roles``.
_VALID_ROLES = {role.value for role in Role}


@dataclass
class _Candidate:
    """One dated event a rule might raise a notification for."""

    trigger_type: TriggerType
    entity_type: str
    entity_id: int
    employee: Employee
    title: str
    due_date: date


class NotificationBatch(list):
    """The notifications created by a sweep.

    Behaves exactly like ``list[Notification]`` (satisfying callers that only care about the
    created rows) while also carrying the count of candidates that were skipped as duplicates,
    so ``POST /workflow/evaluate`` can report both numbers without re-scanning.
    """

    skipped_duplicates: int = 0


def _parse_recipient_roles(rule: AlertRule) -> list[str]:
    """Parse and validate an alert rule's comma-separated recipient roles.

    Args:
        rule: The alert rule.

    Returns:
        The valid role values configured on the rule. Falls back to
        :data:`FALLBACK_RECIPIENT_ROLE` — logging a warning — when none of the configured
        values are recognised roles.
    """
    configured = [part.strip() for part in (rule.recipient_roles or "").split(",")]
    valid = [role for role in configured if role in _VALID_ROLES]
    if not valid:
        logger.warning(
            "Alert rule %s (%s) has no recognised recipient roles in %r; "
            "falling back to %s",
            rule.id,
            rule.name,
            rule.recipient_roles,
            FALLBACK_RECIPIENT_ROLE,
        )
        return [FALLBACK_RECIPIENT_ROLE]
    return valid


def _active_employees(db: Session) -> list[Employee]:
    """Return every employee who is not INACTIVE.

    Args:
        db: The request database session.

    Returns:
        Active (non-``INACTIVE``) employees.
    """
    return list(
        db.scalars(
            select(Employee).where(Employee.status != EmployeeStatus.INACTIVE.value)
        )
    )


def _candidates_for_rule(db: Session, rule: AlertRule) -> list[_Candidate]:
    """Return every dated event this rule's trigger type currently matches.

    Args:
        db: The request database session.
        rule: The alert rule being evaluated.

    Returns:
        One candidate per matching entity, regardless of whether it falls in the rule's
        lead-time window yet — window filtering happens in the caller.
    """
    trigger = rule.trigger_type
    candidates: list[_Candidate] = []

    if trigger == TriggerType.PROBATION_CONFIRMATION.value:
        for employee in _active_employees(db):
            if employee.probation_end_date is not None:
                candidates.append(
                    _Candidate(
                        trigger_type=TriggerType.PROBATION_CONFIRMATION,
                        entity_type="Employee",
                        entity_id=employee.id,
                        employee=employee,
                        title=f"Probation confirmation due for {employee.full_name}",
                        due_date=employee.probation_end_date,
                    )
                )
    elif trigger == TriggerType.CONTRACT_EXPIRY.value:
        for employee in _active_employees(db):
            if employee.contract_end_date is not None:
                candidates.append(
                    _Candidate(
                        trigger_type=TriggerType.CONTRACT_EXPIRY,
                        entity_type="Employee",
                        entity_id=employee.id,
                        employee=employee,
                        title=f"Contract expiry for {employee.full_name}",
                        due_date=employee.contract_end_date,
                    )
                )
    elif trigger == TriggerType.WORK_PASS_EXPIRY.value:
        for employee in _active_employees(db):
            if employee.work_pass_expiry is not None:
                candidates.append(
                    _Candidate(
                        trigger_type=TriggerType.WORK_PASS_EXPIRY,
                        entity_type="Employee",
                        entity_id=employee.id,
                        employee=employee,
                        title=f"Work pass expiry for {employee.full_name}",
                        due_date=employee.work_pass_expiry,
                    )
                )
    elif trigger == TriggerType.CERTIFICATION_RENEWAL.value:
        rows = db.execute(
            select(Certification, Employee)
            .join(Employee, Certification.employee_id == Employee.id)
            .where(
                Certification.expires_on.is_not(None),
                Employee.status != EmployeeStatus.INACTIVE.value,
            )
        ).all()
        for certification, employee in rows:
            candidates.append(
                _Candidate(
                    trigger_type=TriggerType.CERTIFICATION_RENEWAL,
                    entity_type="Certification",
                    entity_id=certification.id,
                    employee=employee,
                    title=f"{certification.certification_name} renewal for {employee.full_name}",
                    due_date=certification.expires_on,
                )
            )
    else:  # pragma: no cover - defensive, TriggerType is exhaustive
        logger.warning("Unknown trigger type %r on alert rule %s", trigger, rule.id)

    return candidates


def _severity_for(due_date: date, as_of: date) -> NotificationSeverity:
    """Classify a due date's urgency relative to the sweep date.

    Args:
        due_date: The event's due date.
        as_of: The date the sweep is running as.

    Returns:
        ``OVERDUE`` when the due date has already passed, ``DUE_SOON`` otherwise.
    """
    return (
        NotificationSeverity.OVERDUE
        if due_date < as_of
        else NotificationSeverity.DUE_SOON
    )


def evaluate_rules(db: Session, as_of: date) -> NotificationBatch:
    """Run the alert-rule sweep, creating any notifications now due.

    Every active :class:`AlertRule` is evaluated against its trigger type's candidates. A
    candidate enters a rule's window once ``as_of >= due_date - lead_days`` (so ``lead_days=0``
    only fires on the day itself, and a date already in the past always qualifies). Existing
    notifications are matched on ``(alert_rule_id, entity_type, entity_id, due_date,
    recipient_role)`` so re-running the sweep never creates duplicates. Inactive rules are
    skipped entirely — they raise nothing.

    Args:
        db: The request database session. Newly created notifications are added and flushed,
            but not committed — the caller commits.
        as_of: The date to evaluate the sweep as.

    Returns:
        The newly created notifications, as a :class:`NotificationBatch` that also carries
        ``skipped_duplicates``.
    """
    batch = NotificationBatch()
    skipped = 0

    rules = list(db.scalars(select(AlertRule).where(AlertRule.is_active.is_(True))))
    for rule in rules:
        window_start_cutoff = timedelta(days=rule.lead_days)
        recipient_roles = _parse_recipient_roles(rule)

        for candidate in _candidates_for_rule(db, rule):
            if as_of < candidate.due_date - window_start_cutoff:
                continue  # not yet in this rule's lead-time window

            severity = _severity_for(candidate.due_date, as_of)

            for recipient_role in recipient_roles:
                exists = db.scalar(
                    select(Notification.id).where(
                        Notification.alert_rule_id == rule.id,
                        Notification.entity_type == candidate.entity_type,
                        Notification.entity_id == candidate.entity_id,
                        Notification.due_date == candidate.due_date,
                        Notification.recipient_role == recipient_role,
                    )
                )
                if exists is not None:
                    skipped += 1
                    continue

                notification = Notification(
                    alert_rule_id=rule.id,
                    recipient_role=recipient_role,
                    entity_type=candidate.entity_type,
                    entity_id=candidate.entity_id,
                    title=candidate.title,
                    message=(
                        f"{candidate.title} on {candidate.due_date.isoformat()} "
                        f"(rule: {rule.name})"
                    ),
                    severity=severity.value,
                    due_date=candidate.due_date,
                )
                db.add(notification)
                batch.append(notification)

    if batch:
        db.flush()
    batch.skipped_duplicates = skipped
    return batch


@dataclass
class AtRiskItem:
    """One row in the consolidated at-risk feed, independent of any configured alert rule."""

    trigger_type: TriggerType
    entity_type: str
    entity_id: int
    employee_id: int
    employee_name: str
    title: str
    due_date: date
    days_remaining: int
    severity: NotificationSeverity


#: The four trigger types scanned by :func:`upcoming_items`, independent of configured rules.
_ALL_TRIGGER_TYPES = (
    TriggerType.PROBATION_CONFIRMATION,
    TriggerType.CONTRACT_EXPIRY,
    TriggerType.WORK_PASS_EXPIRY,
    TriggerType.CERTIFICATION_RENEWAL,
)


def upcoming_items(db: Session, as_of: date, horizon_days: int) -> list[AtRiskItem]:
    """Return the consolidated at-risk list for the dashboard, across all four trigger types.

    Unlike :func:`evaluate_rules`, this ignores configured :class:`AlertRule` lead times and
    simply returns every dated event (overdue or within ``horizon_days``) regardless of
    whether any rule is configured to alert on it — it is the raw "what's coming up" feed.

    Args:
        db: The request database session.
        as_of: The reference date.
        horizon_days: How many days ahead to include. Overdue items are always included.

    Returns:
        At-risk items sorted by due date, soonest (or most overdue) first.
    """
    horizon_end = as_of + timedelta(days=horizon_days)
    items: list[AtRiskItem] = []

    # A synthetic, always-active, zero-lead rule surfaces every candidate; we only reuse the
    # candidate-gathering logic here, not any real AlertRule row.
    synthetic_rule = AlertRule(
        id=None, name="__upcoming__", lead_days=0, is_active=True
    )

    for trigger_type in _ALL_TRIGGER_TYPES:
        synthetic_rule.trigger_type = trigger_type.value
        for candidate in _candidates_for_rule(db, synthetic_rule):
            if candidate.due_date > horizon_end:
                continue
            items.append(
                AtRiskItem(
                    trigger_type=candidate.trigger_type,
                    entity_type=candidate.entity_type,
                    entity_id=candidate.entity_id,
                    employee_id=candidate.employee.id,
                    employee_name=candidate.employee.full_name,
                    title=candidate.title,
                    due_date=candidate.due_date,
                    days_remaining=(candidate.due_date - as_of).days,
                    severity=_severity_for(candidate.due_date, as_of),
                )
            )

    items.sort(key=lambda item: item.due_date)
    return items
