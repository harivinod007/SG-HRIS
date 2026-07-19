"""Workflow automation routes: alert rules, the sweep, notifications and the at-risk feed."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select

from app.deps import DbSession, HrUser, hr_only
from app.models.workflow import AlertRule, Notification
from app.schemas.common import Page
from app.schemas.workflow import (
    AlertRuleCreate,
    AlertRuleRead,
    AlertRuleUpdate,
    EvaluateResult,
    NotificationRead,
    UpcomingItem,
    WorkflowSummary,
)
from app.services import audit
from app.services.alerts import evaluate_rules, upcoming_items

router = APIRouter(prefix="/workflow", tags=["workflow"])

#: Attributes captured in audit snapshots for an alert rule.
AUDIT_FIELDS = ["name", "trigger_type", "lead_days", "recipient_roles", "is_active"]


def _get_rule_or_404(db: DbSession, rule_id: int) -> AlertRule:
    """Fetch an alert rule or raise a 404 naming the id.

    Args:
        db: The request database session.
        rule_id: The rule to fetch.

    Returns:
        The alert rule.

    Raises:
        HTTPException: 404 when no such rule exists.
    """
    rule = db.get(AlertRule, rule_id)
    if rule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alert rule {rule_id} not found",
        )
    return rule


@router.get(
    "/rules", response_model=list[AlertRuleRead], dependencies=[Depends(hr_only)]
)
def list_rules(db: DbSession) -> list[AlertRule]:
    """List every configured alert rule.

    Args:
        db: The request database session.

    Returns:
        All alert rules, newest first by id.
    """
    return list(db.scalars(select(AlertRule).order_by(AlertRule.id.desc())))


@router.post(
    "/rules", response_model=AlertRuleRead, status_code=status.HTTP_201_CREATED
)
def create_rule(
    payload: AlertRuleCreate, db: DbSession, actor: HrUser, request: Request
) -> AlertRule:
    """Create an alert rule.

    Args:
        payload: The new rule's configuration.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created rule.
    """
    data = payload.model_dump()
    data["trigger_type"] = payload.trigger_type.value
    rule = AlertRule(**data)
    db.add(rule)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="AlertRule",
        entity_id=rule.id,
        after=audit.snapshot(rule, AUDIT_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(rule)
    return rule


@router.get(
    "/rules/{rule_id}", response_model=AlertRuleRead, dependencies=[Depends(hr_only)]
)
def get_rule(rule_id: int, db: DbSession) -> AlertRule:
    """Return one alert rule.

    Args:
        rule_id: The rule to fetch.
        db: The request database session.

    Returns:
        The alert rule.
    """
    return _get_rule_or_404(db, rule_id)


@router.patch("/rules/{rule_id}", response_model=AlertRuleRead)
def update_rule(
    rule_id: int,
    payload: AlertRuleUpdate,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> AlertRule:
    """Update an alert rule.

    Args:
        rule_id: The rule to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated rule.
    """
    rule = _get_rule_or_404(db, rule_id)
    before = audit.snapshot(rule, AUDIT_FIELDS)

    changes = payload.model_dump(exclude_unset=True)
    for field_name, value in changes.items():
        setattr(rule, field_name, value.value if hasattr(value, "value") else value)

    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="AlertRule",
        entity_id=rule.id,
        before=before,
        after=audit.snapshot(rule, AUDIT_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(rule)
    return rule


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(rule_id: int, db: DbSession, actor: HrUser, request: Request) -> None:
    """Delete an alert rule.

    Args:
        rule_id: The rule to delete.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.
    """
    rule = _get_rule_or_404(db, rule_id)
    before = audit.snapshot(rule, AUDIT_FIELDS)
    db.delete(rule)
    audit.record(
        db,
        actor=actor,
        action="DELETE",
        entity="AlertRule",
        entity_id=rule_id,
        before=before,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()


@router.post("/evaluate", response_model=EvaluateResult)
def run_evaluate(db: DbSession, actor: HrUser, request: Request) -> EvaluateResult:
    """Run the alert-rule sweep ("Run now").

    Args:
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        How many notifications were created and how many were skipped as duplicates of an
        already-raised notification.
    """
    batch = evaluate_rules(db, date.today())
    audit.record(
        db,
        actor=actor,
        action="EVALUATE",
        entity="AlertRule",
        after={"created": len(batch), "skipped_duplicates": batch.skipped_duplicates},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    for notification in batch:
        db.refresh(notification)
    return EvaluateResult(
        created=len(batch),
        skipped_duplicates=batch.skipped_duplicates,
        notifications=list(batch),
    )


@router.get(
    "/notifications",
    response_model=Page[NotificationRead],
    dependencies=[Depends(hr_only)],
)
def list_notifications(
    db: DbSession,
    is_read: Annotated[bool | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[NotificationRead]:
    """List raised notifications, optionally filtered by read state.

    Args:
        db: The request database session.
        is_read: When set, restrict to read or unread notifications.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of notifications, newest first.
    """
    query = select(Notification)
    if is_read is not None:
        query = query.where(Notification.is_read.is_(is_read))

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Notification.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    ).all()

    return Page[NotificationRead](items=list(rows), total=total, page=page, size=size)


@router.post("/notifications/{notification_id}/read", response_model=NotificationRead)
def mark_notification_read(
    notification_id: int, db: DbSession, _actor: HrUser
) -> Notification:
    """Mark one notification as read.

    Args:
        notification_id: The notification to mark read.
        db: The request database session.
        _actor: The authenticated HR user.

    Returns:
        The updated notification.

    Raises:
        HTTPException: 404 when no such notification exists.
    """
    notification = db.get(Notification, notification_id)
    if notification is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Notification {notification_id} not found",
        )
    notification.is_read = True
    db.commit()
    db.refresh(notification)
    return notification


@router.post("/notifications/read-all", response_model=int)
def mark_all_read(db: DbSession, _actor: HrUser) -> int:
    """Mark every unread notification as read.

    Args:
        db: The request database session.
        _actor: The authenticated HR user.

    Returns:
        The number of notifications updated.
    """
    unread = list(
        db.scalars(select(Notification).where(Notification.is_read.is_(False)))
    )
    for notification in unread:
        notification.is_read = True
    db.commit()
    return len(unread)


@router.get("/upcoming", response_model=list[UpcomingItem])
def get_upcoming(
    db: DbSession,
    _actor: HrUser,
    horizon_days: Annotated[int, Query(ge=0, le=365)] = 30,
) -> list[UpcomingItem]:
    """Return the consolidated at-risk list for the dashboard.

    Args:
        db: The request database session.
        _actor: The authenticated HR user.
        horizon_days: How many days ahead to include. Overdue items are always included.

    Returns:
        At-risk items, soonest (or most overdue) first.
    """
    items = upcoming_items(db, date.today(), horizon_days)
    return [
        UpcomingItem(
            trigger_type=item.trigger_type,
            entity_type=item.entity_type,
            entity_id=item.entity_id,
            employee_id=item.employee_id,
            employee_name=item.employee_name,
            title=item.title,
            due_date=item.due_date,
            days_remaining=item.days_remaining,
            severity=item.severity,
        )
        for item in items
    ]


@router.get("/summary", response_model=WorkflowSummary)
def get_summary(db: DbSession, _actor: HrUser) -> WorkflowSummary:
    """Return the counts backing the WorkflowAlerts page header.

    Args:
        db: The request database session.
        _actor: The authenticated HR user.

    Returns:
        Unread notification count, overdue/due-soon counts among unread notifications, and
        the number of active alert rules.
    """
    unread = (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.is_read.is_(False))
        )
        or 0
    )
    overdue = (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.is_read.is_(False), Notification.severity == "OVERDUE")
        )
        or 0
    )
    due_soon = (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.is_read.is_(False), Notification.severity == "DUE_SOON")
        )
        or 0
    )
    active_rules = (
        db.scalar(
            select(func.count())
            .select_from(AlertRule)
            .where(AlertRule.is_active.is_(True))
        )
        or 0
    )

    return WorkflowSummary(
        unread_notifications=unread,
        overdue_items=overdue,
        due_soon_items=due_soon,
        active_rules=active_rules,
    )
