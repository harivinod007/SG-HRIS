"""Training routes: courses, enrolments, completion records, certifications and history."""

import calendar
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.deps import AnyUser, CurrentUser, DbSession, HrUser, ManagerOrHrUser
from app.models.employee import Employee, EmployeeStatus
from app.models.training import (
    EnrolmentStatus,
    TrainingCourse,
    TrainingEnrolment,
    TrainingRecord,
)
from app.schemas.common import Page
from app.schemas.training import (
    CertificationExpiringRead,
    EnrolmentCompleteRequest,
    TrainingCourseCreate,
    TrainingCourseRead,
    TrainingCourseUpdate,
    TrainingEnrolmentCreate,
    TrainingEnrolmentRead,
    TrainingRecordRead,
    TrainingSummary,
)
from app.services import audit
from app.services.employee import can_view_employee
from app.services.money import from_cents
from app.services.training import expiring_certifications, mandatory_gap_analysis

router = APIRouter(prefix="/training", tags=["training"])


def _get_course_or_404(db: DbSession, course_id: int) -> TrainingCourse:
    """Fetch a training course or raise a 404 naming the id."""
    course = db.get(TrainingCourse, course_id)
    if course is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Training course {course_id} not found",
        )
    return course


def _get_enrolment_or_404(db: DbSession, enrolment_id: int) -> TrainingEnrolment:
    """Fetch a training enrolment or raise a 404 naming the id."""
    enrolment = db.get(TrainingEnrolment, enrolment_id)
    if enrolment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Enrolment {enrolment_id} not found",
        )
    return enrolment


def _get_employee_or_404(db: DbSession, employee_id: int) -> Employee:
    """Fetch an employee or raise a 404 naming the id."""
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Employee {employee_id} not found",
        )
    return employee


def _serialise_enrolment(enrolment: TrainingEnrolment) -> TrainingEnrolmentRead:
    """Build an enrolment response including employee and course display names.

    Args:
        enrolment: The enrolment to serialise.

    Returns:
        The serialised enrolment.
    """
    return TrainingEnrolmentRead(
        id=enrolment.id,
        employee_id=enrolment.employee_id,
        employee_name=enrolment.employee.full_name if enrolment.employee else None,
        training_course_id=enrolment.training_course_id,
        course_name=enrolment.course.name if enrolment.course else None,
        enrolled_on=enrolment.enrolled_on,
        scheduled_on=enrolment.scheduled_on,
        status=enrolment.status,
    )


def _add_months(start: date, months: int) -> date:
    """Add a whole number of months to a date, clamping the day to the target month's length.

    Standard library only — no ``dateutil`` dependency is declared for this backend.

    Args:
        start: The starting date.
        months: The number of months to add. Must be positive.

    Returns:
        The resulting date.
    """
    month_index = start.month - 1 + months
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


# ---------------------------------------------------------------------------
# Courses
# ---------------------------------------------------------------------------


@router.post(
    "/courses", response_model=TrainingCourseRead, status_code=status.HTTP_201_CREATED
)
def create_course(
    payload: TrainingCourseCreate, db: DbSession, actor: HrUser, request: Request
) -> TrainingCourse:
    """Add a course to the training catalogue.

    Args:
        payload: The course details.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created course.

    Raises:
        HTTPException: 409 when the course code is already in use.
    """
    if db.scalar(select(TrainingCourse).where(TrainingCourse.code == payload.code)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Course code {payload.code} is already in use",
        )

    data = payload.model_dump()
    data["cost"] = from_cents(data["cost"])
    course = TrainingCourse(**data, is_active=True)
    db.add(course)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="TrainingCourse",
        entity_id=course.id,
        after={"code": course.code, "name": course.name},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(course)
    return course


@router.get("/courses", response_model=Page[TrainingCourseRead])
def list_courses(
    db: DbSession,
    _actor: AnyUser,
    category: str | None = None,
    is_mandatory: bool | None = None,
    include_inactive: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[TrainingCourseRead]:
    """List training courses with filtering and pagination.

    Args:
        db: The request database session.
        _actor: The authenticated user (any role may browse the catalogue).
        category: Restrict to one category.
        is_mandatory: Restrict to mandatory or optional courses.
        include_inactive: When False (the default), only active courses are returned.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of courses, ordered by name.
    """
    query = select(TrainingCourse)
    if category:
        query = query.where(TrainingCourse.category == category)
    if is_mandatory is not None:
        query = query.where(TrainingCourse.is_mandatory.is_(is_mandatory))
    if not include_inactive:
        query = query.where(TrainingCourse.is_active.is_(True))

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(TrainingCourse.name).offset((page - 1) * size).limit(size)
    ).all()
    return Page[TrainingCourseRead](items=list(rows), total=total, page=page, size=size)


