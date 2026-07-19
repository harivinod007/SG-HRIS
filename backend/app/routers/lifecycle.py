"""Employee lifecycle routes: checklist templates, cases, tasks, clearance and assets.

Two router objects are exported. ``router`` covers lifecycle cases and their templates;
``assets_router`` is mounted separately (docs/CONTRACT.md §6 puts assets at ``/api/assets``,
not nested under ``/api/lifecycle``) even though the code lives in this module per the
build assignment.
"""

from datetime import date, datetime, timezone
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import func, select

from app.deps import DbSession, HrUser, ManagerOrHrUser
from app.models.employee import Employee
from app.models.lifecycle import (
    Asset,
    AssetAssignment,
    AssetStatus,
    CaseStatus,
    CaseType,
    ExitClearanceItem,
    LifecycleCase,
    LifecycleChecklistTemplate,
    LifecycleTask,
    TaskStatus,
)
from app.schemas.common import Page
from app.schemas.lifecycle import (
    AssetAssignmentRead,
    AssetCreate,
    AssetIssueRequest,
    AssetRead,
    AssetReturnRequest,
    AssetUpdate,
    ClearanceDepartmentStatus,
    ClearanceRead,
    LifecycleCaseCreate,
    LifecycleCaseRead,
    LifecycleChecklistTemplateCreate,
    LifecycleChecklistTemplateRead,
    LifecycleChecklistTemplateUpdate,
    LifecycleSummary,
    LifecycleTaskRead,
    LifecycleTaskUpdate,
)
from app.services import audit
from app.services.lifecycle import (
    DuplicateCaseError,
    clearance_state,
    open_offboarding_case,
    open_onboarding_case,
    outstanding_items,
)

router = APIRouter(prefix="/lifecycle", tags=["lifecycle"])
assets_router = APIRouter(prefix="/assets", tags=["assets"])


def _get_template_or_404(db: DbSession, template_id: int) -> LifecycleChecklistTemplate:
    """Fetch a checklist template or raise a 404 naming the id.

    Args:
        db: The request database session.
        template_id: The template to fetch.

    Returns:
        The template.

    Raises:
        HTTPException: 404 when no such template exists.
    """
    template = db.get(LifecycleChecklistTemplate, template_id)
    if template is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Checklist template {template_id} not found",
        )
    return template


def _get_case_or_404(db: DbSession, case_id: int) -> LifecycleCase:
    """Fetch a lifecycle case or raise a 404 naming the id.

    Args:
        db: The request database session.
        case_id: The case to fetch.

    Returns:
        The case.

    Raises:
        HTTPException: 404 when no such case exists.
    """
    case = db.get(LifecycleCase, case_id)
    if case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lifecycle case {case_id} not found",
        )
    return case


def _get_task_or_404(db: DbSession, task_id: int) -> LifecycleTask:
    """Fetch a checklist task or raise a 404 naming the id.

    Args:
        db: The request database session.
        task_id: The task to fetch.

    Returns:
        The task.

    Raises:
        HTTPException: 404 when no such task exists.
    """
    task = db.get(LifecycleTask, task_id)
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lifecycle task {task_id} not found",
        )
    return task


def _serialise_case(case: LifecycleCase) -> LifecycleCaseRead:
    """Build a case response including its materialised tasks and empty flag.

    Args:
        case: The lifecycle case.

    Returns:
        The serialised case.
    """
    tasks = sorted(case.tasks, key=lambda t: (t.sort_order, t.id))
    return LifecycleCaseRead(
        id=case.id,
        employee_id=case.employee_id,
        employee_name=case.employee.full_name if case.employee else None,
        case_type=case.case_type,
        status=case.status,
        start_date=case.start_date,
        target_date=case.target_date,
        completed_at=case.completed_at,
        notes=case.notes,
        task_count=len(tasks),
        is_empty=len(tasks) == 0,
        tasks=[LifecycleTaskRead.model_validate(task) for task in tasks],
    )


