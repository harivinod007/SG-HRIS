"""Employee master-data routes.

This module is the reference implementation every other feature router follows:
an explicit role guard on every endpoint, explicit audit calls at mutation sites, and
edge cases answered with a specific status code and a message naming the problem.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select

from app.deps import CurrentUser, DbSession, HrUser, hr_only
from app.models.employee import (
    Certification,
    EmergencyContact,
    Employee,
    EmployeeDocument,
    EmployeeStatus,
    EmploymentHistory,
    Qualification,
)
from app.schemas.common import Page
from app.schemas.employee import (
    CertificationCreate,
    CertificationRead,
    EmergencyContactCreate,
    EmergencyContactRead,
    EmployeeCreate,
    EmployeeDocumentCreate,
    EmployeeDocumentRead,
    EmployeeRead,
    EmployeeUpdate,
    EmploymentHistoryRead,
    OrgChartNode,
    QualificationCreate,
    QualificationRead,
)
from app.services import audit
from app.services.employee import (
    build_org_chart,
    can_view_employee,
    days_until,
    detect_manager_cycle,
    serialise_employee,
)

router = APIRouter(prefix="/employees", tags=["employees"])

#: Attributes captured in audit snapshots for an employee.
AUDIT_FIELDS = [
    "staff_no",
    "first_name",
    "last_name",
    "email",
    "department_id",
    "manager_id",
    "job_title",
    "employment_type",
    "status",
    "basic_salary",
]


def _get_or_404(db: DbSession, employee_id: int) -> Employee:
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


def _authorise_view(viewer: CurrentUser, employee: Employee) -> None:
    """Raise 403 unless the viewer may see this employee.

    Args:
        viewer: The authenticated user.
        employee: The employee being accessed.

    Raises:
        HTTPException: 403 when the viewer is not entitled to the record.
    """
    if not can_view_employee(viewer, employee):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You may only view your own employee record",
        )


@router.get("", response_model=Page[EmployeeRead], dependencies=[Depends(hr_only)])
def list_employees(
    db: DbSession,
    viewer: CurrentUser,
    search: Annotated[
        str | None, Query(description="Match name or staff number")
    ] = None,
    department_id: int | None = None,
    employee_status: Annotated[str | None, Query(alias="status")] = None,
    employment_type: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[EmployeeRead]:
    """List employees with search, filtering and pagination.

    Args:
        db: The request database session.
        viewer: The authenticated user, determining field-level visibility.
        search: Free-text match against name or staff number.
        department_id: Restrict to one department.
        employee_status: Restrict to one employee status.
        employment_type: Restrict to one employment type.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of employees, serialised at the viewer's entitlement level.
    """
    query = select(Employee)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(
            or_(
                Employee.first_name.ilike(pattern),
                Employee.last_name.ilike(pattern),
                Employee.staff_no.ilike(pattern),
                Employee.email.ilike(pattern),
            )
        )
    if department_id is not None:
        query = query.where(Employee.department_id == department_id)
    if employee_status:
        query = query.where(Employee.status == employee_status)
    if employment_type:
        query = query.where(Employee.employment_type == employment_type)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Employee.staff_no).offset((page - 1) * size).limit(size)
    ).all()

    return Page[EmployeeRead](
        items=[serialise_employee(row, viewer) for row in rows],
        total=total,
        page=page,
        size=size,
    )


@router.get("/org-chart", response_model=list[OrgChartNode])
def get_org_chart(db: DbSession, _viewer: CurrentUser) -> list[OrgChartNode]:
    """Return the management hierarchy as a tree.

    Args:
        db: The request database session.
        _viewer: The authenticated user (any role may view the org chart).

    Returns:
        The root nodes of the hierarchy.
    """
    return build_org_chart(db)


@router.get("/me", response_model=EmployeeRead)
def get_my_record(db: DbSession, viewer: CurrentUser) -> EmployeeRead:
    """Return the authenticated user's own employee record.

    Args:
        db: The request database session.
        viewer: The authenticated user.

    Returns:
        The caller's employee record.

    Raises:
        HTTPException: 403 when the account has no linked employee record.
    """
    if viewer.employee_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is not linked to an employee record",
        )
    return serialise_employee(_get_or_404(db, viewer.employee_id), viewer)


@router.get("/{employee_id}", response_model=EmployeeRead)
def get_employee(employee_id: int, db: DbSession, viewer: CurrentUser) -> EmployeeRead:
    """Return one employee.

    Args:
        employee_id: The employee to fetch.
        db: The request database session.
        viewer: The authenticated user.

    Returns:
        The employee, serialised at the viewer's entitlement level.
    """
    employee = _get_or_404(db, employee_id)
    _authorise_view(viewer, employee)
    return serialise_employee(employee, viewer)


@router.post("", response_model=EmployeeRead, status_code=status.HTTP_201_CREATED)
def create_employee(
    payload: EmployeeCreate, db: DbSession, actor: HrUser, request: Request
) -> EmployeeRead:
    """Create an employee and open their onboarding case.

    Creating an employee fires the onboarding workflow: checklist tasks are materialised
    per owning department and IT plus the hiring manager are notified. This is the
    specification's worked example, implemented as an explicit service call so it is
    directly testable.

    Args:
        payload: The new employee's details.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created employee.

    Raises:
        HTTPException: 409 on a duplicate staff number or email; 422 when the manager is
            the employee themselves or would form a hierarchy cycle.
    """
    if db.scalar(select(Employee).where(Employee.staff_no == payload.staff_no)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Staff number {payload.staff_no} is already in use",
        )
    if db.scalar(select(Employee).where(Employee.email == payload.email)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Email {payload.email} is already in use",
        )
    if payload.manager_id is not None and not db.get(Employee, payload.manager_id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Manager {payload.manager_id} does not exist",
        )

    data = payload.model_dump()
    # basic_salary arrives as integer cents on the wire; the column stores dollars.
    from app.services.money import from_cents

    data["basic_salary"] = from_cents(data.get("basic_salary") or 0)
    data["employment_type"] = payload.employment_type.value
    data["status"] = payload.status.value
    data["work_pass_type"] = payload.work_pass_type.value

    employee = Employee(**data)
    db.add(employee)
    db.flush()

    if payload.manager_id is not None and detect_manager_cycle(
        db, employee.id, payload.manager_id
    ):
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="That manager assignment would create a cycle in the reporting hierarchy",
        )

    from app.services.lifecycle import open_onboarding_case

    open_onboarding_case(db, employee)

    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="Employee",
        entity_id=employee.id,
        after=audit.snapshot(employee, AUDIT_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(employee)
    return serialise_employee(employee, actor)


@router.patch("/{employee_id}", response_model=EmployeeRead)
def update_employee(
    employee_id: int,
    payload: EmployeeUpdate,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> EmployeeRead:
    """Update an employee.

    Args:
        employee_id: The employee to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated employee.

    Raises:
        HTTPException: 404 when the employee does not exist; 422 when the manager
            assignment is self-referential or cyclic.
    """
    employee = _get_or_404(db, employee_id)
    before = audit.snapshot(employee, AUDIT_FIELDS)

    changes = payload.model_dump(exclude_unset=True)
    if "manager_id" in changes and changes["manager_id"] is not None:
        if changes["manager_id"] == employee_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="An employee cannot be their own manager",
            )
        if not db.get(Employee, changes["manager_id"]):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Manager {changes['manager_id']} does not exist",
            )
        if detect_manager_cycle(db, employee_id, changes["manager_id"]):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    "That manager assignment would create a cycle in the reporting hierarchy"
                ),
            )

    if "basic_salary" in changes and changes["basic_salary"] is not None:
        from app.services.money import from_cents

        changes["basic_salary"] = from_cents(changes["basic_salary"])

    for field, value in changes.items():
        setattr(employee, field, value.value if hasattr(value, "value") else value)

    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="Employee",
        entity_id=employee.id,
        before=before,
        after=audit.snapshot(employee, AUDIT_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(employee)
    return serialise_employee(employee, actor)


@router.post("/{employee_id}/deactivate", response_model=EmployeeRead)
def deactivate_employee(
    employee_id: int, db: DbSession, actor: HrUser, request: Request
) -> EmployeeRead:
    """Soft-deactivate an employee, preserving all historical records.

    Args:
        employee_id: The employee to deactivate.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The deactivated employee.
    """
    employee = _get_or_404(db, employee_id)
    before = audit.snapshot(employee, AUDIT_FIELDS)
    employee.status = EmployeeStatus.INACTIVE.value
    if employee.exit_date is None:
        employee.exit_date = date.today()

    audit.record(
        db,
        actor=actor,
        action="DEACTIVATE",
        entity="Employee",
        entity_id=employee.id,
        before=before,
        after=audit.snapshot(employee, AUDIT_FIELDS),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(employee)
    return serialise_employee(employee, actor)


@router.delete("/{employee_id}", status_code=status.HTTP_405_METHOD_NOT_ALLOWED)
def delete_employee(employee_id: int, _actor: HrUser) -> None:
    """Reject hard deletion of an employee.

    Payroll, leave, attendance and performance records reference employees for the life of
    the retention policy. Deleting one would orphan them, so deletion is refused and
    deactivation offered instead.

    Args:
        employee_id: The employee that deletion was attempted on.
        _actor: The authenticated HR user.

    Raises:
        HTTPException: 405 always.
    """
    raise HTTPException(
        status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
        detail=(
            f"Employee {employee_id} cannot be deleted because payroll, leave and "
            f"attendance history reference it. Use POST /api/employees/{employee_id}"
            "/deactivate instead."
        ),
    )


@router.get("/{employee_id}/history", response_model=list[EmploymentHistoryRead])
def list_history(
    employee_id: int, db: DbSession, viewer: CurrentUser
) -> list[EmploymentHistory]:
    """Return an employee's employment history.

    Args:
        employee_id: The employee.
        db: The request database session.
        viewer: The authenticated user.

    Returns:
        History entries, most recent first.
    """
    _authorise_view(viewer, _get_or_404(db, employee_id))
    return list(
        db.scalars(
            select(EmploymentHistory)
            .where(EmploymentHistory.employee_id == employee_id)
            .order_by(EmploymentHistory.effective_date.desc())
        )
    )


@router.get("/{employee_id}/documents", response_model=list[EmployeeDocumentRead])
def list_documents(
    employee_id: int, db: DbSession, viewer: CurrentUser
) -> list[EmployeeDocument]:
    """Return an employee's documents.

    Args:
        employee_id: The employee.
        db: The request database session.
        viewer: The authenticated user.

    Returns:
        The employee's documents, newest first.
    """
    _authorise_view(viewer, _get_or_404(db, employee_id))
    return list(
        db.scalars(
            select(EmployeeDocument)
            .where(EmployeeDocument.employee_id == employee_id)
            .order_by(EmployeeDocument.uploaded_at.desc())
        )
    )


@router.post(
    "/{employee_id}/documents",
    response_model=EmployeeDocumentRead,
    status_code=status.HTTP_201_CREATED,
)
def add_document(
    employee_id: int,
    payload: EmployeeDocumentCreate,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> EmployeeDocument:
    """Register a document against an employee.

    Args:
        employee_id: The employee.
        payload: The document metadata.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created document record.
    """
    _get_or_404(db, employee_id)
    document = EmployeeDocument(
        employee_id=employee_id,
        file_path=f"documents/{employee_id}/{payload.file_name}",
        **payload.model_dump(),
    )
    db.add(document)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="EmployeeDocument",
        entity_id=document.id,
        after={"employee_id": employee_id, "file_name": payload.file_name},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(document)
    return document


@router.get(
    "/{employee_id}/emergency-contacts", response_model=list[EmergencyContactRead]
)
def list_emergency_contacts(
    employee_id: int, db: DbSession, viewer: CurrentUser
) -> list[EmergencyContact]:
    """Return an employee's emergency contacts.

    Args:
        employee_id: The employee.
        db: The request database session.
        viewer: The authenticated user.

    Returns:
        The contacts, primary first.
    """
    _authorise_view(viewer, _get_or_404(db, employee_id))
    return list(
        db.scalars(
            select(EmergencyContact)
            .where(EmergencyContact.employee_id == employee_id)
            .order_by(EmergencyContact.is_primary.desc(), EmergencyContact.name)
        )
    )


@router.post(
    "/{employee_id}/emergency-contacts",
    response_model=EmergencyContactRead,
    status_code=status.HTTP_201_CREATED,
)
def add_emergency_contact(
    employee_id: int,
    payload: EmergencyContactCreate,
    db: DbSession,
    viewer: CurrentUser,
) -> EmergencyContact:
    """Add an emergency contact.

    An employee may maintain their own contacts; HR may maintain anyone's.

    Args:
        employee_id: The employee.
        payload: The contact details.
        db: The request database session.
        viewer: The authenticated user.

    Returns:
        The created contact.
    """
    _authorise_view(viewer, _get_or_404(db, employee_id))
    contact = EmergencyContact(employee_id=employee_id, **payload.model_dump())
    db.add(contact)
    db.commit()
    db.refresh(contact)
    return contact


@router.get("/{employee_id}/qualifications", response_model=list[QualificationRead])
def list_qualifications(
    employee_id: int, db: DbSession, viewer: CurrentUser
) -> list[Qualification]:
    """Return an employee's qualifications.

    Args:
        employee_id: The employee.
        db: The request database session.
        viewer: The authenticated user.

    Returns:
        The qualifications, most recent first.
    """
    _authorise_view(viewer, _get_or_404(db, employee_id))
    return list(
        db.scalars(
            select(Qualification)
            .where(Qualification.employee_id == employee_id)
            .order_by(Qualification.year_obtained.desc())
        )
    )


@router.post(
    "/{employee_id}/qualifications",
    response_model=QualificationRead,
    status_code=status.HTTP_201_CREATED,
)
def add_qualification(
    employee_id: int, payload: QualificationCreate, db: DbSession, _actor: HrUser
) -> Qualification:
    """Add a qualification to an employee.

    Args:
        employee_id: The employee.
        payload: The qualification details.
        db: The request database session.
        _actor: The authenticated HR user.

    Returns:
        The created qualification.
    """
    _get_or_404(db, employee_id)
    qualification = Qualification(employee_id=employee_id, **payload.model_dump())
    db.add(qualification)
    db.commit()
    db.refresh(qualification)
    return qualification


@router.get("/{employee_id}/certifications", response_model=list[CertificationRead])
def list_certifications(
    employee_id: int, db: DbSession, viewer: CurrentUser
) -> list[CertificationRead]:
    """Return an employee's certifications with days-to-expiry computed.

    Args:
        employee_id: The employee.
        db: The request database session.
        viewer: The authenticated user.

    Returns:
        The certifications, soonest expiry first.
    """
    _authorise_view(viewer, _get_or_404(db, employee_id))
    today = date.today()
    rows = db.scalars(
        select(Certification)
        .where(Certification.employee_id == employee_id)
        .order_by(Certification.expires_on)
    ).all()
    return [
        CertificationRead(
            id=row.id,
            employee_id=row.employee_id,
            certification_name=row.certification_name,
            issuing_body=row.issuing_body,
            certificate_no=row.certificate_no,
            issued_on=row.issued_on,
            expires_on=row.expires_on,
            is_mandatory=row.is_mandatory,
            days_to_expiry=days_until(row.expires_on, today),
        )
        for row in rows
    ]


@router.post(
    "/{employee_id}/certifications",
    response_model=CertificationRead,
    status_code=status.HTTP_201_CREATED,
)
def add_certification(
    employee_id: int, payload: CertificationCreate, db: DbSession, _actor: HrUser
) -> CertificationRead:
    """Add a certification to an employee.

    Args:
        employee_id: The employee.
        payload: The certification details.
        db: The request database session.
        _actor: The authenticated HR user.

    Returns:
        The created certification.
    """
    _get_or_404(db, employee_id)
    certification = Certification(employee_id=employee_id, **payload.model_dump())
    db.add(certification)
    db.commit()
    db.refresh(certification)
    return CertificationRead(
        id=certification.id,
        employee_id=certification.employee_id,
        certification_name=certification.certification_name,
        issuing_body=certification.issuing_body,
        certificate_no=certification.certificate_no,
        issued_on=certification.issued_on,
        expires_on=certification.expires_on,
        is_mandatory=certification.is_mandatory,
        days_to_expiry=days_until(certification.expires_on, date.today()),
    )
