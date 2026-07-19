"""Recruitment routes: requisitions, vacancies, candidates, applications, interviews, offers.

No dedicated ``app/services/recruitment.py`` was assigned to this build (only
``services/lifecycle.py`` and ``services/training.py`` are), so the small amount of
business logic here — reference/staff-number generation, the approval chain, and the
offer-acceptance-creates-an-employee flow — lives directly in this router, kept thin and
delegating to ``app.services.lifecycle.open_onboarding_case`` for the cross-builder seam.
"""

from datetime import date, datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.deps import DbSession, HrUser, ManagerOrHrUser, require_roles
from app.models.employee import Department, Employee, EmployeeStatus
from app.models.recruitment import (
    Application,
    ApplicationStage,
    Candidate,
    Interview,
    InterviewEvaluation,
    ManpowerRequisition,
    Offer,
    OfferStatus,
    RequisitionStatus,
    Vacancy,
    VacancyStatus,
)
from app.models.user import User
from app.schemas.common import Page
from app.schemas.recruitment import (
    ApplicationCreate,
    ApplicationRead,
    ApplicationStageUpdate,
    CandidateCreate,
    CandidateRead,
    CandidateUpdate,
    InterviewCreate,
    InterviewEvaluationCreate,
    InterviewEvaluationRead,
    InterviewRead,
    InterviewUpdate,
    ManpowerRequisitionCreate,
    ManpowerRequisitionRead,
    ManpowerRequisitionUpdate,
    OfferAcceptResult,
    OfferCreate,
    OfferRead,
    OfferUpdate,
    RequisitionRejectRequest,
    VacancyCreate,
    VacancyRead,
    VacancyUpdate,
)
from app.security import Role
from app.services import audit
from app.services.lifecycle import open_onboarding_case
from app.services.money import from_cents

router = APIRouter(prefix="/recruitment", tags=["recruitment"])

#: Offers carry salary and hiring commitments — restricted to HR_MANAGER/ADMIN per
#: docs/CONTRACT.md's build instructions ("Offers are HR_MANAGER/ADMIN only").
_offer_only = require_roles(Role.HR_MANAGER, Role.ADMIN)
OfferUser = Annotated[User, Depends(_offer_only)]

#: The approval chain. A requisition not present as a key has no legal next state.
_NEXT_APPROVAL_STATUS: dict[str, str] = {
    RequisitionStatus.RAISED.value: RequisitionStatus.MANAGER_APPROVED.value,
    RequisitionStatus.MANAGER_APPROVED.value: RequisitionStatus.HR_APPROVED.value,
    RequisitionStatus.HR_APPROVED.value: RequisitionStatus.OPEN.value,
}

#: Statuses from which a requisition may still be rejected.
_REJECTABLE_STATUSES = (
    RequisitionStatus.RAISED.value,
    RequisitionStatus.MANAGER_APPROVED.value,
    RequisitionStatus.HR_APPROVED.value,
)


# ---------------------------------------------------------------------------
# Lookups and serialisation helpers
# ---------------------------------------------------------------------------


def _get_requisition_or_404(db: DbSession, requisition_id: int) -> ManpowerRequisition:
    """Fetch a requisition or raise a 404 naming the id."""
    requisition = db.get(ManpowerRequisition, requisition_id)
    if requisition is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Requisition {requisition_id} not found",
        )
    return requisition


def _get_vacancy_or_404(db: DbSession, vacancy_id: int) -> Vacancy:
    """Fetch a vacancy or raise a 404 naming the id."""
    vacancy = db.get(Vacancy, vacancy_id)
    if vacancy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Vacancy {vacancy_id} not found",
        )
    return vacancy


def _get_candidate_or_404(db: DbSession, candidate_id: int) -> Candidate:
    """Fetch a candidate or raise a 404 naming the id."""
    candidate = db.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Candidate {candidate_id} not found",
        )
    return candidate


def _get_application_or_404(db: DbSession, application_id: int) -> Application:
    """Fetch an application or raise a 404 naming the id."""
    application = db.get(Application, application_id)
    if application is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Application {application_id} not found",
        )
    return application


def _get_interview_or_404(db: DbSession, interview_id: int) -> Interview:
    """Fetch an interview or raise a 404 naming the id."""
    interview = db.get(Interview, interview_id)
    if interview is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Interview {interview_id} not found",
        )
    return interview


def _get_offer_or_404(db: DbSession, offer_id: int) -> Offer:
    """Fetch an offer or raise a 404 naming the id."""
    offer = db.get(Offer, offer_id)
    if offer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Offer {offer_id} not found"
        )
    return offer


