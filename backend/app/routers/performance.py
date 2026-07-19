"""Performance management routes: cycles, goals, reviews, transitions, rankings and
history.

Follows app/routers/employees.py: an explicit role guard on every endpoint, explicit
audit calls at every mutation, and edge cases answered with a specific status code and a
message naming the offending value. The review state machine is enforced entirely via
``app.models.performance.ALLOWED_REVIEW_TRANSITIONS`` through ``app.services.performance``
— it is never redefined here.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import func, select

from app.deps import CurrentUser, DbSession, HrUser, ManagerOrHrUser
from app.models.employee import Employee
from app.models.performance import (
    Goal,
    PerformanceCycle,
    Review,
    ReviewRating,
    ReviewState,
)
from app.models.user import User
from app.schemas.common import Page
from app.schemas.performance import (
    GoalCreate,
    GoalRead,
    GoalUpdate,
    PerformanceCycleCreate,
    PerformanceCycleRead,
    PerformanceCycleUpdate,
    RankingEntry,
    RankingResponse,
    ReviewCreate,
    ReviewHistoryEntry,
    ReviewRatingRead,
    ReviewRead,
    ReviewTransitionRequest,
    ReviewUpdate,
)
from app.security import HR_ROLES, Role
from app.services import audit
from app.services import performance as performance_service

router = APIRouter(prefix="/performance", tags=["performance"])

AUDIT_CYCLE_FIELDS = ["name", "cycle_type", "year", "opens_on", "closes_on", "is_open"]
AUDIT_GOAL_FIELDS = [
    "employee_id",
    "performance_cycle_id",
    "title",
    "weightage",
    "self_score",
    "manager_score",
]
AUDIT_REVIEW_FIELDS = [
    "employee_id",
    "performance_cycle_id",
    "reviewer_id",
    "state",
    "self_rating",
    "manager_rating",
    "final_rating",
]

_HR_ROLE_VALUES = {role.value for role in HR_ROLES}


def _get_cycle_or_404(db: DbSession, cycle_id: int) -> PerformanceCycle:
    """Fetch a performance cycle or raise a 404 naming the id.

    Args:
        db: The request database session.
        cycle_id: The cycle to fetch.

    Returns:
        The cycle.

    Raises:
        HTTPException: 404 when no such cycle exists.
    """
    cycle = db.get(PerformanceCycle, cycle_id)
    if cycle is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Performance cycle {cycle_id} not found",
        )
    return cycle


def _get_goal_or_404(db: DbSession, goal_id: int) -> Goal:
    """Fetch a goal or raise a 404 naming the id.

    Args:
        db: The request database session.
        goal_id: The goal to fetch.

    Returns:
        The goal.

    Raises:
        HTTPException: 404 when no such goal exists.
    """
    goal = db.get(Goal, goal_id)
    if goal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Goal {goal_id} not found"
        )
    return goal


def _get_review_or_404(db: DbSession, review_id: int) -> Review:
    """Fetch a review or raise a 404 naming the id.

    Args:
        db: The request database session.
        review_id: The review to fetch.

    Returns:
        The review.

    Raises:
        HTTPException: 404 when no such review exists.
    """
    review = db.get(Review, review_id)
    if review is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Review {review_id} not found",
        )
    return review


def _get_employee_or_404(db: DbSession, employee_id: int) -> Employee:
    """Fetch an employee or raise a 404 naming the id.

    Args:
        db: The request database session.
        employee_id: The employee to fetch.

    Returns:
        The employee.

    Raises:
        HTTPException: 404 when no such employee exists.
    """
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Employee {employee_id} not found",
        )
    return employee


def _employee_name(db: DbSession, employee_id: int | None) -> str | None:
    """Look up an employee's display name for serialisation.

    Args:
        db: The request database session.
        employee_id: The employee id, or None.

    Returns:
        The employee's full name, a fallback label if the id is stale, or None.
    """
    if employee_id is None:
        return None
    employee = db.get(Employee, employee_id)
    return employee.full_name if employee else f"Employee {employee_id}"


def _visible_employee_ids(db: DbSession, viewer: User) -> set[int]:
    """Return the employee ids a MANAGER may see performance data for.

    Args:
        db: The request database session.
        viewer: The authenticated manager.

    Returns:
        Self plus direct reports.
    """
    ids: set[int] = set()
    if viewer.employee_id is not None:
        ids.add(viewer.employee_id)
        reports = db.scalars(
            select(Employee.id).where(Employee.manager_id == viewer.employee_id)
        )
        ids.update(reports)
    return ids


def _can_access_employee(db: DbSession, viewer: User, employee_id: int) -> bool:
    """Return whether the viewer may see or act on a given employee's performance data.

    Args:
        db: The request database session.
        viewer: The authenticated user.
        employee_id: The employee in question.

    Returns:
        True for HR, for the employee themselves, or for their direct manager.
    """
    if viewer.role in _HR_ROLE_VALUES:
        return True
    if viewer.employee_id == employee_id:
        return True
    employee = db.get(Employee, employee_id)
    return bool(employee is not None and employee.manager_id == viewer.employee_id)


def _serialise_review(db: DbSession, review: Review) -> ReviewRead:
    """Serialise a review with joined display names and rating labels.

    Args:
        db: The request database session.
        review: The review to serialise.

    Returns:
        The serialised review.
    """
    cycle = db.get(PerformanceCycle, review.performance_cycle_id)
    ratings = db.scalars(
        select(ReviewRating).where(ReviewRating.review_id == review.id)
    ).all()
    return ReviewRead(
        id=review.id,
        employee_id=review.employee_id,
        employee_name=_employee_name(db, review.employee_id) or "",
        performance_cycle_id=review.performance_cycle_id,
        cycle_name=cycle.name if cycle else "",
        reviewer_id=review.reviewer_id,
        reviewer_name=_employee_name(db, review.reviewer_id),
        state=review.state,
        self_comments=review.self_comments,
        self_rating=review.self_rating,
        manager_comments=review.manager_comments,
        manager_rating=review.manager_rating,
        calibration_notes=review.calibration_notes,
        final_rating=review.final_rating,
        final_rating_label=performance_service.rating_label(review.final_rating),
        created_at=review.created_at,
        finalised_at=review.finalised_at,
        ratings=[ReviewRatingRead.model_validate(rating) for rating in ratings],
    )


# --- Cycles ----------------------------------------------------------------------------


@router.get("/cycles", response_model=Page[PerformanceCycleRead])
def list_cycles(
    db: DbSession,
    _viewer: CurrentUser,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[PerformanceCycleRead]:
    """List performance cycles. Every authenticated role may read.

    Args:
        db: The request database session.
        _viewer: The authenticated user.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of performance cycles.
    """
    query = select(PerformanceCycle).order_by(PerformanceCycle.opens_on.desc())
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.offset((page - 1) * size).limit(size)).all()
    return Page[PerformanceCycleRead](
        items=list(rows), total=total, page=page, size=size
    )


@router.post(
    "/cycles", response_model=PerformanceCycleRead, status_code=status.HTTP_201_CREATED
)
def create_cycle(
    payload: PerformanceCycleCreate, db: DbSession, actor: HrUser, request: Request
) -> PerformanceCycle:
    """Create a performance cycle. HR only.

    Args:
        payload: The new cycle's details.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created cycle.
    """
    data = payload.model_dump()
    data["cycle_type"] = payload.cycle_type.value
    cycle = PerformanceCycle(**data)
    db.add(cycle)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="PerformanceCycle",
        entity_id=cycle.id,
        after=audit.snapshot(cycle, AUDIT_CYCLE_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(cycle)
    return cycle


@router.patch("/cycles/{cycle_id}", response_model=PerformanceCycleRead)
def update_cycle(
    cycle_id: int,
    payload: PerformanceCycleUpdate,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> PerformanceCycle:
    """Update a performance cycle. HR only.

    Args:
        cycle_id: The cycle to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated cycle.

    Raises:
        HTTPException: 422 when the resulting window has closes_on before opens_on.
    """
    cycle = _get_cycle_or_404(db, cycle_id)
    before = audit.snapshot(cycle, AUDIT_CYCLE_FIELDS)
    changes = payload.model_dump(exclude_unset=True)

    new_opens_on = changes.get("opens_on", cycle.opens_on)
    new_closes_on = changes.get("closes_on", cycle.closes_on)
    if new_closes_on < new_opens_on:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"closes_on {new_closes_on.isoformat()} is before opens_on "
                f"{new_opens_on.isoformat()}"
            ),
        )

    for field, value in changes.items():
        setattr(cycle, field, value)
    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="PerformanceCycle",
        entity_id=cycle.id,
        before=before,
        after=audit.snapshot(cycle, AUDIT_CYCLE_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(cycle)
    return cycle


# --- Goals -----------------------------------------------------------------------------


@router.get("/goals", response_model=list[GoalRead])
def list_goals(
    db: DbSession,
    viewer: CurrentUser,
    employee_id: int | None = None,
    performance_cycle_id: int | None = None,
) -> list[GoalRead]:
    """List goals, scoped by role: self, own reports (MANAGER), or all (HR).

    Args:
        db: The request database session.
        viewer: The authenticated user.
        employee_id: Restrict to one employee.
        performance_cycle_id: Restrict to one cycle.

    Returns:
        The matching goals.

    Raises:
        HTTPException: 403 when a non-HR/self-manager caller names an employee they may
            not see, or the viewer has no linked employee record and named none.
    """
    is_hr = viewer.role in _HR_ROLE_VALUES
    query = select(Goal)
    if employee_id is not None:
        if not is_hr and not _can_access_employee(db, viewer, employee_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"You may not view goals for employee {employee_id}",
            )
        query = query.where(Goal.employee_id == employee_id)
    elif not is_hr:
        visible = _visible_employee_ids(db, viewer)
        if not visible:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account is not linked to an employee record",
            )
        query = query.where(Goal.employee_id.in_(visible))
    if performance_cycle_id is not None:
        query = query.where(Goal.performance_cycle_id == performance_cycle_id)
    return list(db.scalars(query.order_by(Goal.id)).all())


@router.post("/goals", response_model=GoalRead, status_code=status.HTTP_201_CREATED)
def create_goal(
    payload: GoalCreate, db: DbSession, actor: CurrentUser, request: Request
) -> Goal:
    """Set a goal for an employee within a cycle.

    The employee themselves, their manager, or HR may set a goal.

    Args:
        payload: The goal details.
        db: The request database session.
        actor: The authenticated user.
        request: The incoming request, for audit context.

    Returns:
        The created goal.

    Raises:
        HTTPException: 403 when the actor has no authority over the employee; 404 for an
            unknown employee or cycle.
    """
    _get_employee_or_404(db, payload.employee_id)
    _get_cycle_or_404(db, payload.performance_cycle_id)
    if not _can_access_employee(db, actor, payload.employee_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You do not have authority to set goals for employee {payload.employee_id}",
        )

    goal = Goal(**payload.model_dump())
    db.add(goal)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="Goal",
        entity_id=goal.id,
        after=audit.snapshot(goal, AUDIT_GOAL_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(goal)
    return goal


@router.patch("/goals/{goal_id}", response_model=GoalRead)
def update_goal(
    goal_id: int,
    payload: GoalUpdate,
    db: DbSession,
    actor: CurrentUser,
    request: Request,
) -> Goal:
    """Update a goal. Same authority rule as creation.

    Args:
        goal_id: The goal to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated user.
        request: The incoming request, for audit context.

    Returns:
        The updated goal.

    Raises:
        HTTPException: 403 when the actor has no authority over the employee.
    """
    goal = _get_goal_or_404(db, goal_id)
    if not _can_access_employee(db, actor, goal.employee_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You do not have authority to edit goals for employee {goal.employee_id}",
        )

    before = audit.snapshot(goal, AUDIT_GOAL_FIELDS)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(goal, field, value)
    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="Goal",
        entity_id=goal.id,
        before=before,
        after=audit.snapshot(goal, AUDIT_GOAL_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(goal)
    return goal


# --- Reviews ---------------------------------------------------------------------------


@router.post("/reviews", response_model=ReviewRead, status_code=status.HTTP_201_CREATED)
def create_review(
    payload: ReviewCreate, db: DbSession, actor: ManagerOrHrUser, request: Request
) -> ReviewRead:
    """Open a review for an employee within a cycle. MANAGER or HR only.

    Args:
        payload: The review details.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The created review, in DRAFT state.

    Raises:
        HTTPException: 403 when a MANAGER opens a review for someone outside their team;
            404 for an unknown employee or cycle; 409 when a review already exists for
            this employee and cycle.
    """
    employee = _get_employee_or_404(db, payload.employee_id)
    _get_cycle_or_404(db, payload.performance_cycle_id)
    if not _can_access_employee(db, actor, payload.employee_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You may not open a review for employee {payload.employee_id}",
        )
    existing = db.scalar(
        select(Review).where(
            Review.employee_id == payload.employee_id,
            Review.performance_cycle_id == payload.performance_cycle_id,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"A review already exists for employee {payload.employee_id} in cycle "
                f"{payload.performance_cycle_id}"
            ),
        )

    review = Review(
        employee_id=payload.employee_id,
        performance_cycle_id=payload.performance_cycle_id,
        reviewer_id=payload.reviewer_id or employee.manager_id,
        state=ReviewState.DRAFT.value,
    )
    db.add(review)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="Review",
        entity_id=review.id,
        after=audit.snapshot(review, AUDIT_REVIEW_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(review)
    return _serialise_review(db, review)


@router.get("/reviews", response_model=Page[ReviewRead])
def list_reviews(
    db: DbSession,
    viewer: CurrentUser,
    employee_id: int | None = None,
    performance_cycle_id: int | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[ReviewRead]:
    """List reviews, scoped by role.

    EMPLOYEE sees only their own reviews. MANAGER sees their own plus their direct
    reports'. HR sees all.

    Args:
        db: The request database session.
        viewer: The authenticated user.
        employee_id: Restrict to one employee.
        performance_cycle_id: Restrict to one cycle.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of reviews.

    Raises:
        HTTPException: 403 when a MANAGER names an employee outside their team, or the
            viewer has no linked employee record.
    """
    is_hr = viewer.role in _HR_ROLE_VALUES
    query = select(Review)

    if is_hr:
        if employee_id is not None:
            query = query.where(Review.employee_id == employee_id)
    elif viewer.role == Role.MANAGER.value:
        visible = _visible_employee_ids(db, viewer)
        if employee_id is not None:
            if employee_id not in visible:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Employee {employee_id} is not one of your direct reports",
                )
            visible = {employee_id}
        query = query.where(Review.employee_id.in_(visible))
    else:
        if viewer.employee_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account is not linked to an employee record",
            )
        query = query.where(Review.employee_id == viewer.employee_id)

    if performance_cycle_id is not None:
        query = query.where(Review.performance_cycle_id == performance_cycle_id)

    query = query.order_by(Review.created_at.desc())
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.offset((page - 1) * size).limit(size)).all()
    return Page[ReviewRead](
        items=[_serialise_review(db, row) for row in rows],
        total=total,
        page=page,
        size=size,
    )


@router.get("/reviews/{review_id}", response_model=ReviewRead)
def get_review(review_id: int, db: DbSession, viewer: CurrentUser) -> ReviewRead:
    """Return one review.

    Args:
        review_id: The review to fetch.
        db: The request database session.
        viewer: The authenticated user.

    Returns:
        The review.

    Raises:
        HTTPException: 403 when the viewer has no access to this employee's review.
    """
    review = _get_review_or_404(db, review_id)
    if not _can_access_employee(db, viewer, review.employee_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You may not view the review for employee {review.employee_id}",
        )
    return _serialise_review(db, review)


@router.patch("/reviews/{review_id}", response_model=ReviewRead)
def update_review(
    review_id: int,
    payload: ReviewUpdate,
    db: DbSession,
    actor: CurrentUser,
    request: Request,
) -> ReviewRead:
    """Update a review. Field-level write access is role-scoped.

    The employee may edit ``self_comments``/``self_rating``; their manager may edit
    ``manager_comments``/``manager_rating``; HR may edit any field including
    ``calibration_notes``/``final_rating``.

    Args:
        review_id: The review to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated user.
        request: The incoming request, for audit context.

    Returns:
        The updated review.

    Raises:
        HTTPException: 403 when editing a field outside the actor's authority; 409 when
            the review is FINALISED or the cycle is not open for edits.
    """
    review = _get_review_or_404(db, review_id)
    if review.state == ReviewState.FINALISED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Review {review_id} is FINALISED and cannot be edited",
        )
    employee = _get_employee_or_404(db, review.employee_id)
    cycle = db.get(PerformanceCycle, review.performance_cycle_id)
    if cycle is not None and not performance_service.cycle_is_open(cycle):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cycle {cycle.name} is not open for edits "
                f"(window {cycle.opens_on.isoformat()} to {cycle.closes_on.isoformat()})"
            ),
        )

    is_hr = actor.role in _HR_ROLE_VALUES
    is_self = actor.employee_id == review.employee_id
    is_manager = (
        employee.manager_id is not None and employee.manager_id == actor.employee_id
    )

    self_fields = {"self_comments", "self_rating"}
    manager_fields = {"manager_comments", "manager_rating"}
    hr_fields = {"calibration_notes", "final_rating"}

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        return _serialise_review(db, review)

    for field in changes:
        if field in self_fields and not (is_self or is_hr):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"You may not edit {field}",
            )
        if field in manager_fields and not (is_manager or is_hr):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"You may not edit {field}",
            )
        if field in hr_fields and not is_hr:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"You may not edit {field}",
            )

    before = audit.snapshot(review, AUDIT_REVIEW_FIELDS)
    for field, value in changes.items():
        setattr(review, field, value)
    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="Review",
        entity_id=review.id,
        before=before,
        after=audit.snapshot(review, AUDIT_REVIEW_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(review)
    return _serialise_review(db, review)


@router.post("/reviews/{review_id}/transition", response_model=ReviewRead)
def transition_review(
    review_id: int,
    payload: ReviewTransitionRequest,
    db: DbSession,
    actor: CurrentUser,
    request: Request,
) -> ReviewRead:
    """Advance a review to its next workflow state.

    Legal transitions come exclusively from ``ALLOWED_REVIEW_TRANSITIONS``. Advancing to
    SELF_ASSESSED requires the employee's goals for this cycle to sum to 100 weightage.
    Only the employee may submit SELF_ASSESSED, only their manager may submit
    MANAGER_REVIEWED, and only HR may calibrate or finalise.

    Args:
        review_id: The review to transition.
        payload: The requested next state.
        db: The request database session.
        actor: The authenticated user.
        request: The incoming request, for audit context.

    Returns:
        The transitioned review.

    Raises:
        HTTPException: 403 when the actor lacks authority for this transition; 409 when
            the review is FINALISED, the transition is illegal (naming the legal next
            states), or the cycle is not open; 422 when goal weightages do not sum to
            100 (naming the actual total).
    """
    review = _get_review_or_404(db, review_id)
    employee = _get_employee_or_404(db, review.employee_id)
    cycle = db.get(PerformanceCycle, review.performance_cycle_id)

    if review.state == ReviewState.FINALISED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Review {review_id} is FINALISED and cannot be transitioned",
        )
    if not performance_service.is_legal_transition(review.state, payload.to_state):
        legal = performance_service.next_states(review.state)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot transition review {review_id} from {review.state} to "
                f"{payload.to_state}; legal next state(s): {legal}"
            ),
        )
    if cycle is not None and not performance_service.cycle_is_open(cycle):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cycle {cycle.name} is not open for submissions "
                f"(window {cycle.opens_on.isoformat()} to {cycle.closes_on.isoformat()})"
            ),
        )

    is_hr = actor.role in _HR_ROLE_VALUES
    if not is_hr:
        if payload.to_state == ReviewState.SELF_ASSESSED.value:
            if actor.employee_id != review.employee_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only the employee may submit their self-assessment",
                )
        elif payload.to_state == ReviewState.MANAGER_REVIEWED.value:
            if employee.manager_id != actor.employee_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only the employee's manager may submit the manager review",
                )
        else:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only HR may calibrate or finalise a review",
            )

    if payload.to_state == ReviewState.SELF_ASSESSED.value:
        total_weightage = performance_service.total_goal_weightage(
            db, review.employee_id, review.performance_cycle_id
        )
        if total_weightage != Decimal("100"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Goal weightages must sum to 100, got {total_weightage}",
            )

    before = audit.snapshot(review, AUDIT_REVIEW_FIELDS)
    review.state = payload.to_state
    if payload.to_state == ReviewState.FINALISED.value:
        review.finalised_at = datetime.now(timezone.utc)
    audit.record(
        db,
        actor=actor,
        action="TRANSITION",
        entity="Review",
        entity_id=review.id,
        before=before,
        after=audit.snapshot(review, AUDIT_REVIEW_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(review)
    return _serialise_review(db, review)


# --- Rankings and history ----------------------------------------------------------


@router.get("/rankings", response_model=RankingResponse)
def get_rankings(
    db: DbSession, actor: ManagerOrHrUser, department_id: int, cycle_id: int
) -> RankingResponse:
    """Rank a department's finalised reviews for a cycle, with a rating distribution.

    A MANAGER may only view rankings for their own department. Returns an empty ranking
    list and distribution — never a 500 — when no employee in the department has a
    rated, finalised review for the cycle.

    Args:
        db: The request database session.
        actor: The authenticated manager or HR user.
        department_id: The department to rank.
        cycle_id: The performance cycle to rank within.

    Returns:
        The ordered rankings and the rating distribution histogram.

    Raises:
        HTTPException: 403 when a MANAGER requests a department other than their own.
    """
    is_hr = actor.role in _HR_ROLE_VALUES
    if not is_hr:
        manager_employee = (
            db.get(Employee, actor.employee_id) if actor.employee_id else None
        )
        if manager_employee is None or manager_employee.department_id != department_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You may only view rankings for your own department",
            )

    reviews, distribution = performance_service.rank_department(
        db, department_id, cycle_id
    )
    performance_service.persist_rankings(db, department_id, cycle_id, reviews)
    db.commit()

    rankings = [
        RankingEntry(
            rank_position=position,
            employee_id=review.employee_id,
            employee_name=_employee_name(db, review.employee_id) or "",
            final_rating=review.final_rating,
            final_rating_label=performance_service.rating_label(review.final_rating),
        )
        for position, review in enumerate(reviews, start=1)
    ]
    return RankingResponse(
        department_id=department_id,
        cycle_id=cycle_id,
        rankings=rankings,
        distribution=distribution,
    )


@router.get("/history/{employee_id}", response_model=list[ReviewHistoryEntry])
def get_review_history(
    employee_id: int, db: DbSession, viewer: CurrentUser
) -> list[ReviewHistoryEntry]:
    """Return an employee's finalised reviews across cycles.

    Args:
        employee_id: The employee.
        db: The request database session.
        viewer: The authenticated user.

    Returns:
        Finalised reviews, most recently finalised first.

    Raises:
        HTTPException: 403 when the viewer has no access to this employee's history.
    """
    _get_employee_or_404(db, employee_id)
    if not _can_access_employee(db, viewer, employee_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You may not view performance history for employee {employee_id}",
        )
    rows = db.scalars(
        select(Review)
        .where(
            Review.employee_id == employee_id,
            Review.state == ReviewState.FINALISED.value,
        )
        .order_by(Review.finalised_at.desc())
    ).all()

    history = []
    for review in rows:
        cycle = db.get(PerformanceCycle, review.performance_cycle_id)
        history.append(
            ReviewHistoryEntry(
                review_id=review.id,
                performance_cycle_id=review.performance_cycle_id,
                cycle_name=cycle.name if cycle else "",
                cycle_type=cycle.cycle_type if cycle else "",
                year=cycle.year if cycle else 0,
                final_rating=review.final_rating,
                final_rating_label=performance_service.rating_label(
                    review.final_rating
                ),
                finalised_at=review.finalised_at,
            )
        )
    return history
