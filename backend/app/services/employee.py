"""Employee master-data services: visibility rules, hierarchy and serialisation."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.deps import can_view_sensitive
from app.models.employee import Employee, EmployeeStatus
from app.models.user import User
from app.schemas.employee import EmployeeRead, EmployeeSensitiveRead, OrgChartNode
from app.security import HR_ROLES, Role


def can_view_employee(viewer: User, employee: Employee) -> bool:
    """Return whether a user may view a given employee's record.

    HR roles and ADMIN see everyone. A MANAGER sees their own direct reports. Every other
    role sees only their own record.

    Args:
        viewer: The authenticated user.
        employee: The employee being requested.

    Returns:
        True when access is permitted.
    """
    if viewer.role in {role.value for role in HR_ROLES}:
        return True
    if viewer.employee_id == employee.id:
        return True
    if viewer.role == Role.MANAGER.value and employee.manager_id == viewer.employee_id:
        return True
    return False


def serialise_employee(employee: Employee, viewer: User) -> EmployeeRead:
    """Serialise an employee at the detail level the viewer is entitled to.

    Args:
        employee: The employee to serialise.
        viewer: The authenticated user.

    Returns:
        :class:`EmployeeSensitiveRead` for privileged roles, otherwise the masked
        :class:`EmployeeRead`.
    """
    common = {
        "id": employee.id,
        "staff_no": employee.staff_no,
        "first_name": employee.first_name,
        "last_name": employee.last_name,
        "full_name": employee.full_name,
        "email": employee.email,
        "phone": employee.phone,
        "masked_nric": employee.masked_nric,
        "department_id": employee.department_id,
        "department_name": employee.department.name if employee.department else None,
        "manager_id": employee.manager_id,
        "manager_name": employee.manager.full_name if employee.manager else None,
        "job_title": employee.job_title,
        "employment_type": employee.employment_type,
        "status": employee.status,
        "join_date": employee.join_date,
        "probation_end_date": employee.probation_end_date,
        "contract_end_date": employee.contract_end_date,
        "exit_date": employee.exit_date,
        "work_pass_type": employee.work_pass_type,
        "work_pass_expiry": employee.work_pass_expiry,
    }

    if can_view_sensitive(viewer):
        return EmployeeSensitiveRead(
            **common,
            nric_fin=employee.nric_fin,
            date_of_birth=employee.date_of_birth,
            nationality=employee.nationality,
            basic_salary=employee.basic_salary,
            bank_code=employee.bank_code,
            bank_branch_code=employee.bank_branch_code,
            bank_account_no=employee.bank_account_no,
            payroll_group_id=employee.payroll_group_id,
        )
    return EmployeeRead(**common)


def detect_manager_cycle(
    db: Session, employee_id: int, proposed_manager_id: int
) -> bool:
    """Return whether setting a manager would create a cycle in the hierarchy.

    Walks up from the proposed manager looking for the employee. The walk is bounded by the
    employee count so a pre-existing cycle in the data cannot hang the request.

    Args:
        db: The active database session.
        employee_id: The employee whose manager is being set.
        proposed_manager_id: The candidate manager.

    Returns:
        True when the assignment would create a cycle.
    """
    if employee_id == proposed_manager_id:
        return True

    max_depth = db.scalar(select(func.count(Employee.id))) or 0
    current_id: int | None = proposed_manager_id
    for _ in range(max_depth + 1):
        if current_id is None:
            return False
        if current_id == employee_id:
            return True
        current_id = db.scalar(
            select(Employee.manager_id).where(Employee.id == current_id)
        )
    return True


def build_org_chart(db: Session) -> list[OrgChartNode]:
    """Build the management hierarchy as a forest of trees.

    An employee whose manager is INACTIVE keeps their subtree — dropping it would silently
    hide whole reporting lines. Any employee not reachable from a root (for example one
    caught in a legacy cycle) is appended at the top level rather than being lost.

    Args:
        db: The active database session.

    Returns:
        The root nodes of the hierarchy.
    """
    employees = list(db.scalars(select(Employee).order_by(Employee.staff_no)))

    nodes: dict[int, OrgChartNode] = {
        employee.id: OrgChartNode(
            id=employee.id,
            staff_no=employee.staff_no,
            full_name=employee.full_name,
            job_title=employee.job_title,
            department_name=employee.department.name if employee.department else None,
            status=employee.status,
        )
        for employee in employees
    }

    roots: list[OrgChartNode] = []
    attached: set[int] = set()
    for employee in employees:
        node = nodes[employee.id]
        parent = nodes.get(employee.manager_id) if employee.manager_id else None
        if parent is not None and parent is not node:
            parent.reports.append(node)
            attached.add(employee.id)
        else:
            roots.append(node)

    # Safety net: surface anyone orphaned by a data cycle instead of dropping them.
    for employee in employees:
        if employee.id not in attached and nodes[employee.id] not in roots:
            roots.append(nodes[employee.id])

    return roots


def active_headcount(db: Session) -> int:
    """Return the number of employees who are not INACTIVE.

    Args:
        db: The active database session.

    Returns:
        The active headcount.
    """
    return (
        db.scalar(
            select(func.count(Employee.id)).where(
                Employee.status != EmployeeStatus.INACTIVE.value
            )
        )
        or 0
    )


def days_until(target: date | None, today: date) -> int | None:
    """Return whole days from ``today`` until ``target``.

    Args:
        target: The future date, or None.
        today: The reference date.

    Returns:
        The day count — negative when already past — or None when ``target`` is None.
    """
    if target is None:
        return None
    return (target - today).days