def _serialise_asset(asset: Asset) -> AssetRead:
    """Build an asset response including its current (unreturned) assignment, if any.

    Args:
        asset: The asset.

    Returns:
        The serialised asset.
    """
    current = next((a for a in asset.assignments if a.returned_at is None), None)
    return AssetRead(
        id=asset.id,
        asset_tag=asset.asset_tag,
        name=asset.name,
        category=asset.category,
        serial_no=asset.serial_no,
        purchase_date=asset.purchase_date,
        purchase_cost=asset.purchase_cost,
        notes=asset.notes,
        status=asset.status,
        current_assignment=(
            AssetAssignmentRead(
                id=current.id,
                asset_id=current.asset_id,
                employee_id=current.employee_id,
                employee_name=current.employee.full_name if current.employee else None,
                issued_at=current.issued_at,
                due_return_date=current.due_return_date,
                returned_at=current.returned_at,
                condition_on_issue=current.condition_on_issue,
                condition_on_return=current.condition_on_return,
            )
            if current
            else None
        ),
    )


# ---------------------------------------------------------------------------
# Checklist templates
# ---------------------------------------------------------------------------


@router.get("/templates", response_model=list[LifecycleChecklistTemplateRead])
def list_templates(
    db: DbSession,
    _actor: HrUser,
    case_type: CaseType | None = None,
    include_inactive: bool = False,
) -> list[LifecycleChecklistTemplate]:
    """List checklist templates.

    Args:
        db: The request database session.
        _actor: The authenticated HR user.
        case_type: Restrict to one case type.
        include_inactive: When False (the default), only active templates are returned.

    Returns:
        The matching templates, ordered by case type then sort order.
    """
    query = select(LifecycleChecklistTemplate)
    if case_type is not None:
        query = query.where(LifecycleChecklistTemplate.case_type == case_type.value)
    if not include_inactive:
        query = query.where(LifecycleChecklistTemplate.is_active.is_(True))
    query = query.order_by(
        LifecycleChecklistTemplate.case_type, LifecycleChecklistTemplate.sort_order
    )
    return list(db.scalars(query))


