"""Department routes."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select

from app.deps import CurrentUser, DbSession, HrUser, hr_only
from app.models.employee import Department, Employee, EmployeeStatus
from app.schemas.employee import DepartmentCreate, DepartmentRead, DepartmentUpdate
from app.services import audit

router = APIRouter(prefix="/departments", tags=["departments"])


def _serialise(department: Department, employee_count: int) -> DepartmentRead:
    """Build a department response including its active headcount.

    Args:
        department: The department.
        employee_count: Active employees in the department.

    Returns:
        The serialised department.
    """
    return DepartmentRead(
        id=department.id,
        name=department.name,
        code=department.code,
        description=department.description,
        head_employee_id=department.head_employee_id,
        employee_count=employee_count,
    )


@router.get("", response_model=list[DepartmentRead])
def list_departments(db: DbSession, _viewer: CurrentUser) -> list[DepartmentRead]:
    """List departments with their active headcounts.

    Args:
        db: The request database session.
        _viewer: The authenticated user (any role may read the department list).

    Returns:
        Every department, ordered by name.
    """
    counts = dict(
        db.execute(
            select(Employee.department_id, func.count(Employee.id))
            .where(Employee.status != EmployeeStatus.INACTIVE.value)
            .group_by(Employee.department_id)
        ).all()
    )
    departments = db.scalars(select(Department).order_by(Department.name)).all()
    return [_serialise(dept, counts.get(dept.id, 0)) for dept in departments]


@router.get("/{department_id}", response_model=DepartmentRead)
def get_department(
    department_id: int, db: DbSession, _viewer: CurrentUser
) -> DepartmentRead:
    """Return one department.

    Args:
        department_id: The department to fetch.
        db: The request database session.
        _viewer: The authenticated user.

    Returns:
        The department with its active headcount.

    Raises:
        HTTPException: 404 when no such department exists.
    """
    department = db.get(Department, department_id)
    if department is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Department {department_id} not found",
        )
    count = (
        db.scalar(
            select(func.count(Employee.id)).where(
                Employee.department_id == department_id,
                Employee.status != EmployeeStatus.INACTIVE.value,
            )
        )
        or 0
    )
    return _serialise(department, count)


@router.post("", response_model=DepartmentRead, status_code=status.HTTP_201_CREATED)
def create_department(
    payload: DepartmentCreate, db: DbSession, actor: HrUser, request: Request
) -> DepartmentRead:
    """Create a department.

    Args:
        payload: The department details.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created department.

    Raises:
        HTTPException: 409 when the name or code is already in use.
    """
    if db.scalar(select(Department).where(Department.code == payload.code)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Department code {payload.code} is already in use",
        )
    if db.scalar(select(Department).where(Department.name == payload.name)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Department name {payload.name} is already in use",
        )

    department = Department(**payload.model_dump())
    db.add(department)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="Department",
        entity_id=department.id,
        after={"name": department.name, "code": department.code},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(department)
    return _serialise(department, 0)


@router.patch(
    "/{department_id}", response_model=DepartmentRead, dependencies=[Depends(hr_only)]
)
def update_department(
    department_id: int, payload: DepartmentUpdate, db: DbSession, actor: HrUser
) -> DepartmentRead:
    """Update a department.

    Args:
        department_id: The department to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated HR user.

    Returns:
        The updated department.

    Raises:
        HTTPException: 404 when no such department exists.
    """
    department = db.get(Department, department_id)
    if department is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Department {department_id} not found",
        )
    before = {"name": department.name, "description": department.description}
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(department, field, value)

    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="Department",
        entity_id=department.id,
        before=before,
        after={"name": department.name, "description": department.description},
    )
    db.commit()
    db.refresh(department)
    count = (
        db.scalar(
            select(func.count(Employee.id)).where(
                Employee.department_id == department_id,
                Employee.status != EmployeeStatus.INACTIVE.value,
            )
        )
        or 0
    )
    return _serialise(department, count)