def _serialise_requisition(
    db: DbSession, requisition: ManpowerRequisition
) -> ManpowerRequisitionRead:
    """Build a requisition response including its department name.

    Args:
        db: The request database session.
        requisition: The requisition to serialise.

    Returns:
        The serialised requisition.
    """
    department = db.get(Department, requisition.department_id)
    return ManpowerRequisitionRead(
        id=requisition.id,
        reference=requisition.reference,
        department_id=requisition.department_id,
        department_name=department.name if department else None,
        job_title=requisition.job_title,
        headcount=requisition.headcount,
        employment_type=requisition.employment_type,
        justification=requisition.justification,
        budget_min=requisition.budget_min,
        budget_max=requisition.budget_max,
        status=requisition.status,
        raised_by_id=requisition.raised_by_id,
        approved_by_id=requisition.approved_by_id,
        created_at=requisition.created_at,
    )


def _serialise_application(application: Application) -> ApplicationRead:
    """Build an application response including candidate and vacancy display names.

    Args:
        application: The application to serialise.

    Returns:
        The serialised application.
    """
    return ApplicationRead(
        id=application.id,
        candidate_id=application.candidate_id,
        candidate_name=(
            application.candidate.full_name if application.candidate else None
        ),
        vacancy_id=application.vacancy_id,
        vacancy_title=application.vacancy.title if application.vacancy else None,
        stage=application.stage,
        applied_on=application.applied_on,
        notes=application.notes,
    )


def _next_reference(db: DbSession) -> str:
    """Generate the next unique manpower requisition reference.

    Args:
        db: The request database session.

    Returns:
        A reference of the form ``REQ00001``, guaranteed unused.
    """
    count = db.scalar(select(func.count(ManpowerRequisition.id))) or 0
    candidate = f"REQ{count + 1:05d}"
    while db.scalar(
        select(ManpowerRequisition).where(ManpowerRequisition.reference == candidate)
    ):
        count += 1
        candidate = f"REQ{count + 1:05d}"
    return candidate


def _next_staff_no(db: DbSession) -> str:
    """Generate the next unique staff number for an employee created from an accepted offer.

    Args:
        db: The request database session.

    Returns:
        A staff number of the form ``EMP00001``, guaranteed unused.
    """
    count = db.scalar(select(func.count(Employee.id))) or 0
    candidate = f"EMP{count + 1:05d}"
    while db.scalar(select(Employee).where(Employee.staff_no == candidate)):
        count += 1
        candidate = f"EMP{count + 1:05d}"
    return candidate


def _as_aware(value: datetime) -> datetime:
    """Return a datetime with UTC tzinfo attached if it was naive.

    Args:
        value: The datetime to normalise.

    Returns:
        A timezone-aware datetime, safe to compare against ``datetime.now(timezone.utc)``.
    """
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Requisitions
# ---------------------------------------------------------------------------