@router.get("/courses/{course_id}", response_model=TrainingCourseRead)
def get_course(course_id: int, db: DbSession, _actor: AnyUser) -> TrainingCourse:
    """Return one course.

    Args:
        course_id: The course to fetch.
        db: The request database session.
        _actor: The authenticated user.

    Returns:
        The course.
    """
    return _get_course_or_404(db, course_id)


@router.patch("/courses/{course_id}", response_model=TrainingCourseRead)
def update_course(
    course_id: int,
    payload: TrainingCourseUpdate,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> TrainingCourse:
    """Update a course.

    Args:
        course_id: The course to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated course.
    """
    course = _get_course_or_404(db, course_id)
    fields = [
        "name",
        "provider",
        "category",
        "cost",
        "is_mandatory",
        "renewal_months",
        "is_active",
    ]
    before = audit.snapshot(course, fields)

    changes = payload.model_dump(exclude_unset=True)
    if "cost" in changes and changes["cost"] is not None:
        changes["cost"] = from_cents(changes["cost"])
    for field, value in changes.items():
        setattr(course, field, value)

    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="TrainingCourse",
        entity_id=course.id,
        before=before,
        after=audit.snapshot(course, fields),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(course)
    return course


@router.delete("/courses/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course(
    course_id: int, db: DbSession, actor: HrUser, request: Request
) -> None:
    """Delete a course, or deactivate it when enrolments/records reference it.

    Args:
        course_id: The course to delete.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Raises:
        HTTPException: 409 when the course has enrolments or training records and cannot
            be hard-deleted; deactivate it via PATCH instead.
    """
    course = _get_course_or_404(db, course_id)
    audit.record(
        db,
        actor=actor,
        action="DELETE",
        entity="TrainingCourse",
        entity_id=course.id,
        before={"code": course.code, "name": course.name},
        ip_address=request.client.host if request.client else None,
    )
    db.delete(course)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Course {course.code} cannot be deleted because it has enrolments or "
                "training records; set is_active=false instead"
            ),
        ) from exc


# ---------------------------------------------------------------------------
# Enrolments
# ---------------------------------------------------------------------------


@router.post(
    "/enrolments",
    response_model=TrainingEnrolmentRead,
    status_code=status.HTTP_201_CREATED,
)
def create_enrolment(
    payload: TrainingEnrolmentCreate,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> TrainingEnrolmentRead:
    """Enrol an active employee in a course.

    Args:
        payload: The employee, course and enrolment date.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The created enrolment, in ENROLLED status.

    Raises:
        HTTPException: 404 when the employee or course does not exist; 409 when the
            employee is INACTIVE.
    """
    employee = _get_employee_or_404(db, payload.employee_id)
    _get_course_or_404(db, payload.training_course_id)

    if employee.status == EmployeeStatus.INACTIVE.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Employee {employee.id} is INACTIVE and cannot be enrolled in training",
        )

    enrolment = TrainingEnrolment(
        status=EnrolmentStatus.ENROLLED.value, **payload.model_dump()
    )
    db.add(enrolment)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="TrainingEnrolment",
        entity_id=enrolment.id,
        after={
            "employee_id": employee.id,
            "training_course_id": enrolment.training_course_id,
        },
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(enrolment)
    return _serialise_enrolment(enrolment)


