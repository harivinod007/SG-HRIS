"""Employee lifecycle services: onboarding/offboarding case creation, checklist
materialisation, clearance and outstanding-item computation.

No FastAPI imports live here. The one condition this module cannot silently absorb —
an employee who already has an open case of the requested type — is surfaced as
:class:`DuplicateCaseError`; routers translate it into an HTTP 409.
"""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.lifecycle import (
    AssetAssignment,
    CaseStatus,
    CaseType,
    ExitClearanceItem,
    LifecycleCase,
    LifecycleChecklistTemplate,
    LifecycleTask,
    OwningDepartment,
    TaskStatus,
)
from app.models.workflow import Notification, NotificationSeverity

#: Case statuses that count as "already open" for duplicate-case detection.
_OPEN_STATUSES = (CaseStatus.OPEN.value, CaseStatus.IN_PROGRESS.value)


class DuplicateCaseError(Exception):
    """Raised when an employee already has an open case of the requested type."""

    def __init__(
        self, employee: Employee, case_type: str, existing: LifecycleCase
    ) -> None:
        """Build the error.

        Args:
            employee: The employee the new case was requested for.
            case_type: The case type that already has an open case.
            existing: The existing open case.
        """
        self.employee = employee
        self.case_type = case_type
        self.existing = existing
        super().__init__(
            f"Employee {employee.id} already has an open {case_type} case "
            f"(case {existing.id})"
        )


def _existing_open_case(
    db: Session, employee_id: int, case_type: str
) -> LifecycleCase | None:
    """Return an employee's already-open case of a given type, if any.

    Args:
        db: The active database session.
        employee_id: The employee to check.
        case_type: The case type to look for.

    Returns:
        The open case, or None when there isn't one.
    """
    return db.scalar(
        select(LifecycleCase).where(
            LifecycleCase.employee_id == employee_id,
            LifecycleCase.case_type == case_type,
            LifecycleCase.status.in_(_OPEN_STATUSES),
        )
    )


def materialise_tasks(
    db: Session, case: LifecycleCase, employee: Employee
) -> list[LifecycleTask]:
    """Materialise every active checklist template for a case's type onto the case.

    Args:
        db: The active database session.
        case: The lifecycle case tasks are being materialised onto. Must already be
            flushed (have an id).
        employee: The case's employee, used to auto-assign MANAGER-owned tasks.

    Returns:
        The created tasks, in template sort order. Empty when no active templates exist
        for the case type — a valid state, never an error.
    """
    templates = db.scalars(
        select(LifecycleChecklistTemplate)
        .where(
            LifecycleChecklistTemplate.case_type == case.case_type,
            LifecycleChecklistTemplate.is_active.is_(True),
        )
        .order_by(LifecycleChecklistTemplate.sort_order, LifecycleChecklistTemplate.id)
    ).all()

    tasks: list[LifecycleTask] = []
    for template in templates:
        task = LifecycleTask(
            lifecycle_case_id=case.id,
            title=template.title,
            description=template.description,
            owning_department=template.owning_department,
            assignee_id=(
                employee.manager_id
                if template.owning_department == OwningDepartment.MANAGER.value
                else None
            ),
            due_date=case.start_date + timedelta(days=template.due_day_offset),
            status=TaskStatus.PENDING.value,
            sort_order=template.sort_order,
        )
        db.add(task)
        tasks.append(task)
    db.flush()
    return tasks


def _materialise_clearance_items(
    db: Session, case: LifecycleCase, tasks: list[LifecycleTask]
) -> list[ExitClearanceItem]:
    """Create one departmental sign-off record per distinct department in an offboarding case.

    Args:
        db: The active database session.
        case: The offboarding case.
        tasks: The tasks just materialised onto the case.

    Returns:
        The created clearance items, one per distinct owning department represented in
        ``tasks``. Empty when ``tasks`` is empty.
    """
    departments: list[str] = []
    for task in tasks:
        if task.owning_department not in departments:
            departments.append(task.owning_department)

    items: list[ExitClearanceItem] = []
    for department in departments:
        item = ExitClearanceItem(
            lifecycle_case_id=case.id,
            department=department,
            description=f"{department} clearance sign-off",
            is_cleared=False,
        )
        db.add(item)
        items.append(item)
    db.flush()
    return items


def _notify_it_and_manager(
    db: Session, case: LifecycleCase, employee: Employee, verb: str
) -> None:
    """Raise notifications to IT and the hiring manager (or HR when there is none).

    Args:
        db: The active database session.
        case: The lifecycle case just opened.
        employee: The employee the case is for.
        verb: A lower-case word ("onboarding"/"offboarding") for the notification text.
    """
    db.add(
        Notification(
            recipient_role=OwningDepartment.IT.value,
            entity_type="LifecycleCase",
            entity_id=case.id,
            title=f"New {verb} case for {employee.full_name}",
            message=(
                f"{verb.capitalize()} case #{case.id} was opened for {employee.full_name} "
                f"({employee.staff_no}). IT checklist items are due starting {case.start_date}."
            ),
            severity=NotificationSeverity.INFO.value,
            due_date=case.start_date,
        )
    )

    if employee.manager_id is not None:
        db.add(
            Notification(
                recipient_employee_id=employee.manager_id,
                entity_type="LifecycleCase",
                entity_id=case.id,
                title=f"New {verb} case for {employee.full_name}",
                message=(
                    f"{verb.capitalize()} case #{case.id} was opened for your report "
                    f"{employee.full_name} ({employee.staff_no})."
                ),
                severity=NotificationSeverity.INFO.value,
                due_date=case.start_date,
            )
        )
    else:
        db.add(
            Notification(
                recipient_role="HR_MANAGER",
                entity_type="LifecycleCase",
                entity_id=case.id,
                title=f"New {verb} case for {employee.full_name}",
                message=(
                    f"{verb.capitalize()} case #{case.id} was opened for {employee.full_name} "
                    f"({employee.staff_no}), who has no hiring manager on file."
                ),
                severity=NotificationSeverity.INFO.value,
                due_date=case.start_date,
            )
        )
    db.flush()


