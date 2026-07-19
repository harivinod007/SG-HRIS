"""Training analytics services: expiring certifications, completion stats and mandatory gaps.

No FastAPI imports live here — routers validate request parameters (for example
``within_days`` must be positive) before calling in, so this module only ever receives
already-legal inputs.
"""

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.employee import Employee, EmployeeStatus
from app.models.training import (
    EnrolmentStatus,
    TrainingCourse,
    TrainingEnrolment,
    TrainingRecord,
)


def expiring_certifications(
    db: Session, within_days: int, today: date | None = None
) -> list[dict]:
    """Return training records whose certification expires within a window.

    Args:
        db: The active database session.
        within_days: How many days ahead to look. Callers must ensure this is positive.
        today: The reference date. Defaults to :func:`date.today`.

    Returns:
        Dicts with employee, course and expiry details, soonest expiry first.
    """
    reference = today or date.today()
    horizon = reference + timedelta(days=within_days)

    rows = db.execute(
        select(TrainingRecord, Employee, TrainingCourse)
        .join(Employee, TrainingRecord.employee_id == Employee.id)
        .join(TrainingCourse, TrainingRecord.training_course_id == TrainingCourse.id)
        .where(
            TrainingRecord.expires_on.is_not(None),
            TrainingRecord.expires_on >= reference,
            TrainingRecord.expires_on <= horizon,
        )
        .order_by(TrainingRecord.expires_on)
    ).all()

    return [
        {
            "employee_id": employee.id,
            "employee_name": employee.full_name,
            "training_course_id": course.id,
            "course_name": course.name,
            "certificate_no": record.certificate_no,
            "expires_on": record.expires_on,
            "days_to_expiry": (record.expires_on - reference).days,
        }
        for record, employee, course in rows
    ]


def completion_stats(db: Session, course_id: int | None = None) -> list[dict]:
    """Return enrolment/completion counts per course.

    Args:
        db: The active database session.
        course_id: Restrict to one course, or None for every active course.

    Returns:
        Dicts with ``course_id``, ``course_name``, ``enrolled_count``, ``completed_count``
        and ``completion_rate`` (0.0 when there are no enrolments), ordered by course name.
    """
    query = select(TrainingCourse)
    if course_id is not None:
        query = query.where(TrainingCourse.id == course_id)
    courses = db.scalars(query.order_by(TrainingCourse.name)).all()

    stats: list[dict] = []
    for course in courses:
        enrolled_count = (
            db.scalar(
                select(func.count(TrainingEnrolment.id)).where(
                    TrainingEnrolment.training_course_id == course.id
                )
            )
            or 0
        )
        completed_count = (
            db.scalar(
                select(func.count(TrainingEnrolment.id)).where(
                    TrainingEnrolment.training_course_id == course.id,
                    TrainingEnrolment.status == EnrolmentStatus.COMPLETED.value,
                )
            )
            or 0
        )
        stats.append(
            {
                "course_id": course.id,
                "course_name": course.name,
                "enrolled_count": enrolled_count,
                "completed_count": completed_count,
                "completion_rate": (
                    round(completed_count / enrolled_count, 4)
                    if enrolled_count
                    else 0.0
                ),
            }
        )
    return stats


def mandatory_gap_analysis(db: Session, today: date | None = None) -> list[dict]:
    """Find active employees who lack a current record for a mandatory course.

    An employee has a gap when they have never completed a given mandatory, active course,
    or their most recent completion has expired.

    Args:
        db: The active database session.
        today: The reference date. Defaults to :func:`date.today`.

    Returns:
        Dicts with ``employee_id``, ``employee_name``, ``course_id``, ``course_name`` and
        ``reason`` ("never completed" or "certification expired").
    """
    reference = today or date.today()

    mandatory_courses = db.scalars(
        select(TrainingCourse).where(
            TrainingCourse.is_mandatory.is_(True), TrainingCourse.is_active.is_(True)
        )
    ).all()
    if not mandatory_courses:
        return []

    active_employees = db.scalars(
        select(Employee).where(Employee.status == EmployeeStatus.ACTIVE.value)
    ).all()

    gaps: list[dict] = []
    for course in mandatory_courses:
        records = db.scalars(
            select(TrainingRecord).where(TrainingRecord.training_course_id == course.id)
        ).all()
        best_by_employee: dict[int, TrainingRecord] = {}
        for record in records:
            current = best_by_employee.get(record.employee_id)
            if current is None or record.completed_on > current.completed_on:
                best_by_employee[record.employee_id] = record

        for employee in active_employees:
            record = best_by_employee.get(employee.id)
            if record is None:
                reason = "never completed"
            elif record.expires_on is not None and record.expires_on < reference:
                reason = "certification expired"
            else:
                continue
            gaps.append(
                {
                    "employee_id": employee.id,
                    "employee_name": employee.full_name,
                    "course_id": course.id,
                    "course_name": course.name,
                    "reason": reason,
                }
            )
    return gaps