@router.get("/enrolments", response_model=Page[TrainingEnrolmentRead])
def list_enrolments(
    db: DbSession,
    _actor: ManagerOrHrUser,
    employee_id: int | None = None,
    training_course_id: int | None = None,
    enrolment_status: Annotated[EnrolmentStatus | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[TrainingEnrolmentRead]:
    """List enrolments with filtering and pagination.

    Args:
        db: The request database session.
        _actor: The authenticated manager or HR user.
        employee_id: Restrict to one employee.
        training_course_id: Restrict to one course.
        enrolment_status: Restrict to one status.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of enrolments, newest first.
    """
    query = select(TrainingEnrolment)
    if employee_id is not None:
        query = query.where(TrainingEnrolment.employee_id == employee_id)
    if training_course_id is not None:
        query = query.where(TrainingEnrolment.training_course_id == training_course_id)
    if enrolment_status is not None:
        query = query.where(TrainingEnrolment.status == enrolment_status.value)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(TrainingEnrolment.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    return Page[TrainingEnrolmentRead](
        items=[_serialise_enrolment(row) for row in rows],
        total=total,
        page=page,
        size=size,
    )


@router.post("/enrolments/{enrolment_id}/complete", response_model=TrainingRecordRead)
def complete_enrolment(
    enrolment_id: int,
    payload: EnrolmentCompleteRequest,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> TrainingRecordRead:
    """Complete an enrolment, recording the training event.

    ``expires_on`` is set to ``completed_on`` plus the course's ``renewal_months`` when the
    course defines one; courses without a renewal period never expire.

    Args:
        enrolment_id: The enrolment being completed.
        payload: The completion date, score, result and certificate number.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The created training record.
    """
    enrolment = _get_enrolment_or_404(db, enrolment_id)
    course = enrolment.course or _get_course_or_404(db, enrolment.training_course_id)

    expires_on = (
        _add_months(payload.completed_on, course.renewal_months)
        if course.renewal_months
        else None
    )

    record = TrainingRecord(
        employee_id=enrolment.employee_id,
        training_course_id=enrolment.training_course_id,
        completed_on=payload.completed_on,
        score=payload.score,
        result=payload.result,
        certificate_no=payload.certificate_no,
        expires_on=expires_on,
    )
    db.add(record)

    enrolment.status = (
        EnrolmentStatus.COMPLETED.value
        if payload.result.upper() == "PASS"
        else EnrolmentStatus.FAILED.value
    )
    db.flush()

    audit.record(
        db,
        actor=actor,
        action="COMPLETE",
        entity="TrainingEnrolment",
        entity_id=enrolment.id,
        after={"result": payload.result, "expires_on": expires_on},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(record)
    return TrainingRecordRead(
        id=record.id,
        employee_id=record.employee_id,
        training_course_id=record.training_course_id,
        course_name=course.name,
        completed_on=record.completed_on,
        score=float(record.score) if record.score is not None else None,
        result=record.result,
        certificate_no=record.certificate_no,
        expires_on=record.expires_on,
        created_at=record.created_at,
    )


# ---------------------------------------------------------------------------
# Certifications and history
# ---------------------------------------------------------------------------


@router.get("/certifications/expiring", response_model=list[CertificationExpiringRead])
def get_expiring_certifications(
    db: DbSession,
    _actor: HrUser,
    within_days: Annotated[int, Query(gt=0)] = 30,
) -> list[CertificationExpiringRead]:
    """List training certifications expiring within a window.

    Args:
        db: The request database session.
        _actor: The authenticated HR user.
        within_days: How many days ahead to look. Must be positive.

    Returns:
        Expiring certifications, soonest first.
    """
    return [
        CertificationExpiringRead(**row)
        for row in expiring_certifications(db, within_days)
    ]


@router.get("/history/{employee_id}", response_model=list[TrainingRecordRead])
def get_training_history(
    employee_id: int, db: DbSession, viewer: CurrentUser
) -> list[TrainingRecordRead]:
    """Return an employee's completed training history.

    Args:
        employee_id: The employee.
        db: The request database session.
        viewer: The authenticated user.

    Returns:
        The employee's training records, most recent first.

    Raises:
        HTTPException: 403 when the viewer is not entitled to see this employee's records.
    """
    employee = _get_employee_or_404(db, employee_id)
    if not can_view_employee(viewer, employee):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You may only view your own training history",
        )

    rows = db.scalars(
        select(TrainingRecord)
        .where(TrainingRecord.employee_id == employee_id)
        .order_by(TrainingRecord.completed_on.desc())
    ).all()
    return [
        TrainingRecordRead(
            id=row.id,
            employee_id=row.employee_id,
            training_course_id=row.training_course_id,
            course_name=row.course.name if row.course else None,
            completed_on=row.completed_on,
            score=float(row.score) if row.score is not None else None,
            result=row.result,
            certificate_no=row.certificate_no,
            expires_on=row.expires_on,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.get("/summary", response_model=TrainingSummary)
def get_summary(db: DbSession, _actor: HrUser) -> TrainingSummary:
    """Return dashboard-level training analytics.

    Args:
        db: The request database session.
        _actor: The authenticated HR user.

    Returns:
        Catalogue size, active enrolments, recent completions, expiring certifications and
        mandatory-training gaps.
    """
    today = date.today()

    total_courses = db.scalar(select(func.count(TrainingCourse.id))) or 0
    mandatory_courses = (
        db.scalar(
            select(func.count(TrainingCourse.id)).where(
                TrainingCourse.is_mandatory.is_(True)
            )
        )
        or 0
    )
    active_enrolments = (
        db.scalar(
            select(func.count(TrainingEnrolment.id)).where(
                TrainingEnrolment.status.in_(
                    (EnrolmentStatus.ENROLLED.value, EnrolmentStatus.IN_PROGRESS.value)
                )
            )
        )
        or 0
    )
    completions_last_30_days = (
        db.scalar(
            select(func.count(TrainingRecord.id)).where(
                TrainingRecord.completed_on >= today - timedelta(days=30)
            )
        )
        or 0
    )
    expiring_within_30_days = len(expiring_certifications(db, 30, today))
    mandatory_gaps = len(mandatory_gap_analysis(db, today))

    return TrainingSummary(
        total_courses=total_courses,
        mandatory_courses=mandatory_courses,
        active_enrolments=active_enrolments,
        completions_last_30_days=completions_last_30_days,
        expiring_within_30_days=expiring_within_30_days,
        mandatory_gaps=mandatory_gaps,
    )