@router.post(
    "/templates",
    response_model=LifecycleChecklistTemplateRead,
    status_code=status.HTTP_201_CREATED,
)
def create_template(
    payload: LifecycleChecklistTemplateCreate,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> LifecycleChecklistTemplate:
    """Create a checklist template.

    Args:
        payload: The template details.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created template.
    """
    data = payload.model_dump()
    data["case_type"] = payload.case_type.value
    data["owning_department"] = payload.owning_department.value
    template = LifecycleChecklistTemplate(**data)
    db.add(template)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="LifecycleChecklistTemplate",
        entity_id=template.id,
        after=audit.snapshot(template, list(data.keys())),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(template)
    return template


@router.patch("/templates/{template_id}", response_model=LifecycleChecklistTemplateRead)
def update_template(
    template_id: int,
    payload: LifecycleChecklistTemplateUpdate,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> LifecycleChecklistTemplate:
    """Update a checklist template.

    Args:
        template_id: The template to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated template.
    """
    template = _get_template_or_404(db, template_id)
    fields = [
        "case_type",
        "title",
        "description",
        "owning_department",
        "due_day_offset",
        "sort_order",
        "is_active",
    ]
    before = audit.snapshot(template, fields)
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(template, field, value.value if hasattr(value, "value") else value)

    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="LifecycleChecklistTemplate",
        entity_id=template.id,
        before=before,
        after=audit.snapshot(template, fields),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(template)
    return template


@router.delete("/templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_template(
    template_id: int, db: DbSession, actor: HrUser, request: Request
) -> None:
    """Delete a checklist template.

    Args:
        template_id: The template to delete.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.
    """
    template = _get_template_or_404(db, template_id)
    audit.record(
        db,
        actor=actor,
        action="DELETE",
        entity="LifecycleChecklistTemplate",
        entity_id=template.id,
        before={"title": template.title, "case_type": template.case_type},
        ip_address=request.client.host if request.client else None,
    )
    db.delete(template)
    db.commit()


# ---------------------------------------------------------------------------
# Cases and tasks
# ---------------------------------------------------------------------------


@router.post(
    "/cases", response_model=LifecycleCaseRead, status_code=status.HTTP_201_CREATED
)
def create_case(
    payload: LifecycleCaseCreate, db: DbSession, actor: HrUser, request: Request
) -> LifecycleCaseRead:
    """Manually open a lifecycle case for an employee.

    Args:
        payload: The employee and case type to open a case for.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created case.

    Raises:
        HTTPException: 404 when the employee does not exist; 409 when the employee already
            has an open case of the requested type.
    """
    employee = db.get(Employee, payload.employee_id)
    if employee is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Employee {payload.employee_id} not found",
        )

    try:
        if payload.case_type == CaseType.ONBOARDING:
            case = open_onboarding_case(db, employee)
        else:
            case = open_offboarding_case(db, employee)
    except DuplicateCaseError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc

    if payload.target_date is not None:
        case.target_date = payload.target_date
    if payload.notes is not None:
        case.notes = payload.notes
    db.flush()

    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="LifecycleCase",
        entity_id=case.id,
        after={"employee_id": employee.id, "case_type": case.case_type},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(case)
    return _serialise_case(case)


@router.get("/cases", response_model=Page[LifecycleCaseRead])
def list_cases(
    db: DbSession,
    _actor: ManagerOrHrUser,
    case_type: CaseType | None = None,
    case_status: Annotated[CaseStatus | None, Query(alias="status")] = None,
    employee_id: int | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[LifecycleCaseRead]:
    """List lifecycle cases with filtering and pagination.

    Args:
        db: The request database session.
        _actor: The authenticated HR or manager user.
        case_type: Restrict to one case type.
        case_status: Restrict to one case status.
        employee_id: Restrict to one employee.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of cases, newest first.
    """
    query = select(LifecycleCase)
    if case_type is not None:
        query = query.where(LifecycleCase.case_type == case_type.value)
    if case_status is not None:
        query = query.where(LifecycleCase.status == case_status.value)
    if employee_id is not None:
        query = query.where(LifecycleCase.employee_id == employee_id)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(LifecycleCase.id.desc()).offset((page - 1) * size).limit(size)
    ).all()
    return Page[LifecycleCaseRead](
        items=[_serialise_case(row) for row in rows], total=total, page=page, size=size
    )


@router.get("/cases/{case_id}", response_model=LifecycleCaseRead)
def get_case(case_id: int, db: DbSession, _actor: ManagerOrHrUser) -> LifecycleCaseRead:
    """Return one lifecycle case with its tasks.

    Args:
        case_id: The case to fetch.
        db: The request database session.
        _actor: The authenticated HR or manager user.

    Returns:
        The serialised case.
    """
    return _serialise_case(_get_case_or_404(db, case_id))


@router.patch("/tasks/{task_id}", response_model=LifecycleTaskRead)
def update_task(
    task_id: int,
    payload: LifecycleTaskUpdate,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> LifecycleTask:
    """Update a checklist task's status and/or assignee.

    Args:
        task_id: The task to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated HR or manager user.
        request: The incoming request, for audit context.

    Returns:
        The updated task.
    """
    task = _get_task_or_404(db, task_id)
    fields = ["status", "assignee_id"]
    before = audit.snapshot(task, fields)

    changes = payload.model_dump(exclude_unset=True)
    if "status" in changes and changes["status"] is not None:
        new_status = changes["status"]
        task.status = new_status.value if hasattr(new_status, "value") else new_status
        task.completed_at = (
            datetime.now(timezone.utc) if task.status == TaskStatus.DONE.value else None
        )
    if "assignee_id" in changes:
        task.assignee_id = changes["assignee_id"]

    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="LifecycleTask",
        entity_id=task.id,
        before=before,
        after=audit.snapshot(task, fields),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(task)
    return task


@router.get("/cases/{case_id}/clearance", response_model=ClearanceRead)
def get_clearance(
    case_id: int, db: DbSession, _actor: ManagerOrHrUser
) -> ClearanceRead:
    """Return the clearance state of a lifecycle case.

    Args:
        case_id: The case to inspect.
        db: The request database session.
        _actor: The authenticated HR or manager user.

    Returns:
        Per-department sign-off progress plus the full list of outstanding items.
    """
    case = _get_case_or_404(db, case_id)
    departments = clearance_state(db, case)
    items = outstanding_items(db, case)
    return ClearanceRead(
        case_id=case.id,
        case_status=case.status,
        is_clear=len(items) == 0,
        departments=[ClearanceDepartmentStatus(**dept) for dept in departments],
        outstanding_items=items,
    )


@router.post("/cases/{case_id}/close", response_model=LifecycleCaseRead)
def close_case(
    case_id: int, db: DbSession, actor: HrUser, request: Request
) -> LifecycleCaseRead:
    """Close a lifecycle case, enforcing clearance for offboarding cases.

    Args:
        case_id: The case to close.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The closed case.

    Raises:
        HTTPException: 409 when the case is already closed, or when an offboarding case has
            outstanding assets or clearance items — the detail names every one of them.
    """
    case = _get_case_or_404(db, case_id)
    if case.status in (CaseStatus.COMPLETED.value, CaseStatus.CANCELLED.value):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Case {case_id} is already {case.status}",
        )

    if case.case_type == CaseType.OFFBOARDING.value:
        items = outstanding_items(db, case)
        if items:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Case {case_id} cannot be closed while items remain outstanding: "
                    + "; ".join(items)
                ),
            )

    before = {"status": case.status}
    case.status = CaseStatus.COMPLETED.value
    case.completed_at = datetime.now(timezone.utc)

    audit.record(
        db,
        actor=actor,
        action="CLOSE",
        entity="LifecycleCase",
        entity_id=case.id,
        before=before,
        after={"status": case.status},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(case)
    return _serialise_case(case)


@router.get("/summary", response_model=LifecycleSummary)
def get_summary(db: DbSession, _actor: ManagerOrHrUser) -> LifecycleSummary:
    """Return dashboard-level lifecycle statistics.

    Args:
        db: The request database session.
        _actor: The authenticated HR or manager user.

    Returns:
        Case counts by type/status, overdue task count and cases awaiting clearance.
    """

    def _count(case_type: CaseType, case_status: CaseStatus) -> int:
        return (
            db.scalar(
                select(func.count(LifecycleCase.id)).where(
                    LifecycleCase.case_type == case_type.value,
                    LifecycleCase.status == case_status.value,
                )
            )
            or 0
        )

    onboarding_open = _count(CaseType.ONBOARDING, CaseStatus.OPEN)
    onboarding_in_progress = _count(CaseType.ONBOARDING, CaseStatus.IN_PROGRESS)
    offboarding_open = _count(CaseType.OFFBOARDING, CaseStatus.OPEN)
    offboarding_in_progress = _count(CaseType.OFFBOARDING, CaseStatus.IN_PROGRESS)

    total_open_cases = (
        db.scalar(
            select(func.count(LifecycleCase.id)).where(
                LifecycleCase.status.in_(
                    (CaseStatus.OPEN.value, CaseStatus.IN_PROGRESS.value)
                )
            )
        )
        or 0
    )

    overdue_tasks = (
        db.scalar(
            select(func.count(LifecycleTask.id)).where(
                LifecycleTask.due_date.is_not(None),
                LifecycleTask.due_date < date.today(),
                LifecycleTask.status != TaskStatus.DONE.value,
            )
        )
        or 0
    )

    cases_pending_clearance = (
        db.scalar(
            select(
                func.count(func.distinct(ExitClearanceItem.lifecycle_case_id))
            ).where(ExitClearanceItem.is_cleared.is_(False))
        )
        or 0
    )

    return LifecycleSummary(
        onboarding_open=onboarding_open,
        onboarding_in_progress=onboarding_in_progress,
        offboarding_open=offboarding_open,
        offboarding_in_progress=offboarding_in_progress,
        total_open_cases=total_open_cases,
        overdue_tasks=overdue_tasks,
        cases_pending_clearance=cases_pending_clearance,
    )


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------


def _get_asset_or_404(db: DbSession, asset_id: int) -> Asset:
    """Fetch an asset or raise a 404 naming the id.

    Args:
        db: The request database session.
        asset_id: The asset to fetch.

    Returns:
        The asset.

    Raises:
        HTTPException: 404 when no such asset exists.
    """
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Asset {asset_id} not found"
        )
    return asset