@router.post(
    "/requisitions",
    response_model=ManpowerRequisitionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_requisition(
    payload: ManpowerRequisitionCreate,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> ManpowerRequisitionRead:
    """Raise a manpower requisition.

    Args:
        payload: The requisition details.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The created requisition, in RAISED status.
    """
    data = payload.model_dump()
    data["budget_min"] = from_cents(data["budget_min"])
    data["budget_max"] = from_cents(data["budget_max"])
    requisition = ManpowerRequisition(
        reference=_next_reference(db),
        raised_by_id=actor.employee_id,
        status=RequisitionStatus.RAISED.value,
        **data,
    )
    db.add(requisition)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="ManpowerRequisition",
        entity_id=requisition.id,
        after={"reference": requisition.reference, "job_title": requisition.job_title},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(requisition)
    return _serialise_requisition(db, requisition)


@router.get("/requisitions", response_model=Page[ManpowerRequisitionRead])
def list_requisitions(
    db: DbSession,
    _actor: ManagerOrHrUser,
    requisition_status: Annotated[
        RequisitionStatus | None, Query(alias="status")
    ] = None,
    department_id: int | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[ManpowerRequisitionRead]:
    """List manpower requisitions with filtering and pagination.

    Args:
        db: The request database session.
        _actor: The authenticated manager or HR user.
        requisition_status: Restrict to one status.
        department_id: Restrict to one department.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of requisitions, newest first.
    """
    query = select(ManpowerRequisition)
    if requisition_status is not None:
        query = query.where(ManpowerRequisition.status == requisition_status.value)
    if department_id is not None:
        query = query.where(ManpowerRequisition.department_id == department_id)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(ManpowerRequisition.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    return Page[ManpowerRequisitionRead](
        items=[_serialise_requisition(db, row) for row in rows],
        total=total,
        page=page,
        size=size,
    )


@router.get("/requisitions/{requisition_id}", response_model=ManpowerRequisitionRead)
def get_requisition(
    requisition_id: int, db: DbSession, _actor: ManagerOrHrUser
) -> ManpowerRequisitionRead:
    """Return one requisition.

    Args:
        requisition_id: The requisition to fetch.
        db: The request database session.
        _actor: The authenticated manager or HR user.

    Returns:
        The serialised requisition.
    """
    return _serialise_requisition(db, _get_requisition_or_404(db, requisition_id))


@router.patch("/requisitions/{requisition_id}", response_model=ManpowerRequisitionRead)
def update_requisition(
    requisition_id: int,
    payload: ManpowerRequisitionUpdate,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> ManpowerRequisitionRead:
    """Update a requisition's editable fields. Status changes go through approve/reject.

    Args:
        requisition_id: The requisition to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated requisition.
    """
    requisition = _get_requisition_or_404(db, requisition_id)
    fields = [
        "job_title",
        "headcount",
        "employment_type",
        "justification",
        "budget_min",
        "budget_max",
    ]
    before = audit.snapshot(requisition, fields)

    changes = payload.model_dump(exclude_unset=True)
    if "budget_min" in changes and changes["budget_min"] is not None:
        changes["budget_min"] = from_cents(changes["budget_min"])
    if "budget_max" in changes and changes["budget_max"] is not None:
        changes["budget_max"] = from_cents(changes["budget_max"])
    for field, value in changes.items():
        setattr(requisition, field, value)

    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="ManpowerRequisition",
        entity_id=requisition.id,
        before=before,
        after=audit.snapshot(requisition, fields),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(requisition)
    return _serialise_requisition(db, requisition)


@router.post(
    "/requisitions/{requisition_id}/approve", response_model=ManpowerRequisitionRead
)
def approve_requisition(
    requisition_id: int, db: DbSession, actor: ManagerOrHrUser, request: Request
) -> ManpowerRequisitionRead:
    """Advance a requisition one step through the approval chain.

    RAISED -> MANAGER_APPROVED -> HR_APPROVED -> OPEN.

    Args:
        requisition_id: The requisition to approve.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The advanced requisition.

    Raises:
        HTTPException: 409 when the requisition's current status has no legal next
            approval state (it is already OPEN, REJECTED or CLOSED).
    """
    requisition = _get_requisition_or_404(db, requisition_id)
    next_status = _NEXT_APPROVAL_STATUS.get(requisition.status)
    if next_status is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Requisition {requisition_id} is {requisition.status} and has no legal "
                "next approval state"
            ),
        )

    before = {"status": requisition.status}
    requisition.status = next_status
    requisition.approved_by_id = actor.employee_id

    audit.record(
        db,
        actor=actor,
        action="APPROVE",
        entity="ManpowerRequisition",
        entity_id=requisition.id,
        before=before,
        after={"status": requisition.status},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(requisition)
    return _serialise_requisition(db, requisition)


@router.post(
    "/requisitions/{requisition_id}/reject", response_model=ManpowerRequisitionRead
)
def reject_requisition(
    requisition_id: int,
    payload: RequisitionRejectRequest,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> ManpowerRequisitionRead:
    """Reject a requisition anywhere before it reaches OPEN.

    Args:
        requisition_id: The requisition to reject.
        payload: The rejection reason.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The rejected requisition.

    Raises:
        HTTPException: 409 when the requisition is already OPEN, REJECTED or CLOSED,
            naming the states from which rejection is still legal.
    """
    requisition = _get_requisition_or_404(db, requisition_id)
    if requisition.status not in _REJECTABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Requisition {requisition_id} is {requisition.status} and can no longer be "
                f"rejected; legal states for rejection are {', '.join(_REJECTABLE_STATUSES)}"
            ),
        )

    before = {"status": requisition.status}
    requisition.status = RequisitionStatus.REJECTED.value

    audit.record(
        db,
        actor=actor,
        action="REJECT",
        entity="ManpowerRequisition",
        entity_id=requisition.id,
        before=before,
        after={"status": requisition.status, "reason": payload.reason},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(requisition)
    return _serialise_requisition(db, requisition)


# ---------------------------------------------------------------------------
# Vacancies
# ---------------------------------------------------------------------------


@router.post(
    "/vacancies", response_model=VacancyRead, status_code=status.HTTP_201_CREATED
)
def create_vacancy(
    payload: VacancyCreate, db: DbSession, actor: HrUser, request: Request
) -> Vacancy:
    """Create a vacancy against an OPEN requisition.

    Args:
        payload: The vacancy details.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created vacancy, in DRAFT status.

    Raises:
        HTTPException: 404 when the requisition does not exist; 409 when it is not OPEN.
    """
    requisition = _get_requisition_or_404(db, payload.manpower_requisition_id)
    if requisition.status != RequisitionStatus.OPEN.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Requisition {requisition.id} is {requisition.status}, not OPEN; "
                "a vacancy cannot be created against it"
            ),
        )

    vacancy = Vacancy(status=VacancyStatus.DRAFT.value, **payload.model_dump())
    db.add(vacancy)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="Vacancy",
        entity_id=vacancy.id,
        after={"title": vacancy.title, "manpower_requisition_id": requisition.id},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(vacancy)
    return vacancy


@router.get("/vacancies", response_model=Page[VacancyRead])
def list_vacancies(
    db: DbSession,
    _actor: HrUser,
    vacancy_status: Annotated[VacancyStatus | None, Query(alias="status")] = None,
    manpower_requisition_id: int | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[VacancyRead]:
    """List vacancies with filtering and pagination.

    Args:
        db: The request database session.
        _actor: The authenticated HR user.
        vacancy_status: Restrict to one status.
        manpower_requisition_id: Restrict to one requisition.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of vacancies, newest first.
    """
    query = select(Vacancy)
    if vacancy_status is not None:
        query = query.where(Vacancy.status == vacancy_status.value)
    if manpower_requisition_id is not None:
        query = query.where(Vacancy.manpower_requisition_id == manpower_requisition_id)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Vacancy.id.desc()).offset((page - 1) * size).limit(size)
    ).all()
    return Page[VacancyRead](items=list(rows), total=total, page=page, size=size)


@router.get("/vacancies/{vacancy_id}", response_model=VacancyRead)
def get_vacancy(vacancy_id: int, db: DbSession, _actor: HrUser) -> Vacancy:
    """Return one vacancy.

    Args:
        vacancy_id: The vacancy to fetch.
        db: The request database session.
        _actor: The authenticated HR user.

    Returns:
        The vacancy.
    """
    return _get_vacancy_or_404(db, vacancy_id)


@router.patch("/vacancies/{vacancy_id}", response_model=VacancyRead)
def update_vacancy(
    vacancy_id: int,
    payload: VacancyUpdate,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> Vacancy:
    """Update a vacancy.

    Args:
        vacancy_id: The vacancy to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated vacancy.
    """
    vacancy = _get_vacancy_or_404(db, vacancy_id)
    before = {"title": vacancy.title, "status": vacancy.status}
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(vacancy, field, value)

    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="Vacancy",
        entity_id=vacancy.id,
        before=before,
        after={"title": vacancy.title, "status": vacancy.status},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(vacancy)
    return vacancy


@router.post("/vacancies/{vacancy_id}/publish", response_model=VacancyRead)
def publish_vacancy(
    vacancy_id: int, db: DbSession, actor: HrUser, request: Request
) -> Vacancy:
    """Publish a DRAFT vacancy.

    Args:
        vacancy_id: The vacancy to publish.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The published vacancy.

    Raises:
        HTTPException: 409 when the vacancy is already PUBLISHED or CLOSED.
    """
    vacancy = _get_vacancy_or_404(db, vacancy_id)
    if vacancy.status != VacancyStatus.DRAFT.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Vacancy {vacancy_id} is {vacancy.status} and cannot be published again",
        )

    vacancy.status = VacancyStatus.PUBLISHED.value
    vacancy.published_on = date.today()

    audit.record(
        db,
        actor=actor,
        action="PUBLISH",
        entity="Vacancy",
        entity_id=vacancy.id,
        after={"status": vacancy.status, "published_on": vacancy.published_on},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(vacancy)
    return vacancy


# ---------------------------------------------------------------------------
# Candidates
# ---------------------------------------------------------------------------


@router.post(
    "/candidates", response_model=CandidateRead, status_code=status.HTTP_201_CREATED
)
def create_candidate(
    payload: CandidateCreate, db: DbSession, actor: HrUser, request: Request
) -> Candidate:
    """Register a candidate. Email is the dedupe key.

    Args:
        payload: The candidate details.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created candidate.

    Raises:
        HTTPException: 409 when a candidate with this email already exists; the detail
            names the existing candidate's id.
    """
    existing = db.scalar(select(Candidate).where(Candidate.email == payload.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Candidate with email {payload.email} already exists (candidate id "
                f"{existing.id})"
            ),
        )

    candidate = Candidate(**payload.model_dump())
    db.add(candidate)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="Candidate",
        entity_id=candidate.id,
        after={"email": candidate.email, "full_name": candidate.full_name},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(candidate)
    return candidate


@router.get("/candidates", response_model=Page[CandidateRead])
def list_candidates(
    db: DbSession,
    _actor: HrUser,
    search: Annotated[str | None, Query(description="Match name or email")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[CandidateRead]:
    """List candidates with search and pagination.

    Args:
        db: The request database session.
        _actor: The authenticated HR user.
        search: Free-text match against name or email.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of candidates.
    """
    query = select(Candidate)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(
            (Candidate.first_name.ilike(pattern))
            | (Candidate.last_name.ilike(pattern))
            | (Candidate.email.ilike(pattern))
        )

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Candidate.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    return Page[CandidateRead](items=list(rows), total=total, page=page, size=size)


@router.get("/candidates/{candidate_id}", response_model=CandidateRead)
def get_candidate(candidate_id: int, db: DbSession, _actor: HrUser) -> Candidate:
    """Return one candidate.

    Args:
        candidate_id: The candidate to fetch.
        db: The request database session.
        _actor: The authenticated HR user.

    Returns:
        The candidate.
    """
    return _get_candidate_or_404(db, candidate_id)


@router.patch("/candidates/{candidate_id}", response_model=CandidateRead)
def update_candidate(
    candidate_id: int,
    payload: CandidateUpdate,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> Candidate:
    """Update a candidate.

    Args:
        candidate_id: The candidate to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated candidate.
    """
    candidate = _get_candidate_or_404(db, candidate_id)
    before = {"first_name": candidate.first_name, "last_name": candidate.last_name}
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(candidate, field, value)

    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="Candidate",
        entity_id=candidate.id,
        before=before,
        after={"first_name": candidate.first_name, "last_name": candidate.last_name},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(candidate)
    return candidate


# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------


@router.post(
    "/applications", response_model=ApplicationRead, status_code=status.HTTP_201_CREATED
)
def create_application(
    payload: ApplicationCreate, db: DbSession, actor: HrUser, request: Request
) -> ApplicationRead:
    """Register a candidate's application to a vacancy.

    Args:
        payload: The candidate, vacancy and application date.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The created application, in APPLIED stage.

    Raises:
        HTTPException: 404 when the candidate or vacancy does not exist.
    """
    _get_candidate_or_404(db, payload.candidate_id)
    _get_vacancy_or_404(db, payload.vacancy_id)

    application = Application(
        stage=ApplicationStage.APPLIED.value, **payload.model_dump()
    )
    db.add(application)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="Application",
        entity_id=application.id,
        after={
            "candidate_id": application.candidate_id,
            "vacancy_id": application.vacancy_id,
        },
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(application)
    return _serialise_application(application)


@router.get("/applications", response_model=Page[ApplicationRead])
def list_applications(
    db: DbSession,
    _actor: HrUser,
    vacancy_id: int | None = None,
    candidate_id: int | None = None,
    stage: ApplicationStage | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[ApplicationRead]:
    """List applications with filtering and pagination.

    Args:
        db: The request database session.
        _actor: The authenticated HR user.
        vacancy_id: Restrict to one vacancy.
        candidate_id: Restrict to one candidate.
        stage: Restrict to one pipeline stage.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of applications, newest first.
    """
    query = select(Application)
    if vacancy_id is not None:
        query = query.where(Application.vacancy_id == vacancy_id)
    if candidate_id is not None:
        query = query.where(Application.candidate_id == candidate_id)
    if stage is not None:
        query = query.where(Application.stage == stage.value)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Application.id.desc()).offset((page - 1) * size).limit(size)
    ).all()
    return Page[ApplicationRead](
        items=[_serialise_application(row) for row in rows],
        total=total,
        page=page,
        size=size,
    )


@router.get("/applications/{application_id}", response_model=ApplicationRead)
def get_application(
    application_id: int, db: DbSession, _actor: HrUser
) -> ApplicationRead:
    """Return one application.

    Args:
        application_id: The application to fetch.
        db: The request database session.
        _actor: The authenticated HR user.

    Returns:
        The serialised application.
    """
    return _serialise_application(_get_application_or_404(db, application_id))


@router.patch("/applications/{application_id}", response_model=ApplicationRead)
def move_application_stage(
    application_id: int,
    payload: ApplicationStageUpdate,
    db: DbSession,
    actor: HrUser,
    request: Request,
) -> ApplicationRead:
    """Move an application to a new pipeline stage.

    Args:
        application_id: The application to move.
        payload: The target stage and optional notes.
        db: The request database session.
        actor: The authenticated HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated application.
    """
    application = _get_application_or_404(db, application_id)
    before = {"stage": application.stage}
    application.stage = payload.stage.value
    if payload.notes is not None:
        application.notes = payload.notes

    audit.record(
        db,
        actor=actor,
        action="STAGE_MOVE",
        entity="Application",
        entity_id=application.id,
        before=before,
        after={"stage": application.stage},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(application)
    return _serialise_application(application)


# ---------------------------------------------------------------------------
# Interviews
# ---------------------------------------------------------------------------


@router.post(
    "/interviews", response_model=InterviewRead, status_code=status.HTTP_201_CREATED
)
def create_interview(
    payload: InterviewCreate, db: DbSession, actor: ManagerOrHrUser, request: Request
) -> Interview:
    """Schedule an interview for an application.

    Args:
        payload: The interview details.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The scheduled interview.

    Raises:
        HTTPException: 404 when the application does not exist; 422 when
            ``scheduled_at`` names a time already in the past.
    """
    _get_application_or_404(db, payload.application_id)
    if _as_aware(payload.scheduled_at) < datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Interview cannot be scheduled in the past: {payload.scheduled_at.isoformat()}",
        )

    interview = Interview(status="SCHEDULED", **payload.model_dump())
    db.add(interview)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="Interview",
        entity_id=interview.id,
        after={
            "application_id": interview.application_id,
            "scheduled_at": interview.scheduled_at,
        },
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(interview)
    return interview


@router.get("/interviews", response_model=Page[InterviewRead])
def list_interviews(
    db: DbSession,
    _actor: ManagerOrHrUser,
    application_id: int | None = None,
    interview_status: Annotated[str | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[InterviewRead]:
    """List interviews with filtering and pagination.

    Args:
        db: The request database session.
        _actor: The authenticated manager or HR user.
        application_id: Restrict to one application.
        interview_status: Restrict to one status.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of interviews, soonest scheduled first.
    """
    query = select(Interview)
    if application_id is not None:
        query = query.where(Interview.application_id == application_id)
    if interview_status:
        query = query.where(Interview.status == interview_status)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Interview.scheduled_at).offset((page - 1) * size).limit(size)
    ).all()
    return Page[InterviewRead](items=list(rows), total=total, page=page, size=size)


@router.get("/interviews/{interview_id}", response_model=InterviewRead)
def get_interview(
    interview_id: int, db: DbSession, _actor: ManagerOrHrUser
) -> Interview:
    """Return one interview.

    Args:
        interview_id: The interview to fetch.
        db: The request database session.
        _actor: The authenticated manager or HR user.

    Returns:
        The interview.
    """
    return _get_interview_or_404(db, interview_id)


@router.patch("/interviews/{interview_id}", response_model=InterviewRead)
def update_interview(
    interview_id: int,
    payload: InterviewUpdate,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> Interview:
    """Reschedule or update an interview.

    Args:
        interview_id: The interview to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The updated interview.

    Raises:
        HTTPException: 422 when the new ``scheduled_at`` names a time in the past.
    """
    interview = _get_interview_or_404(db, interview_id)
    changes = payload.model_dump(exclude_unset=True)
    if "scheduled_at" in changes and changes["scheduled_at"] is not None:
        if _as_aware(changes["scheduled_at"]) < datetime.now(timezone.utc):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    "Interview cannot be scheduled in the past: "
                    f"{changes['scheduled_at'].isoformat()}"
                ),
            )

    before = {"scheduled_at": interview.scheduled_at, "status": interview.status}
    for field, value in changes.items():
        setattr(interview, field, value)

    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="Interview",
        entity_id=interview.id,
        before=before,
        after={"scheduled_at": interview.scheduled_at, "status": interview.status},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(interview)
    return interview


@router.post(
    "/interviews/{interview_id}/evaluation",
    response_model=InterviewEvaluationRead,
    status_code=status.HTTP_201_CREATED,
)
def add_interview_evaluation(
    interview_id: int,
    payload: InterviewEvaluationCreate,
    db: DbSession,
    actor: ManagerOrHrUser,
    request: Request,
) -> InterviewEvaluation:
    """Record a panel member's evaluation of an interview.

    Args:
        interview_id: The interview being evaluated.
        payload: The evaluation scores and recommendation.
        db: The request database session.
        actor: The authenticated manager or HR user.
        request: The incoming request, for audit context.

    Returns:
        The created evaluation.
    """
    _get_interview_or_404(db, interview_id)
    evaluation = InterviewEvaluation(interview_id=interview_id, **payload.model_dump())
    db.add(evaluation)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="InterviewEvaluation",
        entity_id=evaluation.id,
        after={
            "interview_id": interview_id,
            "recommendation": evaluation.recommendation,
        },
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(evaluation)
    return evaluation


# ---------------------------------------------------------------------------
# Offers
# ---------------------------------------------------------------------------


@router.post("/offers", response_model=OfferRead, status_code=status.HTTP_201_CREATED)
def create_offer(
    payload: OfferCreate, db: DbSession, actor: OfferUser, request: Request
) -> Offer:
    """Draft an offer against an application.

    Args:
        payload: The offer details.
        db: The request database session.
        actor: The authenticated HR_MANAGER/ADMIN user.
        request: The incoming request, for audit context.

    Returns:
        The created offer, in DRAFT status.

    Raises:
        HTTPException: 404 when the application does not exist.
    """
    _get_application_or_404(db, payload.application_id)

    data = payload.model_dump()
    data["offered_salary"] = from_cents(data["offered_salary"])
    offer = Offer(status=OfferStatus.DRAFT.value, **data)
    db.add(offer)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="CREATE",
        entity="Offer",
        entity_id=offer.id,
        after={"application_id": offer.application_id, "job_title": offer.job_title},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(offer)
    return offer


@router.get("/offers", response_model=Page[OfferRead])
def list_offers(
    db: DbSession,
    _actor: OfferUser,
    application_id: int | None = None,
    offer_status: Annotated[OfferStatus | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[OfferRead]:
    """List offers with filtering and pagination.

    Args:
        db: The request database session.
        _actor: The authenticated HR_MANAGER/ADMIN user.
        application_id: Restrict to one application.
        offer_status: Restrict to one status.
        page: The 1-based page number.
        size: Rows per page.

    Returns:
        A page of offers, newest first.
    """
    query = select(Offer)
    if application_id is not None:
        query = query.where(Offer.application_id == application_id)
    if offer_status is not None:
        query = query.where(Offer.status == offer_status.value)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Offer.id.desc()).offset((page - 1) * size).limit(size)
    ).all()
    return Page[OfferRead](items=list(rows), total=total, page=page, size=size)


@router.get("/offers/{offer_id}", response_model=OfferRead)
def get_offer(offer_id: int, db: DbSession, _actor: OfferUser) -> Offer:
    """Return one offer.

    Args:
        offer_id: The offer to fetch.
        db: The request database session.
        _actor: The authenticated HR_MANAGER/ADMIN user.

    Returns:
        The offer.
    """
    return _get_offer_or_404(db, offer_id)


@router.patch("/offers/{offer_id}", response_model=OfferRead)
def update_offer(
    offer_id: int,
    payload: OfferUpdate,
    db: DbSession,
    actor: OfferUser,
    request: Request,
) -> Offer:
    """Update an offer while it remains in DRAFT.

    Args:
        offer_id: The offer to update.
        payload: The fields to change.
        db: The request database session.
        actor: The authenticated HR_MANAGER/ADMIN user.
        request: The incoming request, for audit context.

    Returns:
        The updated offer.

    Raises:
        HTTPException: 409 when the offer is no longer in DRAFT.
    """
    offer = _get_offer_or_404(db, offer_id)
    if offer.status != OfferStatus.DRAFT.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Offer {offer_id} is {offer.status} and can no longer be edited",
        )

    before = {"job_title": offer.job_title, "offered_salary": offer.offered_salary}
    changes = payload.model_dump(exclude_unset=True)
    if "offered_salary" in changes and changes["offered_salary"] is not None:
        changes["offered_salary"] = from_cents(changes["offered_salary"])
    for field, value in changes.items():
        setattr(offer, field, value)

    audit.record(
        db,
        actor=actor,
        action="UPDATE",
        entity="Offer",
        entity_id=offer.id,
        before=before,
        after={"job_title": offer.job_title, "offered_salary": offer.offered_salary},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(offer)
    return offer


@router.post("/offers/{offer_id}/send", response_model=OfferRead)
def send_offer(
    offer_id: int, db: DbSession, actor: OfferUser, request: Request
) -> Offer:
    """Send a DRAFT offer to the candidate.

    Args:
        offer_id: The offer to send.
        db: The request database session.
        actor: The authenticated HR_MANAGER/ADMIN user.
        request: The incoming request, for audit context.

    Returns:
        The sent offer.

    Raises:
        HTTPException: 409 when the offer is not in DRAFT.
    """
    offer = _get_offer_or_404(db, offer_id)
    if offer.status != OfferStatus.DRAFT.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Offer {offer_id} is {offer.status}; only a DRAFT offer can be sent",
        )

    offer.status = OfferStatus.SENT.value
    offer.sent_at = datetime.now(timezone.utc)

    audit.record(
        db,
        actor=actor,
        action="SEND",
        entity="Offer",
        entity_id=offer.id,
        after={"status": offer.status},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(offer)
    return offer


@router.post("/offers/{offer_id}/accept", response_model=OfferAcceptResult)
def accept_offer(
    offer_id: int, db: DbSession, actor: OfferUser, request: Request
) -> OfferAcceptResult:
    """Accept a SENT offer, creating a real employee and opening their onboarding case.

    Args:
        offer_id: The offer being accepted.
        db: The request database session.
        actor: The authenticated HR_MANAGER/ADMIN user.
        request: The incoming request, for audit context.

    Returns:
        The offer, the new employee id and the opened onboarding case id.

    Raises:
        HTTPException: 409 when the offer is not SENT (already accepted or declined, or
            still a draft), or when the candidate's email is already in use by an
            existing employee.
    """
    offer = _get_offer_or_404(db, offer_id)
    if offer.status != OfferStatus.SENT.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Offer {offer_id} is {offer.status} and cannot be accepted",
        )

    application = offer.application
    candidate = application.candidate if application else None
    if candidate is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Offer {offer_id} has no candidate on its application and cannot be accepted",
        )

    if db.scalar(select(Employee).where(Employee.email == candidate.email)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Email {candidate.email} is already in use by an existing employee",
        )

    employee = Employee(
        staff_no=_next_staff_no(db),
        first_name=candidate.first_name,
        last_name=candidate.last_name,
        email=candidate.email,
        phone=candidate.phone,
        department_id=offer.department_id,
        job_title=offer.job_title,
        employment_type=offer.employment_type,
        status=EmployeeStatus.ACTIVE.value,
        join_date=offer.proposed_start_date,
        basic_salary=offer.offered_salary,
    )
    db.add(employee)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Email {candidate.email} is already in use by an existing employee",
        ) from exc

    case = open_onboarding_case(db, employee)

    offer.status = OfferStatus.ACCEPTED.value
    offer.responded_at = datetime.now(timezone.utc)
    offer.created_employee_id = employee.id
    application.stage = ApplicationStage.HIRED.value

    audit.record(
        db,
        actor=actor,
        action="ACCEPT",
        entity="Offer",
        entity_id=offer.id,
        after={"employee_id": employee.id, "lifecycle_case_id": case.id},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(offer)
    db.refresh(employee)
    return OfferAcceptResult(
        offer=OfferRead.model_validate(offer),
        employee_id=employee.id,
        lifecycle_case_id=case.id,
    )


@router.post("/offers/{offer_id}/decline", response_model=OfferRead)
def decline_offer(
    offer_id: int, db: DbSession, actor: OfferUser, request: Request
) -> Offer:
    """Decline a SENT offer.

    Args:
        offer_id: The offer being declined.
        db: The request database session.
        actor: The authenticated HR_MANAGER/ADMIN user.
        request: The incoming request, for audit context.

    Returns:
        The declined offer.

    Raises:
        HTTPException: 409 when the offer is not SENT (already accepted or declined, or
            still a draft).
    """
    offer = _get_offer_or_404(db, offer_id)
    if offer.status != OfferStatus.SENT.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Offer {offer_id} is {offer.status} and cannot be declined",
        )

    offer.status = OfferStatus.DECLINED.value
    offer.responded_at = datetime.now(timezone.utc)

    audit.record(
        db,
        actor=actor,
        action="DECLINE",
        entity="Offer",
        entity_id=offer.id,
        after={"status": offer.status},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(offer)
    return offer