def open_onboarding_case(db: Session, employee: Employee) -> LifecycleCase:
    """Open an onboarding case for a newly hired employee.

    Materialises every active ONBOARDING checklist template onto the case with
    ``due_date = employee.join_date + template.due_day_offset`` and notifies IT plus the
    hiring manager (or HR, when the employee has no manager). Uses ``db.flush()`` only —
    the caller owns the transaction.

    Args:
        db: The active database session.
        employee: The newly created employee. Must already be flushed (have an id).

    Returns:
        The created :class:`LifecycleCase`. Never raises for a template-less case: a case
        with zero materialised tasks is still created; callers flag it empty in the response.

    Raises:
        DuplicateCaseError: If the employee already has an open ONBOARDING case.
    """
    existing = _existing_open_case(db, employee.id, CaseType.ONBOARDING.value)
    if existing is not None:
        raise DuplicateCaseError(employee, CaseType.ONBOARDING.value, existing)

    case = LifecycleCase(
        employee_id=employee.id,
        case_type=CaseType.ONBOARDING.value,
        status=CaseStatus.OPEN.value,
        start_date=employee.join_date,
    )
    db.add(case)
    db.flush()

    materialise_tasks(db, case, employee)
    _notify_it_and_manager(db, case, employee, "onboarding")
    return case


def open_offboarding_case(db: Session, employee: Employee) -> LifecycleCase:
    """Open an offboarding case for a departing employee.

    Same shape as :func:`open_onboarding_case`: materialises every active OFFBOARDING
    checklist template, creates one departmental clearance sign-off per distinct owning
    department represented in those tasks, and notifies IT plus the hiring manager (or HR).

    Args:
        db: The active database session.
        employee: The departing employee.

    Returns:
        The created :class:`LifecycleCase`.

    Raises:
        DuplicateCaseError: If the employee already has an open OFFBOARDING case.
    """
    existing = _existing_open_case(db, employee.id, CaseType.OFFBOARDING.value)
    if existing is not None:
        raise DuplicateCaseError(employee, CaseType.OFFBOARDING.value, existing)

    case = LifecycleCase(
        employee_id=employee.id,
        case_type=CaseType.OFFBOARDING.value,
        status=CaseStatus.OPEN.value,
        start_date=employee.exit_date or date.today(),
    )
    db.add(case)
    db.flush()

    tasks = materialise_tasks(db, case, employee)
    _materialise_clearance_items(db, case, tasks)
    _notify_it_and_manager(db, case, employee, "offboarding")
    return case


def clearance_state(db: Session, case: LifecycleCase) -> list[dict]:
    """Return per-department sign-off progress for a lifecycle case.

    Args:
        db: The active database session.
        case: The lifecycle case.

    Returns:
        A list of dicts, one per distinct department, each with ``department``, ``total``,
        ``cleared``, ``pending`` and ``is_clear`` keys. Empty when no clearance items exist.
    """
    items = db.scalars(
        select(ExitClearanceItem).where(ExitClearanceItem.lifecycle_case_id == case.id)
    ).all()

    by_department: dict[str, list[ExitClearanceItem]] = {}
    for item in items:
        by_department.setdefault(item.department, []).append(item)

    result: list[dict] = []
    for department, dept_items in by_department.items():
        cleared = sum(1 for item in dept_items if item.is_cleared)
        total = len(dept_items)
        result.append(
            {
                "department": department,
                "total": total,
                "cleared": cleared,
                "pending": total - cleared,
                "is_clear": cleared == total,
            }
        )
    return result


def outstanding_items(db: Session, case: LifecycleCase) -> list[str]:
    """Return the names of every item blocking a case's closure.

    Combines unreturned assets currently assigned to the case's employee with uncleared
    departmental sign-off items, each named so a 409 detail can list them directly.

    Args:
        db: The active database session.
        case: The lifecycle case.

    Returns:
        Human-readable names of outstanding assets and clearance items. Empty when the case
        is clear to close.
    """
    items: list[str] = []

    assignments = db.scalars(
        select(AssetAssignment).where(
            AssetAssignment.employee_id == case.employee_id,
            AssetAssignment.returned_at.is_(None),
        )
    ).all()
    for assignment in assignments:
        asset = assignment.asset
        name = (
            f"{asset.name} ({asset.asset_tag})"
            if asset
            else f"asset assignment {assignment.id}"
        )
        items.append(f"Unreturned asset: {name}")

    clearance_items = db.scalars(
        select(ExitClearanceItem).where(
            ExitClearanceItem.lifecycle_case_id == case.id,
            ExitClearanceItem.is_cleared.is_(False),
        )
    ).all()
    for item in clearance_items:
        items.append(f"Outstanding clearance: {item.description}")

    return items