@assets_router.get("", response_model=Page[AssetRead])
def list_assets(
    db: DbSession,
    _actor: HrUser,
    asset_status: Annotated[AssetStatus | None, Query(alias="status")] = None,
    category: str | None = None,
    overdue: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[AssetRead]:
    """List assets with filtering and pagination.

    Args:
        db: The request database session.
        _actor: The authenticated HR user.
        asset_status: Restrict to one asset status.
        category: Restrict to one category.
        overdue: When True, restrict to issued assets past their due return date.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of assets, ordered by asset tag.
    """
    query = select(Asset)
    if asset_status is not None:
        query = query.where(Asset.status == asset_status.value)
    if category:
        query = query.where(Asset.category == category)
    if overdue:
        query = query.join(AssetAssignment, AssetAssignment.asset_id == Asset.id).where(
            AssetAssignment.returned_at.is_(None),
            AssetAssignment.due_return_date.is_not(None),
            AssetAssignment.due_return_date < date.today(),
        )

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Asset.asset_tag).offset((page - 1) * size).limit(size)
    ).all()
    return Page[AssetRead](
        items=[_serialise_asset(row) for row in rows], total=total, page=page, size=size
    )


@assets_router.post("", response_model=AssetRead, status_code=status.HTTP_201_CREATED)
def create_asset(
    payload: AssetCreate, db: DbSession, actor: HrUser, request: Request
) -> AssetRead:
    """Register a new asset.

    Args:
        payload: The asset details.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created asset.

    Raises:
        HTTPException: 409 when the asset tag is already in use.
    """
    if db.scalar(select(Asset).where(Asset.asset_tag == payload.asset_tag)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Asset tag {payload.asset_tag} is already in use",
        )

    from app.services.money import from_cents

    data = payload.model_dump()
    data["purchase_cost"] = from_cents(data["purchase_cost"])
    asset = Asset(**data, status=AssetStatus.AVAILABLE.value)
    db.add(asset)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="Asset",
        entity_id=asset.id,
        after={"asset_tag": asset.asset_tag, "name": asset.name},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(asset)
    return _serialise_asset(asset)


@assets_router.get("/{asset_id}", response_model=AssetRead)
def get_asset(asset_id: int, db: DbSession, _actor: HrUser) -> AssetRead:
    """Return one asset.

    Args:
        asset_id: The asset to fetch.
        db: The request database session.
        _actor: The authenticated HR user.

    Returns:
        The serialised asset.
    """
    return _serialise_asset(_get_asset_or_404(db, asset_id))


@assets_router.patch("/{asset_id}", response_model=AssetRead)
def update_asset(
    asset_id: int, payload: AssetUpdate, db: DbSession, actor: HrUser, request: Request
) -> AssetRead:
    """Update an asset's descriptive fields or status.

    Args:
        asset_id: The asset to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated asset.
    """
    asset = _get_asset_or_404(db, asset_id)
    fields = [
        "name",
        "category",
        "serial_no",
        "purchase_date",
        "purchase_cost",
        "notes",
        "status",
    ]
    before = audit.snapshot(asset, fields)

    changes = payload.model_dump(exclude_unset=True)
    if "purchase_cost" in changes and changes["purchase_cost"] is not None:
        from app.services.money import from_cents

        changes["purchase_cost"] = from_cents(changes["purchase_cost"])
    for field, value in changes.items():
        setattr(asset, field, value.value if hasattr(value, "value") else value)

    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="Asset",
        entity_id=asset.id,
        before=before,
        after=audit.snapshot(asset, fields),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(asset)
    return _serialise_asset(asset)


@assets_router.delete("/{asset_id}", status_code=status.HTTP_405_METHOD_NOT_ALLOWED)
def delete_asset(asset_id: int, _actor: HrUser) -> None:
    """Reject hard deletion of an asset.

    Deleting an asset would cascade-delete its assignment history. Retire it instead.

    Args:
        asset_id: The asset that deletion was attempted on.
        _actor: The authenticated HR user.

    Raises:
        HTTPException: 405 always.
    """
    raise HTTPException(
        status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
        detail=(
            f"Asset {asset_id} cannot be deleted because it may have assignment history. "
            f"Use PATCH /api/assets/{asset_id} with status=RETIRED instead."
        ),
    )


@assets_router.post("/{asset_id}/issue", response_model=AssetRead)
def issue_asset(
    asset_id: int,
    payload: AssetIssueRequest,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> AssetRead:
    """Issue an available asset to an employee.

    Args:
        asset_id: The asset to issue.
        payload: The recipient and issue details.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated asset.

    Raises:
        HTTPException: 404 when the asset or employee does not exist; 409 when the asset is
            already issued, naming the current holder.
    """
    asset = _get_asset_or_404(db, asset_id)
    employee = db.get(Employee, payload.employee_id)
    if employee is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Employee {payload.employee_id} not found",
        )

    if asset.status == AssetStatus.ISSUED.value:
        current = next((a for a in asset.assignments if a.returned_at is None), None)
        holder = (
            current.employee.full_name
            if current and current.employee
            else "an unknown employee"
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Asset {asset.asset_tag} is already issued to {holder}",
        )
    if asset.status != AssetStatus.AVAILABLE.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Asset {asset.asset_tag} is {asset.status} and cannot be issued",
        )

    assignment = AssetAssignment(
        asset_id=asset.id,
        employee_id=employee.id,
        due_return_date=payload.due_return_date,
        condition_on_issue=payload.condition_on_issue,
    )
    asset.status = AssetStatus.ISSUED.value
    db.add(assignment)
    db.flush()

    audit.record(
        db,
        actor=actor,
        action="ISSUE",
        entity="Asset",
        entity_id=asset.id,
        after={"employee_id": employee.id, "asset_tag": asset.asset_tag},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(asset)
    return _serialise_asset(asset)


@assets_router.post("/{asset_id}/return", response_model=AssetRead)
def return_asset(
    asset_id: int,
    payload: AssetReturnRequest,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> AssetRead:
    """Return an issued asset.

    Args:
        asset_id: The asset being returned.
        payload: The return condition.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated asset.

    Raises:
        HTTPException: 404 when the asset does not exist; 409 when the asset was never
            issued (there is no outstanding assignment to return).
    """
    asset = _get_asset_or_404(db, asset_id)
    assignment = db.scalar(
        select(AssetAssignment).where(
            AssetAssignment.asset_id == asset.id, AssetAssignment.returned_at.is_(None)
        )
    )
    if assignment is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Asset {asset.asset_tag} was never issued and cannot be returned",
        )

    assignment.returned_at = datetime.now(timezone.utc)
    assignment.condition_on_return = payload.condition_on_return
    asset.status = AssetStatus.AVAILABLE.value
    db.flush()

    audit.record(
        db,
        actor=actor,
        action="RETURN",
        entity="Asset",
        entity_id=asset.id,
        after={"employee_id": assignment.employee_id, "asset_tag": asset.asset_tag},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(asset)
    return _serialise_asset(asset)
